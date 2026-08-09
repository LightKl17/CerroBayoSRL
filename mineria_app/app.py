from functools import wraps
import os
from flask import Flask, render_template, session, redirect, url_for, flash, request
from config import get_db_connection
from auth import auth_bp
from helpers import obtener_menu_agrupado

app = Flask(__name__)
# Clave secreta para firmar las cookies de sesión.
# En producción, defínela como variable de entorno SECRET_KEY (no la dejes fija en el código).
app.secret_key = os.environ.get('SECRET_KEY', 'clave_secreta_sistema_minero_2026')

# Registrar el Blueprint para Login y Logout
app.register_blueprint(auth_bp)


# ---------------------------------------------------------------------
# DECORADORES DE SEGURIDAD Y PERMISOS
# ---------------------------------------------------------------------

def login_required(f):
    """Verifica que haya un usuario autenticado en sesión."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Por favor, inicia sesión para acceder al sistema.', 'warning')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated_function


def requerir_permiso(modulo_nombre, accion='puede_ver'):
    """
    Protege rutas específicas según la matriz permisos_modulo de la BD.
    Acciones posibles: puede_ver, puede_crear, puede_editar, puede_eliminar
    """
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            id_rol = session.get('id_rol')
            if not id_rol:
                return redirect(url_for('auth.login'))

            conn = get_db_connection()
            cur = conn.cursor()
            
            query = f"""
                SELECT p.{accion}
                FROM permisos_modulo p
                JOIN modulos m ON m.id_modulo = p.id_modulo
                WHERE p.id_rol = %s AND m.nombre_modulo = %s
            """
            cur.execute(query, (id_rol, modulo_nombre))
            permiso = cur.fetchone()
            cur.close()
            conn.close()

            if not permiso or not permiso.get(accion):
                flash(f'No tienes privilegios ({accion}) para acceder al módulo: {modulo_nombre}.', 'danger')
                return redirect(url_for('dashboard'))

            return f(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------------
# INYECTOR DEL SIDEBAR DINÁMICO (CONTEXT PROCESSOR)
# ---------------------------------------------------------------------

@app.context_processor
def inject_sidebar():
    """Inyecta la variable 'menu_agrupado' en TODAS las plantillas HTML automáticamente."""
    if 'id_rol' in session and 'nombre_rol' in session:
        menu = obtener_menu_agrupado(session['id_rol'], session['nombre_rol'])
        return dict(menu_agrupado=menu)
    return dict(menu_agrupado=[])


# ---------------------------------------------------------------------
# RUTAS DE LA APLICACIÓN
# ---------------------------------------------------------------------

@app.route('/')
@app.route('/dashboard')
@login_required
def dashboard():
    """Pantalla principal con métricas resumidas en tiempo real."""
    conn = get_db_connection()
    cur = conn.cursor()

    # 1. Total toneladas extraídas
    cur.execute("SELECT COALESCE(SUM(toneladas_extraidas), 0) AS total_ton FROM produccion;")
    total_prod = cur.fetchone()['total_ton']

    # 2. Total ventas registradas (S/)
    cur.execute("SELECT COALESCE(SUM(total), 0) AS total_ventas FROM ventas;")
    total_ventas = cur.fetchone()['total_ventas']

    # 3. Personal activo registrado
    cur.execute("SELECT COUNT(*) AS total_emp FROM empleados WHERE estado = 'activo';")
    total_emp = cur.fetchone()['total_emp']

    cur.close()
    conn.close()

    return render_template('dashboard.html', 
                           rol=session.get('nombre_rol'), 
                           usuario=session.get('username'),
                           total_prod=total_prod,
                           total_ventas=total_ventas,
                           total_emp=total_emp)


@app.route('/mi-asistencia')
@login_required
@requerir_permiso('asistencia', 'puede_ver')
def mi_asistencia():
    """Vista personalizada de asistencia para el usuario en sesión."""
    id_empleado = session.get('id_empleado')
    
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT fecha, hora_entrada, hora_salida, horas_trabajadas, turno
        FROM asistencia
        WHERE id_empleado = %s
        ORDER BY fecha DESC
    """, (id_empleado,))
    mis_registros = cur.fetchall()
    cur.close()
    conn.close()

    return render_template('mi_asistencia.html', asistencia=mis_registros)


@app.route('/produccion', methods=['GET', 'POST'])
@app.route('/operaciones', methods=['GET', 'POST'])
@login_required
@requerir_permiso('produccion', 'puede_ver')
def modulo_produccion():
    """
    Módulo unificado de Producción y Control Operativo:
    Relaciona Producción + Jornadas Laborales + Alimentación
    Calcula la eficiencia de extracción (TM/Hora) y costos.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    # REGISTRAR NUEVO PARTE DIARIO DE PRODUCCIÓN
    if request.method == 'POST':
        fecha = request.form.get('fecha')
        id_zona = request.form.get('id_zona')
        turno = request.form.get('turno')
        toneladas = request.form.get('toneladas')

        cur.execute("""
            INSERT INTO produccion (fecha, id_zona, turno, toneladas_extraidas, id_registrado_por)
            VALUES (%s, %s, %s, %s, %s)
        """, (fecha, id_zona, turno, toneladas, session.get('user_id')))
        conn.commit()
        flash('Reporte diario de producción guardado con éxito.', 'success')
        return redirect(url_for('modulo_produccion'))

    # REPORTE DE EFICIENCIA OPERATIVA (Cruce de tablas)
    cur.execute("""
        SELECT 
            p.fecha,
            p.turno,
            z.nombre AS zona,
            p.toneladas_extraidas,
            COUNT(DISTINCT a.id_empleado) AS obreros_presentes,
            COALESCE(SUM(a.horas_trabajadas), 0) AS total_horas_persona,
            COALESCE(al.costo, 0) AS costo_alimentacion,
            ROUND(
                CASE WHEN SUM(a.horas_trabajadas) > 0 
                     THEN p.toneladas_extraidas / SUM(a.horas_trabajadas) 
                     ELSE 0 END, 2
            ) AS tm_por_hora
        FROM produccion p
        JOIN zonas z ON z.id_zona = p.id_zona
        LEFT JOIN asistencia a ON a.fecha = p.fecha AND a.turno = p.turno
        LEFT JOIN alimentacion al ON al.fecha = p.fecha
        GROUP BY p.id_produccion, p.fecha, p.turno, z.nombre, p.toneladas_extraidas, al.costo
        ORDER BY p.fecha DESC;
    """)
    reporte = cur.fetchall()

    # Cargar zonas para el formulario modal
    cur.execute("SELECT id_zona, nombre FROM zonas;")
    zonas = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('control_operaciones.html', reporte=reporte, zonas=zonas)

# ---------------------------------------------------------------------
# MÓDULO DE PLANILLA Y PAGOS (PROCEDIMIENTO ALMACENADO)
# ---------------------------------------------------------------------
@app.route('/planilla', methods=['GET', 'POST'])
@login_required
@requerir_permiso('planilla', 'puede_ver')
def modulo_planilla():
    """
    Módulo de Gestión de Planilla y Nómina:
    Genera y calcula los sueldos netos aplicando descuentos AFP/ONP y horas trabajadas.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    # 1. GENERAR O CALCULAR PLANILLA PARA UN PERÍODO (Ej: 2026-08)
    if request.method == 'POST':
        periodo = request.form.get('periodo') # Formato 'YYYY-MM'

        try:
            # Crear la cabecera de la planilla si no existe
            cur.execute("""
                INSERT INTO planillas (periodo, id_generado_por)
                VALUES (%s, %s)
                ON CONFLICT (periodo) DO NOTHING
                RETURNING id_planilla;
            """, (periodo, session.get('user_id')))
            
            res = cur.fetchone()
            if res:
                id_planilla = res['id_planilla']
            else:
                cur.execute("SELECT id_planilla FROM planillas WHERE periodo = %s;", (periodo,))
                id_planilla = cur.fetchone()['id_planilla']

            # Calcular la boleta para todos los empleados activos usando la función SQL
            cur.execute("SELECT id_empleado FROM empleados WHERE estado = 'activo';")
            empleados = cur.fetchall()

            for emp in empleados:
                cur.execute("""
                    SELECT sp_generar_detalle_planilla(%s, %s);
                """, (id_planilla, emp['id_empleado']))

            conn.commit()
            flash(f'Planilla del período {periodo} procesada correctamente.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al generar la planilla: {str(e)}', 'danger')

        return redirect(url_for('modulo_planilla', id_planilla=id_planilla if 'id_planilla' in locals() else None))

    # 2. OBTENER PLANILLAS REGISTRADAS
    cur.execute("""
        SELECT p.id_planilla, p.periodo, p.estado, p.fecha_generacion,
               COUNT(d.id_detalle) AS total_empleados,
               COALESCE(SUM(d.sueldo_neto), 0) AS total_pagar
        FROM planillas p
        LEFT JOIN detalle_planilla d ON d.id_planilla = p.id_planilla
        GROUP BY p.id_planilla
        ORDER BY p.periodo DESC;
    """)
    planillas = cur.fetchall()

    # 3. DETALLE DE LA PLANILLA SELECCIONADA (O LA ÚLTIMA SI NO SE ESPECIFICA)
    id_planilla_sel = request.args.get('id_planilla')
    if not id_planilla_sel and planillas:
        id_planilla_sel = planillas[0]['id_planilla']

    detalles = []
    if id_planilla_sel:
        cur.execute("""
            SELECT e.dni, (e.nombres || ' ' || e.apellidos) AS empleado,
                   e.sistema_pension, e.afp_nombre,
                   d.sueldo_base, d.horas_trabajadas_periodo, d.bono_produccion,
                   d.aporte_pensionario, d.essalud_empleador, d.sueldo_neto
            FROM detalle_planilla d
            JOIN empleados e ON e.id_empleado = d.id_empleado
            WHERE d.id_planilla = %s
            ORDER BY e.apellidos;
        """, (id_planilla_sel,))
        detalles = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('planilla.html', planillas=planillas, detalles=detalles, id_sel=id_planilla_sel)



# ---------------------------------------------------------------------
# MÓDULO DE PROCESAMIENTO
# ---------------------------------------------------------------------
@app.route('/procesamiento', methods=['GET', 'POST'])
@login_required
@requerir_permiso('procesamiento', 'puede_ver')
def modulo_procesamiento():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        planta = request.form.get('planta_concentradora')
        lote = request.form.get('lote_origen')
        fecha = request.form.get('fecha')
        tm_procesadas = float(request.form.get('tm_procesadas') or 0)
        concentrado_kg = float(request.form.get('concentrado_kg') or 0)
        costo_maquila = float(request.form.get('costo_maquila') or 0)

        try:
            cur.execute("""
                INSERT INTO procesamiento (planta_concentradora, lote_origen, fecha, tm_procesadas, concentrado_kg, costo_maquila)
                VALUES (%s, %s, %s, %s, %s, %s);
            """, (planta, lote, fecha, tm_procesadas, concentrado_kg, costo_maquila))
            conn.commit()
            flash('Procesamiento guardado correctamente.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al guardar procesamiento: {str(e)}', 'danger')

        return redirect(url_for('modulo_procesamiento'))

    cur.execute("SELECT * FROM procesamiento ORDER BY fecha DESC, id_procesamiento DESC;")
    procesamientos = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('procesamiento.html', procesamientos=procesamientos)

# ---------------------------------------------------------------------
# MÓDULO DE ASISTENCIA GENERAL (Marcación de Campo)
# ---------------------------------------------------------------------
@app.route('/asistencia', methods=['GET', 'POST'])
@login_required
@requerir_permiso('asistencia', 'puede_ver')
def modulo_asistencia():
    """
    Control general de asistencia:
    Permite marcar entrada y salida de los obreros en el turno actual.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        accion = request.form.get('accion')  # 'entrada' o 'salida'
        id_empleado = request.form.get('id_empleado')
        fecha = request.form.get('fecha')
        turno = request.form.get('turno')
        hora = request.form.get('hora')

        try:
            if accion == 'entrada':
                cur.execute("""
                    INSERT INTO asistencia (id_empleado, fecha, hora_entrada, turno)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (id_empleado, fecha, turno) DO UPDATE
                    SET hora_entrada = EXCLUDED.hora_entrada;
                """, (id_empleado, fecha, hora, turno))
                flash('Entrada registrada correctamente.', 'success')
            elif accion == 'salida':
                cur.execute("""
                    UPDATE asistencia
                    SET hora_salida = %s
                    WHERE id_empleado = %s AND fecha = %s AND turno = %s;
                """, (hora, id_empleado, fecha, turno))
                flash('Salida registrada correctamente.', 'success')
            
            conn.commit()
        except Exception as e:
            conn.rollback()
            flash(f'Error en la marcación: {str(e)}', 'danger')

        return redirect(url_for('modulo_asistencia'))

    # Cargar lista de empleados activos para el desplegable
    cur.execute("SELECT id_empleado, dni, nombres, apellidos FROM empleados WHERE estado = 'activo' ORDER BY apellidos;")
    empleados = cur.fetchall()

    # Cargar marcaciones recientes
    cur.execute("""
        SELECT a.id_asistencia, a.fecha, a.turno, a.hora_entrada, a.hora_salida, a.horas_trabajadas,
               e.dni, (e.nombres || ' ' || e.apellidos) AS empleado
        FROM asistencia a
        JOIN empleados e ON e.id_empleado = a.id_empleado
        ORDER BY a.fecha DESC, a.hora_entrada DESC;
    """)
    registros = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('asistencia.html', empleados=empleados, registros=registros)


# ---------------------------------------------------------------------
# MÓDULO DE ALIMENTACIÓN / COMEDOR
# ---------------------------------------------------------------------
@app.route('/comedor', methods=['GET', 'POST'])
@app.route('/alimentacion', methods=['GET', 'POST'])
@login_required
@requerir_permiso('alimentacion', 'puede_ver')
def modulo_alimentacion():
    """
    Control de raciones y gastos de comedor en campamento.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        fecha = request.form.get('fecha')
        tipo_comida = request.form.get('tipo_comida')
        cantidad = request.form.get('cantidad_personas')
        costo = request.form.get('costo')
        id_responsable = request.form.get('id_responsable')

        try:
            cur.execute("""
                INSERT INTO alimentacion (fecha, tipo_comida, cantidad_personas, costo, id_responsable)
                VALUES (%s, %s, %s, %s, %s);
            """, (fecha, tipo_comida, cantidad, costo, id_responsable or None))
            conn.commit()
            flash('Registro de raciones guardado con éxito.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar comedor: {str(e)}', 'danger')

        return redirect(url_for('modulo_alimentacion'))

    cur.execute("SELECT id_empleado, (nombres || ' ' || apellidos) AS nombre FROM empleados WHERE estado = 'activo';")
    personal = cur.fetchall()

    cur.execute("""
        SELECT al.id_alimentacion, al.fecha, al.tipo_comida, al.cantidad_personas, al.costo,
               e.nombres || ' ' || e.apellidos AS responsable
        FROM alimentacion al
        LEFT JOIN empleados e ON e.id_empleado = al.id_responsable
        ORDER BY al.fecha DESC;
    """)
    registros = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('alimentacion.html', personal=personal, registros=registros)


# ---------------------------------------------------------------------
# MÓDULO DE VENTAS Y GUÍAS DE REMISIÓ
# ---------------------------------------------------------------------
@app.route('/ventas', methods=['GET', 'POST'])
@login_required
@requerir_permiso('ventas', 'puede_ver')
def modulo_ventas():
    """
    Control de comercialización de mineral y generación de Guías de Remisión.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        fecha = request.form.get('fecha')
        cliente = request.form.get('cliente')
        mineral = request.form.get('mineral')
        toneladas = request.form.get('toneladas')
        precio_tm = request.form.get('precio_tm')
        guia_remision = request.form.get('guia_remision')
        placa = request.form.get('placa')
        chofer = request.form.get('chofer')

        total = float(toneladas) * float(precio_tm)

        try:
            cur.execute("""
                INSERT INTO ventas (fecha, cliente, mineral, toneladas, precio_tm, total, guia_remision, placa, chofer, id_usuario)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
            """, (fecha, cliente, mineral, toneladas, precio_tm, total, guia_remision, placa, chofer, session.get('user_id')))
            conn.commit()
            flash('Venta y Guía de Remisión registradas con éxito.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar la venta: {str(e)}', 'danger')

        return redirect(url_for('modulo_ventas'))

    # Cargar historial de ventas
    cur.execute("""
        SELECT id_venta, fecha, cliente, mineral, toneladas, precio_tm, total, guia_remision, placa, chofer
        FROM ventas
        ORDER BY fecha DESC, id_venta DESC;
    """)
    ventas = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('ventas.html', ventas=ventas)


# ---------------------------------------------------------------------
# MÓDULO DE EMPLEADOS (RRHH)
# ---------------------------------------------------------------------
@app.route('/empleados', methods=['GET', 'POST'])
@login_required
@requerir_permiso('empleados', 'puede_ver')
def modulo_empleados():
    """
    Gestión de personal: Registro y administración de datos maestros de empleados.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        dni = request.form.get('dni')
        nombres = request.form.get('nombres')
        apellidos = request.form.get('apellidos')
        cargo = request.form.get('cargo')
        salario_base = request.form.get('salario_base')
        sistema_pension = request.form.get('sistema_pension')
        afp_nombre = request.form.get('afp_nombre') if sistema_pension == 'afp' else None
        id_rol = request.form.get('id_rol') or None

        try:
            cur.execute("""
                INSERT INTO empleados (dni, nombres, apellidos, cargo, salario_base, sistema_pension, afp_nombre, id_rol, estado)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'activo');
            """, (dni, nombres, apellidos, cargo, salario_base, sistema_pension, afp_nombre, id_rol))
            conn.commit()
            flash('Empleado registrado correctamente.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar empleado: {str(e)}', 'danger')

        return redirect(url_for('modulo_empleados'))

    cur.execute("""
        SELECT e.id_empleado, e.dni, e.nombres, e.apellidos, e.cargo, e.salario_base,
               e.sistema_pension, e.afp_nombre, e.estado, e.id_rol, r.nombre_rol
        FROM empleados e
        LEFT JOIN roles r ON r.id_rol = e.id_rol
        ORDER BY e.apellidos, e.nombres;
    """)
    empleados = cur.fetchall()

    cur.execute("SELECT id_rol, nombre_rol FROM roles ORDER BY nombre_rol;")
    roles = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('empleados.html', empleados=empleados, roles=roles)


@app.route('/empleados/editar', methods=['POST'])
@login_required
@requerir_permiso('empleados', 'puede_editar')
def editar_empleado():
    id_empleado = request.form.get('id_empleado')
    dni = request.form.get('dni')
    nombres = request.form.get('nombres')
    apellidos = request.form.get('apellidos')
    cargo = request.form.get('cargo')
    salario_base = request.form.get('salario_base')
    sistema_pension = request.form.get('sistema_pension')
    afp_nombre = request.form.get('afp_nombre') if sistema_pension == 'afp' else None
    estado = request.form.get('estado')
    id_rol = request.form.get('id_rol') or None

    conn = get_db_connection()
    cur = conn.cursor()

    try:
        cur.execute("""
            UPDATE empleados
            SET dni = %s, nombres = %s, apellidos = %s, cargo = %s, salario_base = %s,
                sistema_pension = %s, afp_nombre = %s, estado = %s, id_rol = %s
            WHERE id_empleado = %s;
        """, (dni, nombres, apellidos, cargo, salario_base, sistema_pension, afp_nombre, estado, id_rol, id_empleado))
        conn.commit()
        flash('Datos del empleado actualizados con éxito.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'Error al actualizar empleado: {str(e)}', 'danger')

    cur.close()
    conn.close()

    return redirect(url_for('modulo_empleados'))



# ---------------------------------------------------------------------
# MÓDULO DE COMPRAS LOGÍSTICA
# ---------------------------------------------------------------------
@app.route('/compras', methods=['GET', 'POST'])
@login_required
@requerir_permiso('compras', 'puede_ver')
def modulo_compras():
    """
    Registro y control de compras de insumos, herramientas, combustible y explosivos.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        fecha = request.form.get('fecha')
        proveedor = request.form.get('proveedor')
        ruc = request.form.get('ruc')
        categoria = request.form.get('categoria')
        descripcion = request.form.get('descripcion')
        cantidad = float(request.form.get('cantidad') or 0)
        precio_unitario = float(request.form.get('precio_unitario') or 0)

        total = round(cantidad * precio_unitario, 2)

        try:
            cur.execute("""
                INSERT INTO compras (fecha, proveedor, ruc, categoria, descripcion, cantidad, precio_unitario, total, id_usuario)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
            """, (fecha, proveedor, ruc, categoria, descripcion, cantidad, precio_unitario, total, session.get('user_id')))
            conn.commit()
            flash('Compra de insumo registrada correctamente.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar la compra: {str(e)}', 'danger')

        return redirect(url_for('modulo_compras'))

    cur.execute("""
        SELECT id_compra, fecha, proveedor, ruc, categoria, descripcion, cantidad, precio_unitario, total
        FROM compras
        ORDER BY fecha DESC, id_compra DESC;
    """)
    compras = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('compras.html', compras=compras)


# ---------------------------------------------------------------------
# MÓDULO DE MAQUINARIA Y MANTENIMIENTO
# ---------------------------------------------------------------------
@app.route('/maquinaria', methods=['GET', 'POST'])
@login_required
@requerir_permiso('maquinaria', 'puede_ver')
def modulo_maquinaria():
    """
    Control de flota de maquinaria, horómetros y estado operativo.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        codigo = request.form.get('codigo')
        nombre = request.form.get('nombre')
        tipo = request.form.get('tipo')
        horometro_actual = float(request.form.get('horometro_actual') or 0)
        estado = request.form.get('estado')

        try:
            cur.execute("""
                INSERT INTO maquinaria (codigo, nombre, tipo, horometro_actual, estado, fecha_ultimo_mantenimiento)
                VALUES (%s, %s, %s, %s, %s, CURRENT_DATE);
            """, (codigo, nombre, tipo, horometro_actual, estado))
            conn.commit()
            flash('Equipo/Maquinaria registrado correctamente.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar equipo: {str(e)}', 'danger')

        return redirect(url_for('modulo_maquinaria'))

    cur.execute("""
        SELECT id_maquinaria, codigo, nombre, tipo, horometro_actual, estado, fecha_ultimo_mantenimiento
        FROM maquinaria
        ORDER BY codigo ASC;
    """)
    equipos = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('maquinaria.html', equipos=equipos)


# ---------------------------------------------------------------------
# MÓDULO DE VOLADURAS Y PERFORACIÓN
# ---------------------------------------------------------------------
@app.route('/voladuras', methods=['GET', 'POST'])
@login_required
@requerir_permiso('voladuras', 'puede_ver')
def modulo_voladuras():
    """
    Registro de disparos, voladuras, perforaciones y estimación de toneladas.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        fecha = request.form.get('fecha')
        labor_zona = request.form.get('labor_zona')
        taladros_perforados = int(request.form.get('taladros_perforados') or 0)
        taladros_disparados = int(request.form.get('taladros_disparados') or 0)
        tonelaje_estimado = float(request.form.get('tonelaje_estimado') or 0)

        try:
            cur.execute("""
                INSERT INTO voladuras (fecha, labor_zona, taladros_perforados, taladros_disparados, tonelaje_estimado, id_usuario)
                VALUES (%s, %s, %s, %s, %s, %s);
            """, (fecha, labor_zona, taladros_perforados, taladros_disparados, tonelaje_estimado, session.get('user_id')))
            conn.commit()
            flash('Reporte de voladura registrado correctamente.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar voladura: {str(e)}', 'danger')

        return redirect(url_for('modulo_voladuras'))

    cur.execute("""
        SELECT id_voladura, fecha, labor_zona, taladros_perforados, taladros_disparados, tonelaje_estimado
        FROM voladuras
        ORDER BY fecha DESC, id_voladura DESC;
    """)
    voladuras = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('voladuras.html', voladuras=voladuras)

# ---------------------------------------------------------------------
# 1. MÓDULO DE COSTOS (CORREGIDO)
# ---------------------------------------------------------------------
@app.route('/costos')
@login_required
@requerir_permiso('costos', 'puede_ver')
def modulo_costos():
    conn = get_db_connection()
    cur = conn.cursor()

    # Total gastado en Compras
    cur.execute("SELECT COALESCE(SUM(total), 0) AS total_compras FROM compras;")
    total_compras = cur.fetchone()['total_compras']

    # Total gastado en Planilla (suma de sueldos netos pagados)
    cur.execute("SELECT COALESCE(SUM(sueldo_neto), 0) AS total_planilla FROM detalle_planilla;")
    total_planilla = cur.fetchone()['total_planilla']

    # Total gastado en Mantenimiento
    cur.execute("SELECT COALESCE(SUM(costo), 0) AS total_mantenimiento FROM mantenimiento;")
    total_mantenimiento = cur.fetchone()['total_mantenimiento']

    cur.close()
    conn.close()

    total_general = float(total_compras) + float(total_planilla) + float(total_mantenimiento)

    return render_template('costos.html', 
                           compras=total_compras, 
                           planilla=total_planilla, 
                           mantenimiento=total_mantenimiento, 
                           total=total_general)
# ---------------------------------------------------------------------
# 2. MÓDULO DE FACTURACIÓN
# ---------------------------------------------------------------------
@app.route('/facturacion', methods=['GET', 'POST'])
@login_required
@requerir_permiso('facturacion', 'puede_ver')
def modulo_facturacion():
    conn = get_db_connection()
    cur = conn.cursor()
    if request.method == 'POST':
        numero_factura = request.form.get('numero_factura')
        cliente = request.form.get('cliente')
        ruc = request.form.get('ruc')
        fecha = request.form.get('fecha')
        monto_total = float(request.form.get('monto_total') or 0)
        cur.execute("INSERT INTO facturacion (numero_factura, cliente, ruc, fecha, monto_total) VALUES (%s, %s, %s, %s, %s);",
                    (numero_factura, cliente, ruc, fecha, monto_total))
        conn.commit()
        flash('Factura emitida correctamente.', 'success')
        return redirect(url_for('modulo_facturacion'))
    cur.execute("SELECT * FROM facturacion ORDER BY fecha DESC;")
    facturas = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('facturacion.html', facturas=facturas)

# ---------------------------------------------------------------------
# 3. MÓDULO DE MANTENIMIENTO
# ---------------------------------------------------------------------
@app.route('/mantenimiento', methods=['GET', 'POST'])
@login_required
@requerir_permiso('mantenimiento', 'puede_ver')
def modulo_mantenimiento():
    conn = get_db_connection()
    cur = conn.cursor()
    if request.method == 'POST':
        equipo = request.form.get('equipo')
        tipo = request.form.get('tipo_mantenimiento')
        descripcion = request.form.get('descripcion')
        costo = float(request.form.get('costo') or 0)
        fecha = request.form.get('fecha')
        cur.execute("INSERT INTO mantenimiento (equipo, tipo_mantenimiento, descripcion, costo, fecha) VALUES (%s, %s, %s, %s, %s);",
                    (equipo, tipo, descripcion, costo, fecha))
        conn.commit()
        flash('Mantenimiento registrado.', 'success')
        return redirect(url_for('modulo_mantenimiento'))
    cur.execute("SELECT * FROM mantenimiento ORDER BY fecha DESC;")
    mantenimientos = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('mantenimiento.html', mantenimientos=mantenimientos)

# ---------------------------------------------------------------------
# MÓDULO DE INVENTARIO
# ---------------------------------------------------------------------
@app.route('/inventario', methods=['GET', 'POST'])
@login_required
@requerir_permiso('inventario', 'puede_ver')
def modulo_inventario():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        cur.execute("SELECT COUNT(*) AS total FROM inventario;")
        total_items = cur.fetchone()['total'] or 0
        codigo = request.form.get('codigo_item') or f"INV-{(total_items + 1):04d}"

        nombre = request.form.get('nombre_item')
        categoria = request.form.get('categoria')
        stock = float(request.form.get('stock_actual') or 0)
        unidad = request.form.get('unidad_medida')

        try:
            cur.execute("""
                INSERT INTO inventario (codigo_item, nombre_item, categoria, stock_actual, unidad_medida)
                VALUES (%s, %s, %s, %s, %s);
            """, (codigo, nombre, categoria, stock, unidad))
            conn.commit()
            flash('Item agregado al inventario correctamente.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar item: {str(e)}', 'danger')

        return redirect(url_for('modulo_inventario'))

    cur.execute("SELECT * FROM inventario ORDER BY id_item DESC;")
    items = cur.fetchall()

    cur.execute("SELECT COUNT(*) AS total FROM inventario;")
    total_count = cur.fetchone()['total'] or 0
    proximo_codigo = f"INV-{(total_count + 1):04d}"

    cur.close()
    conn.close()

    return render_template('inventario.html', items=items, proximo_codigo=proximo_codigo)


# ---------------------------------------------------------------------
# MÓDULO DE PLANTA DE PROCESAMIENTO (MULTI-MINERAL: Cu, Au, Ag, Zn)
# ---------------------------------------------------------------------
@app.route('/planta_procesamiento', methods=['GET', 'POST'])
@login_required
@requerir_permiso('planta_procesamiento', 'puede_ver')
def modulo_planta_procesamiento():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        fecha = request.form.get('fecha')
        toneladas = float(request.form.get('toneladas_procesadas') or 0)
        
        ley_cu = float(request.form.get('ley_cobre') or 0)
        ley_au = float(request.form.get('ley_oro') or 0)
        ley_ag = float(request.form.get('ley_plata') or 0)
        ley_zn = float(request.form.get('ley_zinc') or 0)
        
        concentrado = float(request.form.get('concentrado_producido') or 0)

        try:
            cur.execute("""
                INSERT INTO planta_procesamiento 
                (fecha, toneladas_procesadas, ley_cobre, ley_oro, ley_plata, ley_zinc, concentrado_producido)
                VALUES (%s, %s, %s, %s, %s, %s, %s);
            """, (fecha, toneladas, ley_cu, ley_au, ley_ag, ley_zn, concentrado))
            conn.commit()
            flash('Reporte diario de planta registrado.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al guardar reporte de planta: {str(e)}', 'danger')

        return redirect(url_for('modulo_planta_procesamiento'))

    cur.execute("SELECT * FROM planta_procesamiento ORDER BY fecha DESC;")
    plantas = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('planta_procesamiento.html', plantas=plantas)


# ---------------------------------------------------------------------
# MÓDULO DE AUDITORÍA
# ---------------------------------------------------------------------
@app.route('/auditoria')
@login_required
@requerir_permiso('auditoria', 'puede_ver')
def modulo_auditoria():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT a.id_log, u.username, a.accion, a.fecha_hora FROM auditoria_logs a LEFT JOIN usuarios u ON a.id_usuario = u.id_usuario ORDER BY a.fecha_hora DESC LIMIT 50;")
    logs = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('auditoria.html', logs=logs)

# ---------------------------------------------------------------------
# 7. MÓDULO DE SEGURIDAD
# ---------------------------------------------------------------------
@app.route('/seguridad', methods=['GET', 'POST'])
@login_required
@requerir_permiso('seguridad', 'puede_ver')
def modulo_seguridad():
    conn = get_db_connection()
    cur = conn.cursor()
    if request.method == 'POST':
        fecha = request.form.get('fecha')
        tipo = request.form.get('tipo')
        descripcion = request.form.get('descripcion')
        nivel = request.form.get('nivel_riesgo')
        cur.execute("INSERT INTO seguridad_incidentes (fecha, tipo, descripcion, nivel_riesgo) VALUES (%s, %s, %s, %s);",
                    (fecha, tipo, descripcion, nivel))
        conn.commit()
        flash('Reporte de seguridad guardado.', 'success')
        return redirect(url_for('modulo_seguridad'))
    cur.execute("SELECT * FROM seguridad_incidentes ORDER BY fecha DESC;")
    incidentes = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('seguridad.html', incidentes=incidentes)

# ---------------------------------------------------------------------
# 8. MÓDULO DE GUÍAS DE REMISIÓN
# ---------------------------------------------------------------------
@app.route('/guias_remision', methods=['GET', 'POST'])
@login_required
@requerir_permiso('guias_remision', 'puede_ver')
def modulo_guias_remision():
    conn = get_db_connection()
    cur = conn.cursor()
    if request.method == 'POST':
        numero_guia = request.form.get('numero_guia')
        fecha_traslado = request.form.get('fecha_traslado')
        destinatario = request.form.get('destinatario')
        ruc = request.form.get('ruc_destinatario')
        partida = request.form.get('punto_partida')
        llegada = request.form.get('punto_llegada')
        peso = float(request.form.get('peso_total_kg') or 0)
        cur.execute("INSERT INTO guias_remision (numero_guia, fecha_traslado, destinatario, ruc_destinatario, punto_partida, punto_llegada, peso_total_kg) VALUES (%s, %s, %s, %s, %s, %s, %s);",
                    (numero_guia, fecha_traslado, destinatario, ruc, partida, llegada, peso))
        conn.commit()
        flash('Guía de remisión emitida.', 'success')
        return redirect(url_for('modulo_guias_remision'))
    cur.execute("SELECT * FROM guias_remision ORDER BY fecha_traslado DESC;")
    guias = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('guias_remision.html', guias=guias)


# ---------------------------------------------------------------------
# ARRANQUE DE LA APLICACIÓN
# ---------------------------------------------------------------------
if __name__ == '__main__':
    # Este bloque solo corre cuando pruebas localmente con "python app.py".
    # En el servidor (AWS) la app se sirve con Gunicorn, que importa "app"
    # directamente y nunca ejecuta esta línea.
    app.run(debug=True, port=5000)