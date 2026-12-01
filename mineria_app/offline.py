"""
MODO SIN INTERNET (app instalable)

  * /sw.js y /manifest.webmanifest: permiten instalar la app en el celular y guardar las pantallas.
  * Los formularios se envían con fetch. Si no hay señal, quedan en una cola en el teléfono
    (static/js/offline.js) y se envían solos cuando vuelve la conexión.
  * Cada envío lleva un código único (cabecera X-Id-Envio). Si llega dos veces (por ejemplo,
    se cortó la señal justo después de guardar), la segunda vez NO se vuelve a guardar.
"""
import json
import os
from urllib.parse import quote
from flask import Blueprint, request, session, send_from_directory, make_response, jsonify
from config import get_db_connection

offline_bp = Blueprint('offline', __name__)
CARPETA_STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')


@offline_bp.route('/sw.js')
def service_worker():
    r = make_response(send_from_directory(CARPETA_STATIC, 'sw.js', mimetype='application/javascript'))
    r.headers['Service-Worker-Allowed'] = '/'
    r.headers['Cache-Control'] = 'no-cache'
    return r


@offline_bp.route('/manifest.webmanifest')
def manifest():
    r = make_response(send_from_directory(CARPETA_STATIC, 'manifest.webmanifest', mimetype='application/manifest+json'))
    r.headers['Cache-Control'] = 'no-cache'
    return r


def _id_envio():
    valor = (request.headers.get('X-Id-Envio') or '').strip()
    return valor[:64] if valor and all(c.isalnum() or c == '-' for c in valor) else None


@offline_bp.before_app_request
def envio_repetido():
    """Si este envío ya se guardó antes, devuelve el mismo resultado sin volver a guardarlo."""
    id_envio = _id_envio()
    if request.method != 'POST' or not id_envio or not session.get('user_id'):
        return None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT ok, mensaje, redirect FROM envios_offline WHERE id_envio = %s AND id_usuario = %s;",
                    (id_envio, session.get('user_id')))
        fila = cur.fetchone()
        cur.close()
        conn.close()
    except Exception:
        return None
    if fila:
        return jsonify({'ok': fila['ok'], 'mensaje': fila['mensaje'], 'redirect': fila['redirect'], 'repetido': True})
    return None


@offline_bp.after_app_request
def respuesta_para_la_app(response):
    """
    Para los envíos hechos desde offline.js: en vez de redirigir, responde en JSON con el
    resultado y el mensaje. Los envíos guardados con éxito quedan registrados por su código.
    """
    modo = request.headers.get('X-Sincronizar')
    if request.method != 'POST' or modo not in ('vivo', 'cola'):
        return response
    mensajes = session.get('_flashes') or []
    categoria, mensaje = mensajes[-1] if mensajes else ('info', '')
    destino = response.headers.get('Location', '')
    a_login = '/login' in destino
    ok = categoria == 'success'
    resultado = 'login' if a_login else ('ok' if ok else 'error')
    if modo == 'cola':
        session.pop('_flashes', None)          # el mensaje se muestra en la lista de pendientes
    if 300 <= response.status_code < 400:
        id_envio = _id_envio()
        if ok and id_envio and session.get('user_id'):
            try:
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute("""INSERT INTO envios_offline (id_envio, id_usuario, ruta, ok, mensaje, redirect)
                               VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (id_envio) DO NOTHING;""",
                            (id_envio, session.get('user_id'), request.path[:200], ok, mensaje, destino[:300]))
                conn.commit()
                cur.close()
                conn.close()
            except Exception:
                pass
        nueva = make_response(json.dumps({'ok': ok, 'mensaje': mensaje, 'redirect': destino, 'resultado': resultado}), 200)
        nueva.headers['Content-Type'] = 'application/json'
        for cookie in response.headers.getlist('Set-Cookie'):
            nueva.headers.add('Set-Cookie', cookie)
        response = nueva
    response.headers['X-Resultado'] = resultado
    response.headers['X-Mensaje'] = quote(mensaje or '')
    return response
