"""
LECTURA DE FOTOS CON IA

Se sube la foto de una hoja del cuaderno o de una boleta/factura. La IA (Claude, de Anthropic)
lee cada línea y propone fecha, concepto, monto, comprobante, proveedor y categoría.
La persona revisa todo en una tabla, corrige lo que haga falta y recién ahí se guarda.

Requiere la variable de entorno ANTHROPIC_API_KEY (en Render → Environment).
Opcional: ANTHROPIC_MODEL para elegir el modelo.
"""
import base64
import io
import json
import os
import re
import urllib.error
import urllib.request
from datetime import date, datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from config import get_db_connection
from decoradores import login_required, requerir_permiso
from helpers import (leer_archivo_respaldo, guardar_respaldo, catalogo_categorias, sugerir_categoria, obtener_proveedor,
                     nombre_proveedor, obtener_subcategoria, oracion, mayusculas, a_numero, TIPOS_COMPROBANTE,
                     buscar_repetido, parecido_texto)

lectura_bp = Blueprint('lectura', __name__)

URL_API = 'https://api.anthropic.com/v1/messages'
MODELO_POR_DEFECTO = 'claude-sonnet-5-5'


def ia_configurada():
    return bool(os.environ.get('ANTHROPIC_API_KEY'))


def fecha_de_la_foto(contenido):
    """Lee la fecha en que se tomó la foto (metadatos EXIF), si el celular la guardó."""
    try:
        from PIL import Image
        exif = Image.open(io.BytesIO(contenido)).getexif()
        valor = exif.get(36867) or exif.get_ifd(0x8769).get(36867) or exif.get(306)
        return datetime.strptime(str(valor)[:19], '%Y:%m:%d %H:%M:%S').date() if valor else None
    except Exception:
        return None


def _instrucciones(catalogo, anio):
    categorias = '\n'.join(f"- {c['codigo']}: {c['nombre']} (subcategorías: {', '.join(c['subcategorias'])})"
                           for c in catalogo['categorias'])
    return f"""Eres el asistente contable de una pequeña minera en Áncash, Perú. La imagen es una hoja de cuaderno
escrita a mano con gastos, o una boleta, factura o nota de venta. Lee TODAS las líneas de gasto.

Reglas de lectura:
- Montos en soles. "1,552.50" = 1552.50. Si una línea no tiene monto, monto = null.
- Fechas como "03/11/26" son día/mes/año → "2026-11-03". Si falta el año usa {anio}.
- "xa" significa "para". "p." o "m.p." son materiales.
- Comprobantes: "F." o "Fac." = Factura; "N.O." o "N.Op." = N° operación; "N.V." = Nota de venta; "G.R." = Guía de remisión;
  "R." o "R.N°" = Recibo; "B." = Boleta; "efectivo" = Efectivo.
- Si una línea está tachada, NO la incluyas en "filas"; menciónala en "notas".
- Si es una boleta o factura con varios productos, devuelve UNA fila por producto con su importe,
  y pon el nombre del negocio en "proveedor" de cada fila.
- Marca "dudoso": true si una cifra, un número de comprobante o un nombre no se lee con claridad.

Clasifica cada fila con uno de estos códigos de categoría y una subcategoría de su lista:
{categorias}

Responde SOLO con JSON válido, sin texto adicional, con esta forma:
{{"tipo_documento": "cuaderno" | "boleta" | "factura" | "otro",
  "filas": [{{"fecha": "YYYY-MM-DD" o null, "concepto": "texto", "monto": número o null,
             "proveedor": "texto" o null, "tipo_comprobante": "Factura" | "Boleta" | "Nota de venta" | "N° operación" | "Recibo" | "Guía de remisión" | "Efectivo" | null,
             "numero_comprobante": "texto" o null, "categoria": "CÓDIGO", "subcategoria": "texto",
             "dudoso": true | false, "nota": "texto corto o vacío"}}],
  "notas": "observaciones generales (líneas tachadas, partes ilegibles)"}}"""


def _llamar_api(imagen_jpeg, instrucciones):
    """Envía la foto a la API de Anthropic y devuelve el texto de la respuesta."""
    cuerpo = {
        'model': os.environ.get('ANTHROPIC_MODEL') or MODELO_POR_DEFECTO,
        'max_tokens': 8000,
        'messages': [{'role': 'user', 'content': [
            {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg',
                                         'data': base64.b64encode(imagen_jpeg).decode()}},
            {'type': 'text', 'text': instrucciones}]}],
    }
    pedido = urllib.request.Request(URL_API, data=json.dumps(cuerpo).encode(), method='POST', headers={
        'x-api-key': os.environ.get('ANTHROPIC_API_KEY', ''), 'anthropic-version': '2023-06-01',
        'content-type': 'application/json'})
    try:
        with urllib.request.urlopen(pedido, timeout=150) as r:
            datos = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detalle = e.read().decode(errors='ignore')[:300]
        if e.code == 401:
            raise ValueError('La clave ANTHROPIC_API_KEY no es válida. Revísala en Render → Environment.')
        if e.code in (402, 403) or 'credit' in detalle.lower():
            raise ValueError('La cuenta de Anthropic no tiene saldo o permiso. Revisa la facturación en console.anthropic.com.')
        if e.code == 404:
            raise ValueError('El modelo configurado no existe. Revisa ANTHROPIC_MODEL en Render → Environment.')
        raise ValueError(f'El servicio de IA respondió con error {e.code}. Intenta de nuevo en un momento.')
    except (urllib.error.URLError, TimeoutError):
        raise ValueError('No hubo conexión con el servicio de IA. Revisa el internet e intenta de nuevo.')
    return ''.join(b.get('text', '') for b in datos.get('content', []) if b.get('type') == 'text')


def _interpretar(texto):
    """Saca el JSON de la respuesta (aunque venga con ``` o texto alrededor)."""
    t = texto.strip()
    t = re.sub(r'^```(?:json)?|```$', '', t, flags=re.M).strip()
    inicio, fin = t.find('{'), t.rfind('}')
    if inicio < 0 or fin < 0:
        raise ValueError('La IA no devolvió una lectura válida. Prueba con una foto más nítida y de frente.')
    return json.loads(t[inicio:fin + 1])


def _fecha(valor, respaldo):
    if not valor:
        return respaldo, True
    for formato in ('%Y-%m-%d', '%d/%m/%Y', '%d/%m/%y', '%d-%m-%Y'):
        try:
            return datetime.strptime(str(valor).strip(), formato).date(), False
        except ValueError:
            continue
    return respaldo, True


def preparar_filas(cur, lectura, catalogo, fecha_respaldo):
    """Valida lo que leyó la IA: categoría correcta, fecha, monto y posibles duplicados."""
    por_codigo = {c['codigo']: c for c in catalogo['categorias']}
    filas = []
    for f in lectura.get('filas') or []:
        concepto = oracion(f.get('concepto')) or 'Gasto sin descripción'
        codigo = (f.get('categoria') or '').upper()
        sub = f.get('subcategoria')
        if codigo not in por_codigo:
            codigo, sub = sugerir_categoria(concepto)
            codigo = codigo if codigo in por_codigo else 'OPE'
        fecha, fecha_dudosa = _fecha(f.get('fecha'), fecha_respaldo)
        monto = f.get('monto')
        try:
            monto = round(float(monto), 2) if monto not in (None, '') else None
        except (TypeError, ValueError):
            monto = None
        tipo = f.get('tipo_comprobante') if f.get('tipo_comprobante') in TIPOS_COMPROBANTE else None
        numero = mayusculas(f.get('numero_comprobante'))
        nota = (f.get('nota') or '').strip()
        dudoso = bool(f.get('dudoso')) or fecha_dudosa or monto is None
        if monto is None:
            nota = (nota + ' · Sin monto en la foto').strip(' ·')
        aviso = buscar_repetido(cur, fecha, monto, concepto, numero)
        for previa in filas:            # la misma línea dos veces en la foto
            if (not aviso and previa['fecha'] == fecha.isoformat() and previa['monto'] == monto and monto is not None
                    and parecido_texto(previa['concepto'], concepto) >= 0.6):
                aviso = {'nivel': 'repetido', 'mensaje': f"Repetida dentro de la misma foto (igual a la fila {filas.index(previa) + 1})"}
        duplicado = aviso['mensaje'] if aviso and aviso['nivel'] == 'repetido' else None
        posible = aviso['mensaje'] if aviso and aviso['nivel'] == 'parecido' else None
        dudoso = dudoso or bool(posible)
        filas.append({'fecha': fecha.isoformat(), 'concepto': concepto, 'monto': monto, 'proveedor': mayusculas(f.get('proveedor')),
                      'tipo_comprobante': tipo, 'numero_comprobante': numero, 'id_categoria': por_codigo[codigo]['id'],
                      'subcategoria': sub or '', 'dudoso': dudoso, 'nota': nota, 'duplicado': duplicado, 'posible': posible,
                      'incluir': duplicado is None})
    return filas


@lectura_bp.route('/gastos/leer-foto', methods=['GET', 'POST'])
@login_required
@requerir_permiso('gastos', 'puede_crear')
def leer_foto():
    conn = get_db_connection()
    cur = conn.cursor()
    catalogo = catalogo_categorias(cur)
    if request.method == 'GET':
        cur.close()
        conn.close()
        return render_template('leer_foto.html', configurada=ia_configurada(), filas=None, catalogo=catalogo)
    try:
        if not ia_configurada():
            raise ValueError('La lectura con IA aún no está activada: falta ANTHROPIC_API_KEY en Render → Environment.')
        archivo = request.files.get('foto')
        if not archivo or not archivo.filename:
            raise ValueError('Toma o elige una foto.')
        crudo = archivo.read()
        archivo.stream.seek(0)
        fecha_foto = fecha_de_la_foto(crudo)
        nombre, contenido, mime = leer_archivo_respaldo(archivo, lado_max=2200)
        if mime == 'application/pdf':
            raise ValueError('Para leer con IA sube una foto (JPG o PNG), no un PDF.')
        texto = _llamar_api(contenido, _instrucciones(catalogo, (fecha_foto or date.today()).year))
        lectura = _interpretar(texto)
        id_respaldo = guardar_respaldo(cur, None, request.form.get('titulo') or f"Foto leída con IA ({date.today():%d/%m/%Y})",
                                       'gastos', session.get('user_id'), descripcion='Leída con IA',
                                       leido=(nombre, contenido, mime))
        filas = preparar_filas(cur, lectura, catalogo, fecha_foto or date.today())
        conn.commit()
        if not filas:
            flash('La IA no encontró líneas de gasto en la foto. Prueba con una foto más nítida.', 'warning')
        cur.close()
        conn.close()
        return render_template('leer_foto.html', configurada=True, filas=filas, catalogo=catalogo, id_respaldo=id_respaldo,
                               notas=lectura.get('notas'), tipo_documento=lectura.get('tipo_documento'),
                               fecha_foto=fecha_foto, tipos_comprobante=TIPOS_COMPROBANTE)
    except Exception as e:
        conn.rollback()
        flash(f'No se pudo leer la foto: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('lectura.leer_foto'))


@lectura_bp.route('/gastos/leer-foto/guardar', methods=['POST'])
@login_required
@requerir_permiso('gastos', 'puede_crear')
def guardar_lectura():
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        id_respaldo = request.form.get('id_respaldo', type=int)
        incluir = set(request.form.getlist('incluir'))
        campos = {k: request.form.getlist(k) for k in ('fecha', 'concepto', 'monto', 'proveedor', 'tipo_comprobante',
                                                         'numero_comprobante', 'id_categoria', 'subcategoria', 'verificar', 'nota')}
        guardados, total, primero = 0, 0.0, None
        for i in range(len(campos['concepto'])):
            if str(i) not in incluir:
                continue
            concepto = oracion(campos['concepto'][i])
            if not concepto:
                raise ValueError(f'Fila {i + 1}: falta el concepto.')
            monto = a_numero(campos['monto'][i], None)
            if monto is None or monto < 0:
                monto = 0.0
            id_cat = int(campos['id_categoria'][i])
            id_prov = obtener_proveedor(cur, campos['proveedor'][i]) if (campos['proveedor'][i] or '').strip() else None
            id_sub, sub = obtener_subcategoria(cur, id_cat, campos['subcategoria'][i], concepto)
            por_verificar = campos['verificar'][i] == '1' or monto == 0
            cur.execute("""
                INSERT INTO gastos (fecha, id_categoria, id_subcategoria, subcategoria, concepto, monto, proveedor, id_proveedor,
                                    tipo_comprobante, numero_comprobante, por_verificar, observacion, fuente,
                                    id_respaldo_origen, id_usuario)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'Foto leída con IA', %s, %s) RETURNING id_gasto;
            """, (campos['fecha'][i], id_cat, id_sub, sub, concepto, monto, nombre_proveedor(cur, id_prov), id_prov,
                  campos['tipo_comprobante'][i] or None, mayusculas(campos['numero_comprobante'][i]), por_verificar,
                  oracion(campos['nota'][i]), id_respaldo, session.get('user_id')))
            id_gasto = cur.fetchone()['id_gasto']
            primero = primero or id_gasto
            guardados += 1
            total += monto
        if not guardados:
            raise ValueError('No marcaste ninguna fila para guardar.')
        if id_respaldo and primero:
            cur.execute("UPDATE respaldos SET id_gasto = COALESCE(id_gasto, %s) WHERE id_respaldo = %s;", (primero, id_respaldo))
        conn.commit()
        flash(f'Se guardaron {guardados} gasto(s) leídos de la foto, por S/ {total:,.2f}.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'No se guardaron los gastos: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('lectura.leer_foto'))
    cur.close()
    conn.close()
    return redirect(url_for('control.modulo_gastos', periodo='todos'))
