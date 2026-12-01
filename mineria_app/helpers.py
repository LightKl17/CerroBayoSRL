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


def leer_archivo_respaldo(archivo):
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
        img.thumbnail((1600, 1600))
        salida = io.BytesIO()
        img.save(salida, 'JPEG', quality=80, optimize=True)
        return nombre.rsplit('.', 1)[0] + '.jpg', salida.getvalue(), 'image/jpeg'
    except ImportError:
        return nombre, datos, {'png': 'image/png', 'webp': 'image/webp'}.get(ext, 'image/jpeg')
    except Exception:
        raise ValueError('La imagen está dañada o no es una foto válida.')


def guardar_respaldo(cur, archivo, titulo, modulo, id_usuario, descripcion=None, id_gasto=None, id_viaje=None):
    """Guarda la foto o PDF en la tabla respaldos. Devuelve su id, o None si no se subió archivo."""
    leido = leer_archivo_respaldo(archivo)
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
                id_proveedor=None, id_empleado=None):
    """Inserta una línea en el libro de gastos y devuelve su id."""
    if proveedor and not id_proveedor:
        id_proveedor = obtener_proveedor(cur, proveedor)
    if not id_categoria:
        cur.execute("SELECT id_categoria FROM categorias_gasto WHERE codigo = %s;", (codigo_categoria,))
        id_categoria = cur.fetchone()['id_categoria']
    cur.execute("""
        INSERT INTO gastos (fecha, id_categoria, subcategoria, concepto, monto, proveedor, tipo_comprobante,
                            numero_comprobante, origen, id_compra, id_mantenimiento, id_procesamiento, id_usuario,
                            id_proveedor, id_empleado)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id_gasto;
    """, (fecha, id_categoria, subcategoria, concepto[:200], monto, proveedor, tipo_comprobante,
          numero_comprobante, origen, id_compra, id_mantenimiento, id_procesamiento, id_usuario,
          id_proveedor, id_empleado))
    return cur.fetchone()['id_gasto']


def obtener_cliente(cur, razon_social, ruc):
    """Devuelve el id del cliente con ese RUC; si no existe, lo crea en el catálogo."""
    cur.execute("""
        INSERT INTO catalogo_clientes (razon_social, ruc) VALUES (%s, %s)
        ON CONFLICT (ruc) DO UPDATE SET razon_social = EXCLUDED.razon_social
        RETURNING id_cliente;
    """, (razon_social.strip(), ruc.strip()))
    return cur.fetchone()['id_cliente']


def obtener_proveedor(cur, razon_social, ruc=None):
    """Devuelve el id del proveedor (por RUC o por nombre); si no existe, lo crea."""
    nombre = (razon_social or '').strip()
    ruc = (ruc or '').strip() or None
    if not nombre and not ruc:
        return None
    if ruc:
        cur.execute("SELECT id_proveedor FROM catalogo_proveedores WHERE ruc = %s;", (ruc,))
        fila = cur.fetchone()
        if fila:
            return fila['id_proveedor']
    cur.execute("SELECT id_proveedor, ruc FROM catalogo_proveedores WHERE UPPER(TRIM(razon_social)) = UPPER(%s);", (nombre,))
    fila = cur.fetchone()
    if fila:
        if ruc and not fila['ruc']:
            cur.execute("UPDATE catalogo_proveedores SET ruc = %s WHERE id_proveedor = %s;", (ruc, fila['id_proveedor']))
        return fila['id_proveedor']
    cur.execute("INSERT INTO catalogo_proveedores (razon_social, ruc) VALUES (%s, %s) RETURNING id_proveedor;",
                (nombre or ruc, ruc))
    return cur.fetchone()['id_proveedor']
