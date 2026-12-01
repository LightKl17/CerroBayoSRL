from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.security import check_password_hash
from config import get_db_connection
from decoradores import registrar_auditoria

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        conn = get_db_connection()
        cur = conn.cursor()
        
        # Busca al usuario activo con su rol y id de empleado correspondiente
        cur.execute("""
            SELECT u.id_usuario, u.username, u.password_hash, e.id_empleado, e.id_rol, r.nombre_rol
            FROM usuarios u
            JOIN empleados e ON e.id_empleado = u.id_empleado
            JOIN roles r ON r.id_rol = e.id_rol
            WHERE u.username = %s AND u.activo = TRUE
        """, (username,))
        user = cur.fetchone()
        
        cur.close()
        conn.close()

        # Compara la contraseña ingresada con el hash encriptado
        if user and check_password_hash(user['password_hash'], password):
            session.permanent = True
            session['user_id'] = user['id_usuario']
            session['username'] = user['username']
            session['id_empleado'] = user['id_empleado']
            session['id_rol'] = user['id_rol']
            session['nombre_rol'] = user['nombre_rol']

            registrar_auditoria('Inicio de sesión', 'login', 'info')
            flash(f'¡Bienvenido/a {user["username"]}!', 'success')
            return redirect(url_for('dashboard'))

        registrar_auditoria(f'Intento de inicio de sesión fallido para "{(username or "")[:40]}"', 'login', 'error')
        flash('Usuario o contraseña incorrectos.', 'danger')

    return render_template('login.html')

@auth_bp.route('/logout')
def logout():
    if session.get('user_id'):
        registrar_auditoria('Cierre de sesión', 'login', 'info')
    session.clear()
    flash('Has cerrado sesión correctamente.', 'info')
    return redirect(url_for('auth.login'))