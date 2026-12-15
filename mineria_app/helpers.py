from config import get_db_connection

def obtener_menu_agrupado(id_rol, nombre_rol):
    """
    Agrupa los módulos del sistema según su categoría, ruta e ícono.
    """
    conn = get_db_connection()
    cur = conn.cursor()
    
    cur.execute("""
        SELECT m.nombre_modulo, m.nombre_display, m.categoria, m.icono, m.ruta
        FROM permisos_modulo p
        JOIN modulos m ON m.id_modulo = p.id_modulo
        WHERE p.id_rol = %s AND p.puede_ver = TRUE
        ORDER BY m.categoria, m.id_modulo
    """, (id_rol,))
    
    modulos = cur.fetchall()
    cur.close()
    conn.close()

    categorias = {}
    for mod in modulos:
        cat = mod['categoria'] or 'General'
        if cat not in categorias:
            categorias[cat] = {
                'categoria': cat,
                'icono': None,      # la plantilla usa un ícono por defecto
                'modulos': []
            }
        
        nombre_limpio = mod['nombre_modulo'].strip()
        
        # Omitir el dashboard fijo
        if nombre_limpio.lower() != 'dashboard':
            ruta_final = mod['ruta'] if mod.get('ruta') else f"/{nombre_limpio.lower().replace(' ', '_')}"
            icono_final = mod['icono'] if mod.get('icono') else 'bi-circle'
            # Usa nombre_display (nombre "bonito" para el menú) si existe;
            # si no, cae al nombre_modulo (clave interna de permisos) capitalizado.
            nombre_visible = mod.get('nombre_display') or nombre_limpio.capitalize()
            
            categorias[cat]['modulos'].append({
                'nombre': nombre_visible,
                'ruta': ruta_final,
                'icono': icono_final
            })

    return [c for c in categorias.values() if c['modulos']]

# ---------------------------------------------------------------------
# FUNCIONES DE NEGOCIO COMPARTIDAS (inventario, consumo y gastos)
# ---------------------------------------------------------------------
import io
import os
import re
import psycopg2
from datetime import date
from werkzeug.utils import secure_filename

EXTENSIONES_PERMITIDAS = {'jpg', 'jpeg', 'png', 'webp', 'pdf'}
CARPETA_RESPALDOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'uploads', 'respaldos')

AREAS_CONSUMO = [
    ('comedor', 'Comedor'),
    ('mina', 'Mina / operaciones'),
    ('planta', 'Planta'),
    ('maquinaria', 'Maquinaria'),
    ('campamento', 'Campamento'),
]

TIPOS_COMPROBANTE = ['Factura', 'Boleta', 'Nota de venta', 'N° operación', 'Recibo',
                     'Guía de remisión', 'Efectivo', 'Sin comprobante']


def a_numero(valor, defecto=0.0):
    """Convierte el texto de un formulario a número sin romper si viene vacío."""
    try:
        return float(str(valor).replace(',', '').strip()) if valor not in (None, '') else defecto
    except ValueError:
        return defecto


def periodo_actual():
    return date.today().strftime('%Y-%m')


def periodo_con_datos(cur):
    """Mes que se muestra por defecto: el actual si ya tiene gastos; si no, el último mes con gastos."""
    cur.execute("""SELECT COALESCE(
                       (SELECT TO_CHAR(CURRENT_DATE, 'YYYY-MM') WHERE EXISTS (SELECT 1 FROM gastos
                        WHERE TO_CHAR(fecha, 'YYYY-MM') = TO_CHAR(CURRENT_DATE, 'YYYY-MM'))),
                       (SELECT TO_CHAR(MAX(fecha), 'YYYY-MM') FROM gastos),
                       TO_CHAR(CURRENT_DATE, 'YYYY-MM')) AS p;""")
    return cur.fetchone()['p']


def periodo_valido(periodo):
    return bool(periodo and re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', periodo))


def ruc_valido(ruc):
    """RUC peruano: 11 dígitos que empiezan en 10, 15, 16, 17 o 20."""
    return bool(ruc and re.fullmatch(r'(10|15|16|17|20)\d{9}', ruc.strip()))


def leer_archivo_respaldo(archivo, lado_max=1600):
    """
    Lee una foto o PDF subido y lo deja listo para guardarlo EN LA BASE DE DATOS.
    (En Render el disco se borra al reiniciar, por eso las fotos no se guardan en carpetas.)
    Las fotos se reducen a 1600 px en JPG para que ocupen poco espacio en Neon.
    Devuelve (nombre, contenido_en_bytes, tipo_mime) o None si no se subió nada.
    """
    if not archivo or not archivo.filename:
        return None
    nombre = secure_filename(archivo.filename) or 'archivo'
    ext = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
    if ext not in EXTENSIONES_PERMITIDAS:
        raise ValueError('Solo se aceptan fotos (jpg, png, webp) o PDF.')
    datos = archivo.read()
    if not datos:
        raise ValueError('El archivo está vacío.')
    if ext == 'pdf':
        if not datos.startswith(b'%PDF'):
            raise ValueError('El archivo no es un PDF válido.')
        return nombre, datos, 'application/pdf'
    try:
        from PIL import Image, ImageOps
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(datos))).convert('RGB')
        img.thumbnail((lado_max, lado_max))
        salida = io.BytesIO()
        img.save(salida, 'JPEG', quality=80, optimize=True)
        return nombre.rsplit('.', 1)[0] + '.jpg', salida.getvalue(), 'image/jpeg'
    except ImportError:
        return nombre, datos, {'png': 'image/png', 'webp': 'image/webp'}.get(ext, 'image/jpeg')
    except Exception:
        raise ValueError('La imagen está dañada o no es una foto válida.')


def guardar_respaldo(cur, archivo, titulo, modulo, id_usuario, descripcion=None, id_gasto=None, id_viaje=None,
                     leido=None):
    """Guarda la foto o PDF en la tabla respaldos. Devuelve su id, o None si no se subió archivo."""
    leido = leido or leer_archivo_respaldo(archivo)
    if not leido:
        return None
    nombre, contenido, mime = leido
    cur.execute("""
        INSERT INTO respaldos (titulo, descripcion, archivo, contenido, tipo_mime, modulo, id_gasto, id_viaje, id_usuario)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id_respaldo;
    """, (titulo[:150], descripcion, nombre, psycopg2.Binary(contenido), mime, modulo, id_gasto, id_viaje, id_usuario))
    return cur.fetchone()['id_respaldo']


def ingresar_a_inventario(cur, id_item, cantidad, costo_unitario):
    """Suma stock al ítem y recalcula su costo unitario promedio ponderado."""
    cur.execute("SELECT stock_actual, costo_unitario FROM inventario WHERE id_item = %s FOR UPDATE;", (id_item,))
    item = cur.fetchone()
    if not item:
        raise ValueError('El ítem de inventario no existe.')
    stock = float(item['stock_actual'] or 0)
    costo = float(item['costo_unitario'] or 0)
    nuevo_stock = stock + cantidad
    nuevo_costo = ((stock * costo) + (cantidad * costo_unitario)) / nuevo_stock if nuevo_stock > 0 else costo_unitario
    cur.execute("UPDATE inventario SET stock_actual = %s, costo_unitario = %s WHERE id_item = %s;",
                (round(nuevo_stock, 2), round(nuevo_costo, 2), id_item))


def registrar_consumo(cur, fecha, area, id_item, cantidad, id_usuario,
                      id_responsable=None, id_maquinaria=None, id_alimentacion=None, observacion=None,
                      id_voladura=None):
    """
    Descuenta del inventario lo usado en el día y deja el registro en consumo_diario.
    Lanza ValueError si no hay stock suficiente (primero debe registrarse la compra).
    """
    if cantidad <= 0:
        raise ValueError('La cantidad consumida debe ser mayor que cero.')
    cur.execute("""SELECT nombre_item, stock_actual, costo_unitario, unidad_medida
                   FROM inventario WHERE id_item = %s FOR UPDATE;""", (id_item,))
    item = cur.fetchone()
    if not item:
        raise ValueError('El ítem de inventario no existe.')
    if float(item['stock_actual']) < cantidad:
        raise ValueError(f"Stock insuficiente de {item['nombre_item']}: hay {item['stock_actual']} "
                         f"{item['unidad_medida'] or ''} y se quiere usar {cantidad}. Registra primero la compra.")
    cur.execute("UPDATE inventario SET stock_actual = stock_actual - %s WHERE id_item = %s;", (cantidad, id_item))
    cur.execute("""
        INSERT INTO consumo_diario (fecha, area, id_item, cantidad, costo_unitario, id_alimentacion,
                                    id_maquinaria, id_responsable, observacion, id_usuario, id_voladura)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
    """, (fecha, area, id_item, cantidad, item['costo_unitario'], id_alimentacion,
          id_maquinaria, id_responsable, observacion, id_usuario, id_voladura))


def crear_gasto(cur, fecha, codigo_categoria, concepto, monto, id_usuario, subcategoria=None,
                proveedor=None, tipo_comprobante=None, numero_comprobante=None, origen='manual',
                id_compra=None, id_mantenimiento=None, id_procesamiento=None, id_categoria=None,
                id_proveedor=None, id_empleado=None, id_viaje=None):
    """Inserta una línea en el libro de gastos y devuelve su id."""
    if proveedor and not id_proveedor:
        id_proveedor = obtener_proveedor(cur, proveedor)
    if id_proveedor:
        proveedor = nombre_proveedor(cur, id_proveedor)
    if not id_categoria:
        cur.execute("SELECT id_categoria FROM categorias_gasto WHERE codigo = %s;", (codigo_categoria,))
        id_categoria = cur.fetchone()['id_categoria']
    id_subcategoria, subcategoria = obtener_subcategoria(cur, id_categoria, subcategoria, concepto)
    concepto = oracion(concepto) or 'Gasto'
    cur.execute("""
        INSERT INTO gastos (fecha, id_categoria, subcategoria, concepto, monto, proveedor, tipo_comprobante,
                            numero_comprobante, origen, id_compra, id_mantenimiento, id_procesamiento, id_usuario,
                            id_proveedor, id_empleado, id_subcategoria, id_viaje)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id_gasto;
    """, (fecha, id_categoria, subcategoria, concepto[:200], monto, proveedor, tipo_comprobante,
          limpiar_texto(numero_comprobante), origen, id_compra, id_mantenimiento, id_procesamiento, id_usuario,
          id_proveedor, id_empleado, id_subcategoria, id_viaje))
    return cur.fetchone()['id_gasto']


def obtener_cliente(cur, razon_social, ruc):
    """Devuelve el id del cliente con ese RUC; si no existe, lo crea. Nombre en MAYÚSCULAS."""
    nombre = mayusculas(razon_social)
    cur.execute("""
        INSERT INTO catalogo_clientes (razon_social, ruc, clave) VALUES (%s, %s, %s)
        ON CONFLICT (ruc) DO UPDATE SET razon_social = EXCLUDED.razon_social, clave = EXCLUDED.clave
        RETURNING id_cliente;
    """, (nombre, solo_digitos(ruc), clave_texto(nombre, True)))
    return cur.fetchone()['id_cliente']


def obtener_proveedor(cur, razon_social, ruc=None):
    """
    Devuelve el id del proveedor. Lo busca por RUC y luego por su clave estándar, así
    "Mercado Huaraz", "MERCADO  HUARAZ" o "mercado huaraz sac" son el mismo proveedor.
    Si no existe, lo crea en MAYÚSCULAS.
    """
    nombre = mayusculas(razon_social)
    ruc = solo_digitos(ruc)
    clave = clave_texto(nombre, True)
    if not nombre and not ruc:
        return None
    if ruc:
        cur.execute("SELECT id_proveedor FROM catalogo_proveedores WHERE ruc = %s;", (ruc,))
        fila = cur.fetchone()
        if fila:
            return fila['id_proveedor']
    if clave:
        cur.execute("SELECT id_proveedor, ruc FROM catalogo_proveedores WHERE clave = %s;", (clave,))
        fila = cur.fetchone()
        if fila:
            if ruc and not fila['ruc']:
                cur.execute("UPDATE catalogo_proveedores SET ruc = %s WHERE id_proveedor = %s;", (ruc, fila['id_proveedor']))
            return fila['id_proveedor']
    cur.execute("""INSERT INTO catalogo_proveedores (razon_social, ruc, clave) VALUES (%s, %s, %s)
                   RETURNING id_proveedor;""", (nombre or ruc, ruc, clave or ruc))
    return cur.fetchone()['id_proveedor']


def nombre_proveedor(cur, id_proveedor):
    if not id_proveedor:
        return None
    cur.execute("SELECT razon_social FROM catalogo_proveedores WHERE id_proveedor = %s;", (id_proveedor,))
    fila = cur.fetchone()
    return fila['razon_social'] if fila else None

# ---------------------------------------------------------------------
# ESTANDARIZACIÓN DE DATOS (la "T" de ETL: transformar antes de guardar)
# ---------------------------------------------------------------------
import unicodedata

_SUFIJOS_RAZON = re.compile(r'(sac|srl|eirl|saa|sa|scrl)$')


def limpiar_texto(texto):
    """Quita espacios sobrantes. Devuelve None si queda vacío."""
    if texto is None:
        return None
    t = re.sub(r'\s+', ' ', str(texto)).strip()
    return t or None


SIGLAS = {'EPP', 'EPPS', 'ECB', 'SAC', 'SRL', 'EIRL', 'RUC', 'DNI', 'GLP', 'TM', 'KG', 'SUNAT', 'SCTR', 'ESSALUD',
          'AFP', 'ONP', 'IGV', 'UCV', 'GPS', 'PVC', 'SS', 'SA'}


def oracion(texto):
    """Primera letra en mayúscula, el resto como se escribió ("arroz costeño" → "Arroz costeño").
    Si todo vino en MAYÚSCULAS ("PAN PARA EL COMEDOR"), se pasa a "Pan para el comedor" (respetando siglas como EPP)."""
    t = limpiar_texto(texto)
    if not t:
        return None
    letras = [ch for ch in t if ch.isalpha()]
    if len(letras) > 4 and all(ch.isupper() for ch in letras):
        t = ' '.join(p if re.sub(r'[^A-ZÑ]', '', p) in SIGLAS else p.lower() for p in t.split(' '))
    return t[0].upper() + t[1:]


def mayusculas(texto):
    t = limpiar_texto(texto)
    return t.upper() if t else None


def placa_estandar(texto):
    """'f3x 892' → 'F3X-892'."""
    t = limpiar_texto(texto)
    if not t:
        return None
    t = re.sub(r'[\s_]', '', t.upper())
    if re.fullmatch(r'[A-Z0-9]{6}', t):
        t = t[:3] + '-' + t[3:]
    return t


def solo_digitos(texto):
    t = re.sub(r'\D', '', texto or '')
    return t or None


def clave_texto(texto, quitar_razon=False):
    """Misma regla que fn_clave() en la base: sin tildes, sin espacios ni signos, en minúsculas."""
    if not texto:
        return None
    t = unicodedata.normalize('NFKD', str(texto)).encode('ascii', 'ignore').decode().lower()
    t = re.sub(r'[^a-z0-9]', '', t)
    if quitar_razon:
        t = _SUFIJOS_RAZON.sub('', t)
    return t or None


# ---------------------------------------------------------------------
# CATEGORÍA AUTOMÁTICA SEGÚN LAS PALABRAS DEL CONCEPTO
# (se usa al escribir un gasto o una compra y al leer fotos con IA)
# Orden: de lo más específico a lo más general. Texto sin tildes y en minúsculas.
# ---------------------------------------------------------------------
REGLAS_CATEGORIA = [
    (r'muestra', 'PLANTA', 'Traslado de muestras'),
    (r'laboratorio|ensaye|ensayo|analisis', 'PLANTA', 'Ensayes de laboratorio'),
    (r'maquila', 'PLANTA', 'Maquila'),
    (r'reactivo', 'PLANTA', 'Reactivos'),
    (r'alquiler.*cama|cama.*alquiler|alquiler.*colchon', 'ALQ', 'Camas'),
    (r'alquiler.*volquete|volquete.*alquiler', 'ALQ', 'Volquetes'),
    (r'cochera', 'ALQ', 'Cochera'),
    (r'alquiler.*camioneta|camioneta.*alquiler', 'ALQ', 'Camionetas'),
    (r'alquiler', 'ALQ', 'Otros alquileres'),
    (r'gasolina.*generador|generador.*gasolina', 'GASO', 'Generador'),
    (r'gasolina.*motobomba|motobomba', 'GASO', 'Motobomba'),
    (r'gasolina.*camioneta|combustible.*camioneta|grifo.*camioneta', 'GASO', 'Camioneta'),
    (r'gasolina', 'GASO', 'Otros motores'),
    (r'(combustible|petroleo|diesel).*scoop|scoop.*(combustible|petroleo|diesel)', 'MAQ', 'Scoop'),
    (r'(combustible|petroleo|diesel).*volquete|volquete.*(petroleo|diesel)', 'MAQ', 'Volquete'),
    (r'(combustible|petroleo|diesel).*compresora|compresora.*(petroleo|diesel)', 'MAQ', 'Compresora'),
    (r'petroleo|diesel|petrol', 'MAQ', 'Petróleo / diésel'),
    (r'aceite vegetal|aceite de cocina|aceite primor|aceite cil', 'ALI', 'Abarrotes'),
    (r'aceite|grasa|hidrolina|lubricante|refrigerante', 'MAQ', 'Lubricantes'),
    (r'combustible', 'MAQ', 'Petróleo / diésel'),
    (r'balon.*gas|gas.*cocina|\bgas\b', 'GAS', 'Balón de gas'),
    (r'casco', 'EPP', 'Cascos'),
    (r'bota', 'EPP', 'Botas'),
    (r'guante', 'EPP', 'Guantes'),
    (r'respirador|mascarilla|filtro.*polvo', 'EPP', 'Respiradores'),
    (r'mameluco|chaleco|ropa de trabajo|uniforme|casaca', 'EPP', 'Ropa de trabajo'),
    (r'lente', 'EPP', 'Lentes'),
    (r'\bepp|sayexa|implemento', 'EPP', 'EPP varios'),
    (r'llanta|neumatico', 'MANT', 'Llantas'),
    (r'repar.*chancadora|chancadora|mantenimiento.*chancadora', 'MANT', 'Chancadora'),
    (r'repar.*generador|mantenimiento.*generador', 'MANT', 'Generador'),
    (r'repar.*scoop|mantenimiento.*scoop', 'MANT', 'Scoop'),
    (r'mecanico', 'MANT', 'Mecánico'),
    (r'repuesto|filtro', 'MANT', 'Repuestos'),
    (r'repar|mantenimiento', 'MANT', 'Vehículos'),
    (r'sueldo|planilla|pago.*trabajador', 'PLAN', 'Sueldos'),
    (r'jornal', 'PLAN', 'Jornales'),
    (r'flete.*mineral|transporte.*mineral|traslado.*mineral', 'TRANS', 'Flete de mineral'),
    (r'peaje', 'OPE', 'Transporte de equipos'),
    (r'plataforma|transporte.*scoop|traslado.*equipo', 'OPE', 'Transporte de equipos'),
    (r'botiquin|venda|gasa|curita|alcohol|agua oxigenada|primeros auxilios|esparadrapo', 'MED', 'Primeros auxilios'),
    (r'consulta|examen medico|posta|clinica|doctor|medico', 'MED', 'Atención y exámenes médicos'),
    (r'medicina|medicamento|pastilla|paracetamol|ibuprofeno|suero|jarabe|antibiotico|pomada', 'MED', 'Medicamentos'),
    (r'nitrato|dinamita|fulminante|mecha|explosivo|emulsion|anfo|cordon|detonador|guia de seguridad', 'OPE', 'Explosivos'),
    (r'barreno', 'ACE', 'Barrenos'),
    (r'broca', 'ACE', 'Brocas'),
    (r'acero|perforacion|barra|culata|shank|bit\b', 'ACE', 'Aceros de perforación'),
    (r'capacita', 'OPE', 'Capacitación'),
    (r'tramite|drem|\bdia\b|licencia|permiso|notaria|sunat', 'OPE', 'Trámites'),
    (r'lavado.*frazada|frazada.*lavado|lavanderia|lavado de ropa', 'CAMP', 'Lavado de frazadas'),
    (r'frazada|sabana|colchon|almohada|cobija|edredon', 'CAMP', 'Frazadas y ropa de cama'),
    (r'detergente|lejia|escoba|trapeador|recogedor|jabon|desinfect|papel higienico|limpia|ace\b|ariel|bolsa.*basura|balde', 'CAMP', 'Limpieza y aseo'),
    (r'olla|sarten|plato|cubierto|cuchara|taza|vaso|menaje|tenedor|cucharon', 'CAMP', 'Menaje de cocina'),
    (r'campamento', 'CAMP', 'Otros del campamento'),
    (r'herramienta|engrasadora|pala|pico|carretilla|llave|martillo|comba|cincel|barreta|wincha', 'ACE', 'Herramientas'),
    (r'carne|pollo|res\b|pescado|cerdo', 'ALI', 'Carnes'),
    (r'verdura|fruta|papa|cebolla|tomate', 'ALI', 'Verduras y frutas'),
    (r'abarrote|arroz|azucar|fideo|aceite vegetal|menestra|atun', 'ALI', 'Abarrotes'),
    (r'\bpan\b|leche|queso|yogurt', 'ALI', 'Pan y lácteos'),
    (r'gaseosa|agua mineral|bebida|vino|ron|cerveza', 'ALI', 'Bebidas'),
    (r'viver|alimento|comida|menu|desayuno|almuerzo|cena|coca', 'ALI', 'Víveres'),
    (r'cable|cinta|spray|conector|material|clavo|tubo|manguera|pintura', 'OPE', 'Materiales'),
    (r'servicio|honorario', 'OPE', 'Servicios'),
]


def _texto_regla(texto):
    t = unicodedata.normalize('NFKD', texto or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'\s+', ' ', t)


def sugerir_categoria(texto):
    """Devuelve (codigo_categoria, subcategoria) según las palabras, o (None, None)."""
    t = _texto_regla(texto)
    for patron, codigo, sub in REGLAS_CATEGORIA:
        if re.search(patron, t):
            return codigo, sub
    return None, None


def obtener_subcategoria(cur, id_categoria, nombre, concepto=None):
    """Busca la subcategoría en el catálogo (sin importar tildes ni mayúsculas); si no existe, la crea.
    Si no se escribió, la deduce del concepto o usa la subcategoría "Otros" de esa categoría,
    para que ningún gasto quede sin clasificar. Devuelve (id_subcategoria, nombre_estandar)."""
    if not id_categoria:
        return None, None
    if not clave_texto(nombre):
        cur.execute("SELECT codigo FROM categorias_gasto WHERE id_categoria = %s;", (id_categoria,))
        fila = cur.fetchone()
        codigo, sugerida = sugerir_categoria(concepto) if concepto else (None, None)
        if fila and codigo == fila['codigo'] and sugerida:
            nombre = sugerida
        else:
            cur.execute("""SELECT nombre FROM subcategorias_gasto WHERE id_categoria = %s AND clave LIKE 'otro%%'
                           ORDER BY LENGTH(nombre) LIMIT 1;""", (id_categoria,))
            otro = cur.fetchone()
            nombre = otro['nombre'] if otro else 'Otros'
    nombre = oracion(nombre)
    clave = clave_texto(nombre)
    cur.execute("""SELECT id_subcategoria, nombre FROM subcategorias_gasto
                   WHERE id_categoria = %s AND clave = %s;""", (id_categoria, clave))
    fila = cur.fetchone()
    if fila:
        return fila['id_subcategoria'], fila['nombre']
    cur.execute("""INSERT INTO subcategorias_gasto (id_categoria, nombre, clave) VALUES (%s, %s, %s)
                   RETURNING id_subcategoria;""", (id_categoria, nombre[:60], clave))
    return cur.fetchone()['id_subcategoria'], nombre[:60]


def catalogo_categorias(cur):
    """Categorías con sus subcategorías y las reglas de palabras, para los formularios."""
    cur.execute("SELECT id_categoria, codigo, nombre FROM categorias_gasto WHERE activo ORDER BY orden;")
    cats = cur.fetchall()
    cur.execute("""SELECT id_categoria, nombre FROM subcategorias_gasto WHERE activo
                   ORDER BY id_categoria, nombre;""")
    subs = {}
    for s in cur.fetchall():
        subs.setdefault(s['id_categoria'], []).append(s['nombre'])
    return {
        'categorias': [{'id': c['id_categoria'], 'codigo': c['codigo'], 'nombre': c['nombre'],
                        'subcategorias': subs.get(c['id_categoria'], [])} for c in cats],
        'reglas': [[p, c, s] for p, c, s in REGLAS_CATEGORIA],
    }


def nombre_persona(texto):
    """'juan PÉREZ' se deja como está si ya tiene mayúsculas y minúsculas; 'JUAN PEREZ' o 'juan perez' → 'Juan Perez'."""
    t = limpiar_texto(texto)
    if not t:
        return None
    if t == t.lower() or t == t.upper():
        t = ' '.join(p if p.lower() in ('de', 'del', 'la', 'las', 'los', 'y') and i else p.capitalize()
                     for i, p in enumerate(t.lower().split(' ')))
    return t


def solo_dni(texto):
    t = solo_digitos(texto)
    return t[:8] if t else None


# ---------------------------------------------------------------------------
# DETECCIÓN DE GASTOS REPETIDOS (aunque estén escritos distinto)
# ---------------------------------------------------------------------------
def parecido_texto(a, b):
    """0 a 1: qué tan parecidos son dos textos, sin importar tildes, mayúsculas ni signos."""
    from difflib import SequenceMatcher
    ca, cb = clave_texto(a), clave_texto(b)
    if not ca or not cb:
        return 0.0
    if ca in cb or cb in ca:
        return max(0.75, SequenceMatcher(None, ca, cb).ratio())
    pa, pb = set(clave_palabras(a)), set(clave_palabras(b))
    comunes = len(pa & pb) / max(1, min(len(pa), len(pb)))
    return max(SequenceMatcher(None, ca, cb).ratio(), comunes * 0.9)


def clave_palabras(texto):
    """Palabras significativas (sin tildes, sin 'de', 'para', 'xa'...)."""
    vacias = {'de', 'del', 'la', 'el', 'los', 'las', 'para', 'xa', 'por', 'con', 'en', 'y', 'a', 'x', 'un', 'una'}
    t = unicodedata.normalize('NFKD', str(texto or '').lower())
    t = ''.join(ch for ch in t if not unicodedata.combining(ch))
    return [p for p in re.findall(r'[a-z0-9]+', t) if p not in vacias and len(p) > 1]


def buscar_repetido(cur, fecha, monto, concepto, numero=None, excluir=None):
    """
    Compara un gasto con lo ya guardado. Devuelve None o
    {'nivel': 'repetido' | 'parecido', 'mensaje': ..., 'id_gasto': ...}.
      repetido = casi seguro que ya está (mismo comprobante, o mismo día + monto + concepto parecido)
      parecido = conviene revisar (mismo monto en días cercanos, o mismo concepto el mismo día con otro monto)
    """
    from datetime import timedelta
    if isinstance(fecha, str):
        try:
            fecha = date.fromisoformat(fecha[:10])
        except ValueError:
            return None
    if not fecha:
        return None
    numero = (numero or '').strip().upper() or None
    cur.execute("""SELECT id_gasto, fecha, monto, concepto, numero_comprobante FROM gastos
                   WHERE (fecha BETWEEN %s AND %s OR (%s IS NOT NULL AND UPPER(numero_comprobante) = %s))
                     AND (%s IS NULL OR id_gasto <> %s)
                   ORDER BY fecha DESC LIMIT 300;""",
                (fecha - timedelta(days=3), fecha + timedelta(days=3), numero, numero, excluir, excluir))
    mejor = None
    for g in cur.fetchall():
        mismo_monto = monto is not None and abs(float(g['monto']) - float(monto)) < 0.01
        mismo_dia = g['fecha'] == fecha
        sim = parecido_texto(concepto, g['concepto'])
        txt = f"«{g['concepto']}» del {g['fecha']:%d/%m/%Y} por S/ {float(g['monto']):,.2f}"
        if numero and (g['numero_comprobante'] or '').upper() == numero and (mismo_monto or sim >= 0.5):
            return {'nivel': 'repetido', 'mensaje': f'Mismo comprobante N° {numero} que {txt}', 'id_gasto': g['id_gasto']}
        if mismo_dia and mismo_monto and sim >= 0.45:
            return {'nivel': 'repetido', 'mensaje': f'Parece ya registrado: {txt}', 'id_gasto': g['id_gasto']}
        candidato = None
        if mismo_monto and (sim >= 0.45 or mismo_dia):
            candidato = f'Mismo monto que {txt}'
        elif mismo_dia and sim >= 0.8:
            candidato = f'Mismo concepto ese día pero con otro monto: {txt}'
        elif numero and (g['numero_comprobante'] or '').upper() == numero:
            candidato = f'Mismo N° de comprobante que {txt}'
        if candidato and not mejor:
            mejor = {'nivel': 'parecido', 'mensaje': candidato, 'id_gasto': g['id_gasto']}
    return mejor


# ---------------------------------------------------------------------------
# COSTOS PROPIOS DE UN VIAJE → líneas en Gastos
# ---------------------------------------------------------------------------
COSTOS_VIAJE = [  # (columna en viajes, categoría, subcategoría, texto)
    ('alquiler_camioneta', 'ALQ', 'Camionetas', 'Alquiler de camioneta'),
    ('combustible', 'GASO', 'Camioneta', 'Combustible de la camioneta'),
    ('otros_costos', 'OPE', 'Pasajes y movilidad', 'Pasajes y otros costos'),
]


def sincronizar_costos_viaje(cur, id_viaje, id_usuario):
    """Crea, actualiza o borra las líneas de Gastos de un viaje según sus costos."""
    cur.execute("SELECT * FROM viajes WHERE id_viaje = %s;", (id_viaje,))
    v = cur.fetchone()
    if not v:
        return
    for col, codigo, sub, texto in COSTOS_VIAJE:
        monto = round(float(v.get(col) or 0), 2)
        cur.execute("SELECT id_categoria FROM categorias_gasto WHERE codigo = %s;", (codigo,))
        id_cat = cur.fetchone()['id_categoria']
        concepto = f"{texto} - viaje a {v['destino']}" + (f" ({v['vehiculo']})" if v.get('vehiculo') else '')
        cur.execute("SELECT id_gasto FROM gastos WHERE id_viaje = %s AND id_categoria = %s AND origen = 'viaje';", (id_viaje, id_cat))
        g = cur.fetchone()
        if g and monto > 0:
            cur.execute("UPDATE gastos SET fecha = %s, monto = %s, concepto = %s, id_empleado = %s WHERE id_gasto = %s;",
                        (v['fecha'], monto, concepto[:200], v.get('id_empleado'), g['id_gasto']))
        elif g:
            cur.execute("DELETE FROM gastos WHERE id_gasto = %s;", (g['id_gasto'],))
        elif monto > 0:
            crear_gasto(cur, v['fecha'], codigo, concepto, monto, id_usuario, subcategoria=sub, origen='viaje',
                        id_categoria=id_cat, id_empleado=v.get('id_empleado'), id_viaje=id_viaje)
