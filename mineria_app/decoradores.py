"""
Seguridad compartida por todos los módulos: login, permisos por rol y bitácora de auditoría.
"""
from functools import wraps
from flask import session, redirect, url_for, flash, request, g
from config import get_db_connection

ACCIONES_VALIDAS = ('puede_ver', 'puede_crear', 'puede_editar', 'puede_eliminar')


def login_required(f):
    """Verifica que haya un usuario autenticado en sesión."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Por favor, inicia sesión para acceder al sistema.', 'warning')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated_function


def permisos_del_rol():
    """
    Devuelve {nombre_modulo: {puede_ver, puede_crear, ...}} del rol en sesión.
    Se consulta una sola vez por petición y se guarda en flask.g.
    """
    if 'permisos' in g:
        return g.permisos
    permisos = {}
    id_rol = session.get('id_rol')
    if id_rol:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT m.nombre_modulo, p.puede_ver, p.puede_crear, p.puede_editar, p.puede_eliminar
            FROM permisos_modulo p
            JOIN modulos m ON m.id_modulo = p.id_modulo
            WHERE p.id_rol = %s
        """, (id_rol,))
        for fila in cur.fetchall():
            permisos[fila['nombre_modulo']] = fila
        cur.close()
        conn.close()
    g.permisos = permisos
    return permisos


def tiene_permiso(modulo_nombre, accion='puede_ver'):
    if accion not in ACCIONES_VALIDAS:
        return False
    fila = permisos_del_rol().get(modulo_nombre)
    return bool(fila and fila.get(accion))


def requerir_permiso(modulo_nombre, accion='puede_ver'):
    """
    Protege rutas según la matriz permisos_modulo de la BD.
    En peticiones POST a una ruta protegida con 'puede_ver', exige además 'puede_crear'.
    """
    if accion not in ACCIONES_VALIDAS:
        raise ValueError(f'Acción de permiso no válida: {accion}')

    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if not session.get('id_rol'):
                return redirect(url_for('auth.login'))

            accion_real = accion
            if request.method == 'POST' and accion == 'puede_ver':
                accion_real = 'puede_crear'

            if not tiene_permiso(modulo_nombre, accion_real):
                flash(f'No tienes privilegios ({accion_real}) para el módulo: {modulo_nombre}.', 'danger')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return wrapper
    return decorator


def registrar_auditoria(accion, modulo=None, resultado='ok', id_usuario=None):
    """Guarda una línea en auditoria_logs. Nunca interrumpe la operación si falla."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        ip = request.headers.get('X-Forwarded-For', request.remote_addr or '')[:45] if request else None
        cur.execute("""
            INSERT INTO auditoria_logs (id_usuario, accion, modulo, resultado, ip)
            VALUES (%s, %s, %s, %s, %s)
        """, (id_usuario or session.get('user_id'), accion[:255], modulo, resultado, ip))
        conn.commit()
        cur.close()
        conn.close()
    except Exception:
        pass
