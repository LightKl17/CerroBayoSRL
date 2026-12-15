import os
import secrets
from datetime import date, timedelta
from flask import Flask, render_template, session, redirect, url_for, flash, request
from config import get_db_connection
from auth import auth_bp
from control_gastos import control_bp
from edicion import edicion_bp
from sugerencias import sugerencias_bp
from limpieza import limpieza_bp
from tablero import tablero_bp
from lectura_ia import lectura_bp
from offline import offline_bp
from combustibles import combustibles_bp
from decoradores import login_required, requerir_permiso, tiene_permiso, registrar_auditoria
from verificaciones import ejecutar_verificaciones
from helpers import (obtener_menu_agrupado, a_numero, periodo_actual, periodo_con_datos, periodo_valido, ruc_valido,
                     ingresar_a_inventario, registrar_consumo, crear_gasto, obtener_cliente, obtener_proveedor,
                     TIPOS_COMPROBANTE, limpiar_texto, oracion, mayusculas, placa_estandar, clave_texto,
                     sugerir_categoria, obtener_subcategoria, catalogo_categorias, nombre_persona, solo_dni,
                     nombre_proveedor, solo_digitos)

app = Flask(__name__)
# Clave secreta para firmar las cookies de sesión: se lee del archivo .env o del servicio.
app.secret_key = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
if not os.environ.get('SECRET_KEY'):
    print('AVISO: falta SECRET_KEY en .env; se usa una clave temporal (las sesiones se cierran al reiniciar).')
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024   # fotos de hasta 10 MB
# La sesión dura 30 días: así se puede seguir registrando en la mina aunque no haya señal.
app.permanent_session_lifetime = timedelta(days=30)

app.register_blueprint(auth_bp)
app.register_blueprint(control_bp)
app.register_blueprint(edicion_bp)
app.register_blueprint(sugerencias_bp)
app.register_blueprint(limpieza_bp)
app.register_blueprint(tablero_bp)
app.register_blueprint(lectura_bp)
app.register_blueprint(combustibles_bp)
app.register_blueprint(offline_bp)   # debe ir antes del registro de auditoría

DIAS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']
MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
         'septiembre', 'octubre', 'noviembre', 'diciembre']


# ---------------------------------------------------------------------
# INYECTORES PARA TODAS LAS PLANTILLAS
# ---------------------------------------------------------------------
@app.context_processor
def inject_sidebar():
    """Inyecta el menú del rol y la función puede(modulo, accion) en todas las plantillas."""
    menu = []
    if 'id_rol' in session and 'nombre_rol' in session:
        menu = obtener_menu_agrupado(session['id_rol'], session['nombre_rol'])
    return dict(menu_agrupado=menu, puede=tiene_permiso)


@app.template_filter('fecha_larga')
def fecha_larga(d):
    return f"{DIAS[d.weekday()].capitalize()} {d.day} de {MESES[d.month - 1]} de {d.year}"


@app.template_filter('soles')
def soles(v):
    return f"S/ {float(v or 0):,.2f}"


# ---------------------------------------------------------------------
# AUDITORÍA AUTOMÁTICA: toda acción POST queda en la bitácora con su resultado
# ---------------------------------------------------------------------
@app.after_request
def auditar_peticion(response):
    if (request.method == 'POST' and session.get('user_id') and request.endpoint
            and not request.endpoint.startswith('auth.')):
        mensajes = session.get('_flashes') or []
        if mensajes:
            categoria, texto = mensajes[-1]
            resultado = {'success': 'ok', 'danger': 'error'}.get(categoria, 'info')
        else:
            texto, resultado = f'Acción en {request.path}', 'info'
        modulo = request.path.strip('/').split('/')[0] or 'dashboard'
        registrar_auditoria(texto, modulo, resultado)
    return response


@app.errorhandler(413)
def archivo_muy_grande(_e):
    flash('El archivo es muy grande (máximo 10 MB).', 'danger')
    return redirect(request.referrer or url_for('dashboard'))


# ---------------------------------------------------------------------
# PANEL PRINCIPAL
# ---------------------------------------------------------------------
@app.route('/')
@app.route('/dashboard')
@login_required
def dashboard():
    """Pantalla principal con métricas y alertas en tiempo real."""
    conn = get_db_connection()
    cur = conn.cursor()
    periodo = periodo_con_datos(cur)

    def valor(sql, params=None):
        cur.execute(sql, params)
        return list(cur.fetchone().values())[0] or 0

    datos = {
        'total_prod': valor("SELECT COALESCE(SUM(toneladas_extraidas), 0) FROM produccion;"),
        'total_ventas': valor("SELECT COALESCE(SUM(total), 0) FROM ventas;"),
        'total_emp': valor("SELECT COUNT(*) FROM empleados WHERE estado = 'activo';"),
        'gastos_mes': valor("SELECT COALESCE(SUM(monto), 0) FROM gastos WHERE TO_CHAR(fecha, 'YYYY-MM') = %s;", (periodo,)),
        'presupuesto_mes': valor("SELECT COALESCE(SUM(monto), 0) FROM presupuestos WHERE periodo = %s;", (periodo,)),
        'gastos_total': valor("SELECT COALESCE(SUM(monto), 0) FROM gastos;"),
        'planilla_total': valor("""SELECT COALESCE(SUM(d.sueldo_base + d.essalud_empleador), 0)
                                   FROM detalle_planilla d JOIN empleados e ON e.id_empleado = d.id_empleado
                                   WHERE e.con_seguro;"""),
        'valor_inventario': valor("SELECT COALESCE(SUM(stock_actual * costo_unitario), 0) FROM inventario;"),
        'stock_bajo': valor("SELECT COUNT(*) FROM inventario WHERE stock_minimo > 0 AND stock_actual <= stock_minimo;"),
        'por_verificar': valor("SELECT COUNT(*) FROM gastos WHERE por_verificar;"),
        'ventas_sin_guia': valor("SELECT COUNT(*) FROM ventas v WHERE NOT EXISTS (SELECT 1 FROM guias_remision g WHERE g.id_venta = v.id_venta);"),
        'ventas_sin_factura': valor("SELECT COUNT(*) FROM ventas v WHERE NOT EXISTS (SELECT 1 FROM facturacion f WHERE f.id_venta = v.id_venta);"),
    }
    datos['costo_total'] = float(datos['gastos_total']) + float(datos['planilla_total'])

    cur.execute("""
        SELECT c.nombre, COALESCE(SUM(g.monto), 0) AS total
        FROM categorias_gasto c
        LEFT JOIN gastos g ON g.id_categoria = c.id_categoria AND TO_CHAR(g.fecha, 'YYYY-MM') = %s
        GROUP BY c.id_categoria ORDER BY total DESC;
    """, (periodo,))
    gastos_categoria = cur.fetchall()

    cur.execute("SELECT codigo, nombre, fecha_ultimo_mantenimiento FROM maquinaria WHERE estado = 'mantenimiento' ORDER BY codigo;")
    en_mantenimiento = cur.fetchall()

    cur.execute("SELECT moneda, SUM(monto) AS total FROM adelantos GROUP BY moneda ORDER BY moneda;")
    adelantos = cur.fetchall()

    cur.close()
    conn.close()

    return render_template('dashboard.html', rol=session.get('nombre_rol'), usuario=session.get('username'),
                           periodo=periodo, gastos_categoria=gastos_categoria, en_mantenimiento=en_mantenimiento,
                           adelantos=adelantos, **datos)


@app.route('/mi-asistencia')
@login_required
@requerir_permiso('asistencia', 'puede_ver')
def mi_asistencia():
    """Vista personalizada de asistencia para el usuario en sesión."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT fecha, hora_entrada, hora_salida, horas_trabajadas, turno
        FROM asistencia WHERE id_empleado = %s ORDER BY fecha DESC
    """, (session.get('id_empleado'),))
    mis_registros = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('mi_asistencia.html', asistencia=mis_registros)


# ---------------------------------------------------------------------
# PRODUCCIÓN Y CONTROL OPERATIVO
# ---------------------------------------------------------------------
@app.route('/produccion', methods=['GET', 'POST'])
@app.route('/operaciones', methods=['GET', 'POST'])
@login_required
@requerir_permiso('produccion', 'puede_ver')
def modulo_produccion():
    """Producción diaria cruzada con asistencia y comedor (TM/hora y costos)."""
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            toneladas = a_numero(request.form.get('toneladas'))
            if toneladas <= 0:
                raise ValueError('Las toneladas extraídas deben ser mayores que cero.')
            cur.execute("""
                INSERT INTO produccion (fecha, id_zona, turno, toneladas_extraidas, id_registrado_por)
                VALUES (%s, %s, %s, %s, %s)
            """, (request.form.get('fecha'), request.form.get('id_zona'), request.form.get('turno'),
                  toneladas, session.get('user_id')))
            conn.commit()
            flash('Reporte diario de producción guardado con éxito.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar producción: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_produccion'))

    cur.execute("""
        SELECT
            p.id_produccion, p.fecha, p.turno, z.nombre AS zona, p.toneladas_extraidas,
            COUNT(DISTINCT a.id_empleado) AS obreros_presentes,
            COALESCE(SUM(a.horas_trabajadas), 0) AS total_horas_persona,
            COALESCE((SELECT SUM(al.costo) FROM alimentacion al WHERE al.fecha = p.fecha), 0) AS costo_alimentacion,
            ROUND(CASE WHEN SUM(a.horas_trabajadas) > 0
                       THEN p.toneladas_extraidas / SUM(a.horas_trabajadas) ELSE 0 END, 2) AS tm_por_hora,
            p.toneladas_extraidas - COALESCE((SELECT SUM(pr.tm_procesadas) FROM procesamiento pr
                                              WHERE pr.id_produccion = p.id_produccion), 0) AS por_procesar
        FROM produccion p
        JOIN zonas z ON z.id_zona = p.id_zona
        LEFT JOIN asistencia a ON a.fecha = p.fecha AND a.turno = p.turno
        GROUP BY p.id_produccion, p.fecha, p.turno, z.nombre, p.toneladas_extraidas
        ORDER BY p.fecha DESC;
    """)
    reporte = cur.fetchall()
    cur.execute("SELECT id_zona, nombre FROM zonas ORDER BY nombre;")
    zonas = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('control_operaciones.html', reporte=reporte, zonas=zonas)


# ---------------------------------------------------------------------
# PLANILLA (procedimiento almacenado) CON VALIDACIÓN EMPLEADOS ↔ ASISTENCIA
# ---------------------------------------------------------------------
@app.route('/planilla', methods=['GET', 'POST'])
@login_required
@requerir_permiso('planilla', 'puede_ver')
def modulo_planilla():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        periodo = request.form.get('periodo')
        id_planilla = None
        try:
            if not periodo_valido(periodo):
                raise ValueError('Periodo no válido.')
            cur.execute("""
                INSERT INTO planillas (periodo, id_generado_por) VALUES (%s, %s)
                ON CONFLICT (periodo) DO NOTHING RETURNING id_planilla;
            """, (periodo, session.get('user_id')))
            res = cur.fetchone()
            if res:
                id_planilla = res['id_planilla']
            else:
                cur.execute("SELECT id_planilla FROM planillas WHERE periodo = %s;", (periodo,))
                id_planilla = cur.fetchone()['id_planilla']

            # Quita de la planilla a quien ya no existe como empleado activo
            cur.execute("""
                DELETE FROM detalle_planilla d USING empleados e
                WHERE d.id_planilla = %s AND e.id_empleado = d.id_empleado AND e.estado <> 'activo'
                RETURNING e.nombres || ' ' || e.apellidos AS empleado;
            """, (id_planilla,))
            retirados = [r['empleado'] for r in cur.fetchall()]

            cur.execute("SELECT id_empleado FROM empleados WHERE estado = 'activo';")
            empleados = cur.fetchall()
            if not empleados:
                raise ValueError('No hay empleados activos registrados.')
            for emp in empleados:
                cur.execute("SELECT sp_generar_detalle_planilla(%s, %s);", (id_planilla, emp['id_empleado']))
            conn.commit()
            msg = f'Planilla del período {periodo} procesada: {len(empleados)} empleados.'
            if retirados:
                msg += f' Se quitaron por no estar activos: {", ".join(retirados)}.'
            flash(msg, 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al generar la planilla: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_planilla', id_planilla=id_planilla))

    cur.execute("""
        SELECT p.id_planilla, p.periodo, p.estado, p.fecha_generacion,
               COUNT(d.id_detalle) AS total_empleados, COALESCE(SUM(d.sueldo_neto), 0) AS total_pagar
        FROM planillas p LEFT JOIN detalle_planilla d ON d.id_planilla = p.id_planilla
        GROUP BY p.id_planilla ORDER BY p.periodo DESC;
    """)
    planillas = cur.fetchall()

    id_planilla_sel = request.args.get('id_planilla', type=int)
    if not id_planilla_sel and planillas:
        id_planilla_sel = planillas[0]['id_planilla']

    detalles, validacion = [], None
    if id_planilla_sel:
        cur.execute("""
            SELECT e.dni, (e.nombres || ' ' || e.apellidos) AS empleado, e.sistema_pension, e.afp_nombre,
                   e.con_seguro, e.estado, d.sueldo_base, d.horas_trabajadas_periodo, d.bono_produccion,
                   d.aporte_pensionario, d.essalud_empleador, d.sueldo_neto
            FROM detalle_planilla d JOIN empleados e ON e.id_empleado = d.id_empleado
            WHERE d.id_planilla = %s ORDER BY e.apellidos;
        """, (id_planilla_sel,))
        detalles = cur.fetchall()

        cur.execute("SELECT periodo FROM planillas WHERE id_planilla = %s;", (id_planilla_sel,))
        fila = cur.fetchone()
        if fila:
            cur.execute("""
                SELECT e.nombres || ' ' || e.apellidos AS empleado FROM empleados e
                WHERE e.estado = 'activo'
                  AND NOT EXISTS (SELECT 1 FROM detalle_planilla d WHERE d.id_planilla = %s AND d.id_empleado = e.id_empleado);
            """, (id_planilla_sel,))
            faltan = cur.fetchall()
            validacion = {
                'periodo': fila['periodo'],
                'faltan': faltan,
                'inactivos': [d for d in detalles if d['estado'] != 'activo'],
                'sin_asistencia': [d for d in detalles if float(d['horas_trabajadas_periodo'] or 0) == 0],
            }

    cur.close()
    conn.close()
    return render_template('planilla.html', planillas=planillas, detalles=detalles, id_sel=id_planilla_sel,
                           validacion=validacion, periodo_sugerido=periodo_actual())


# ---------------------------------------------------------------------
# PROCESAMIENTO (LOTES EN PLANTA / MAQUILA) — debe salir de una producción
# ---------------------------------------------------------------------
SQL_PRODUCCION_DISPONIBLE = """
    SELECT pr.id_produccion, pr.fecha, pr.turno, z.nombre AS zona, pr.toneladas_extraidas,
           pr.toneladas_extraidas - COALESCE((SELECT SUM(p.tm_procesadas) FROM procesamiento p
                                              WHERE p.id_produccion = pr.id_produccion), 0) AS disponible
    FROM produccion pr JOIN zonas z ON z.id_zona = pr.id_zona
"""


@app.route('/procesamiento', methods=['GET', 'POST'])
@login_required
@requerir_permiso('procesamiento', 'puede_ver')
def modulo_procesamiento():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            id_produccion = request.form.get('id_produccion', type=int)
            tm_procesadas = a_numero(request.form.get('tm_procesadas'))
            concentrado_kg = a_numero(request.form.get('concentrado_kg'))
            costo_maquila = a_numero(request.form.get('costo_maquila'))
            if not id_produccion:
                raise ValueError('Primero registra la producción y elígela aquí: sin producción no hay procesamiento.')
            cur.execute(SQL_PRODUCCION_DISPONIBLE + " WHERE pr.id_produccion = %s;", (id_produccion,))
            prod = cur.fetchone()
            if not prod:
                raise ValueError('La producción elegida no existe.')
            if tm_procesadas <= 0 or tm_procesadas > float(prod['disponible']):
                raise ValueError(f"Solo quedan {prod['disponible']} TM por procesar de esa producción.")
            lote = oracion(request.form.get('lote_origen')) or f"{prod['zona']} {prod['fecha'].strftime('%d/%m/%Y')} ({prod['turno']})"
            cur.execute("""
                INSERT INTO procesamiento (planta_concentradora, lote_origen, fecha, tm_procesadas,
                                           concentrado_kg, costo_maquila, id_produccion)
                VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id_procesamiento;
            """, (oracion(request.form.get('planta_concentradora')), lote, request.form.get('fecha'), tm_procesadas,
                  concentrado_kg, costo_maquila, id_produccion))
            id_proc = cur.fetchone()['id_procesamiento']
            if costo_maquila > 0:
                crear_gasto(cur, request.form.get('fecha'), 'PLANTA', f'Maquila lote {lote}', costo_maquila,
                            session.get('user_id'), subcategoria='Maquila',
                            proveedor=request.form.get('planta_concentradora'), origen='maquila',
                            id_procesamiento=id_proc)
            conn.commit()
            flash(f'Lote "{lote}" guardado ({tm_procesadas} TM).', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al guardar procesamiento: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_procesamiento'))

    cur.execute("""
        SELECT p.*, pr.fecha AS fecha_produccion, z.nombre AS zona,
               ROUND(p.concentrado_kg / 1000.0 - COALESCE((SELECT SUM(v.toneladas) FROM ventas v
                     WHERE v.id_procesamiento = p.id_procesamiento), 0), 2) AS disponible_venta
        FROM procesamiento p
        LEFT JOIN produccion pr ON pr.id_produccion = p.id_produccion
        LEFT JOIN zonas z ON z.id_zona = pr.id_zona
        ORDER BY p.fecha DESC, p.id_procesamiento DESC;
    """)
    procesamientos = cur.fetchall()
    cur.execute("SELECT * FROM (" + SQL_PRODUCCION_DISPONIBLE + ") t WHERE disponible > 0 ORDER BY fecha DESC;")
    producciones = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('procesamiento.html', procesamientos=procesamientos, producciones=producciones)


# ---------------------------------------------------------------------
# ASISTENCIA (solo empleados registrados y activos)
# ---------------------------------------------------------------------
@app.route('/asistencia', methods=['GET', 'POST'])
@login_required
@requerir_permiso('asistencia', 'puede_ver')
def modulo_asistencia():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        accion = request.form.get('accion')
        id_empleado = request.form.get('id_empleado', type=int)
        fecha = request.form.get('fecha')
        turno = request.form.get('turno')
        hora = request.form.get('hora')
        try:
            cur.execute("SELECT estado FROM empleados WHERE id_empleado = %s;", (id_empleado,))
            emp = cur.fetchone()
            if not emp:
                raise ValueError('Ese empleado no existe. Regístralo primero en Empleados.')
            if emp['estado'] != 'activo':
                raise ValueError('El empleado está inactivo; no puede marcar asistencia.')
            if accion == 'entrada':
                cur.execute("""
                    INSERT INTO asistencia (id_empleado, fecha, hora_entrada, turno) VALUES (%s, %s, %s, %s)
                    ON CONFLICT (id_empleado, fecha, turno) DO UPDATE SET hora_entrada = EXCLUDED.hora_entrada;
                """, (id_empleado, fecha, hora, turno))
                mensaje = 'Entrada registrada correctamente.'
            elif accion == 'salida':
                cur.execute("""
                    UPDATE asistencia SET hora_salida = %s
                    WHERE id_empleado = %s AND fecha = %s AND turno = %s;
                """, (hora, id_empleado, fecha, turno))
                if cur.rowcount == 0:
                    raise ValueError('No hay una entrada registrada para ese día y turno.')
                mensaje = 'Salida registrada correctamente.'
            else:
                raise ValueError('Acción no válida.')
            conn.commit()
            flash(mensaje, 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error en la marcación: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_asistencia'))

    cur.execute("SELECT id_empleado, dni, nombres, apellidos FROM empleados WHERE estado = 'activo' ORDER BY apellidos;")
    empleados = cur.fetchall()
    cur.execute("""
        SELECT a.id_asistencia, a.fecha, a.turno, a.hora_entrada, a.hora_salida, a.horas_trabajadas,
               e.dni, (e.nombres || ' ' || e.apellidos) AS empleado
        FROM asistencia a JOIN empleados e ON e.id_empleado = a.id_empleado
        ORDER BY a.fecha DESC, a.hora_entrada DESC;
    """)
    registros = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('asistencia.html', empleados=empleados, registros=registros)


# ---------------------------------------------------------------------
# COMEDOR: raciones, menú del día e insumos usados
# ---------------------------------------------------------------------
@app.route('/comedor', methods=['GET', 'POST'])
@app.route('/alimentacion', methods=['GET', 'POST'])
@login_required
@requerir_permiso('alimentacion', 'puede_ver')
def modulo_alimentacion():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        fecha = request.form.get('fecha')
        try:
            cur.execute("""
                INSERT INTO alimentacion (fecha, tipo_comida, cantidad_personas, costo, id_responsable, menu)
                VALUES (%s, %s, %s, 0, %s, %s) RETURNING id_alimentacion;
            """, (fecha, request.form.get('tipo_comida'), request.form.get('cantidad_personas') or 0,
                  request.form.get('id_responsable') or None, oracion(request.form.get('menu'))))
            id_alim = cur.fetchone()['id_alimentacion']

            for n in range(1, 5):
                id_item = request.form.get(f'item_{n}', type=int)
                cantidad = a_numero(request.form.get(f'cant_{n}'))
                if id_item and cantidad > 0:
                    registrar_consumo(cur, fecha, 'comedor', id_item, cantidad, session.get('user_id'),
                                      id_responsable=request.form.get('id_responsable') or None,
                                      id_alimentacion=id_alim)

            costo = request.form.get('costo')
            if costo in (None, ''):
                cur.execute("""SELECT COALESCE(SUM(cantidad * costo_unitario), 0) AS c
                               FROM consumo_diario WHERE id_alimentacion = %s;""", (id_alim,))
                costo = cur.fetchone()['c']
            cur.execute("UPDATE alimentacion SET costo = %s WHERE id_alimentacion = %s;", (a_numero(costo), id_alim))
            conn.commit()
            flash('Registro de comedor guardado con éxito.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar comedor: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_alimentacion'))

    cur.execute("SELECT id_empleado, (nombres || ' ' || apellidos) AS nombre FROM empleados WHERE estado = 'activo';")
    personal = cur.fetchall()
    cur.execute("""
        SELECT al.id_alimentacion, al.fecha, al.tipo_comida, al.cantidad_personas, al.costo, al.menu,
               e.nombres || ' ' || e.apellidos AS responsable,
               (SELECT STRING_AGG(i.nombre_item || ' ' || cd.cantidad || ' ' || COALESCE(i.unidad_medida, ''), ', ')
                FROM consumo_diario cd JOIN inventario i ON i.id_item = cd.id_item
                WHERE cd.id_alimentacion = al.id_alimentacion) AS insumos
        FROM alimentacion al LEFT JOIN empleados e ON e.id_empleado = al.id_responsable
        ORDER BY al.fecha DESC, al.id_alimentacion DESC;
    """)
    registros = cur.fetchall()
    cur.execute("""SELECT id_item, nombre_item, stock_actual, unidad_medida FROM inventario
                   WHERE stock_actual > 0 ORDER BY (LOWER(categoria) LIKE 'alim%%') DESC, nombre_item;""")
    items = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('alimentacion.html', personal=personal, registros=registros, items=items)


# ---------------------------------------------------------------------
# VENTAS Y DESPACHO — solo de lotes procesados con concentrado disponible
# ---------------------------------------------------------------------
SQL_LOTES_DISPONIBLES = """
    SELECT p.id_procesamiento, p.lote_origen, p.planta_concentradora, p.fecha,
           ROUND(p.concentrado_kg / 1000.0 - COALESCE((SELECT SUM(v.toneladas) FROM ventas v
                 WHERE v.id_procesamiento = p.id_procesamiento), 0), 2) AS disponible_tm,
           (SELECT 'Cu ' || pl.ley_cobre || CHR(37) || ' · Au ' || pl.ley_oro || ' g/t · Ag ' || pl.ley_plata || ' oz/t'
            FROM planta_procesamiento pl WHERE pl.id_procesamiento = p.id_procesamiento
            ORDER BY pl.fecha DESC LIMIT 1) AS leyes
    FROM procesamiento p
"""


@app.route('/ventas', methods=['GET', 'POST'])
@login_required
@requerir_permiso('ventas', 'puede_ver')
def modulo_ventas():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            id_proc = request.form.get('id_procesamiento', type=int)
            toneladas = a_numero(request.form.get('toneladas'))
            precio_tm = a_numero(request.form.get('precio_tm'))
            ruc = (request.form.get('ruc_cliente') or '').strip()
            if not id_proc:
                raise ValueError('Elige el lote procesado: sin producción y procesamiento no se puede vender.')
            cur.execute(SQL_LOTES_DISPONIBLES + " WHERE p.id_procesamiento = %s;", (id_proc,))
            lote = cur.fetchone()
            if not lote:
                raise ValueError('El lote no existe.')
            if toneladas <= 0 or toneladas > float(lote['disponible_tm']):
                raise ValueError(f"Del lote {lote['lote_origen']} solo hay {lote['disponible_tm']} TM de concentrado disponibles.")
            if precio_tm <= 0:
                raise ValueError('El precio por TM debe ser mayor que cero.')
            if not ruc_valido(ruc):
                raise ValueError('El RUC del cliente debe tener 11 dígitos (empieza en 10 o 20).')
            cliente = mayusculas(request.form.get('cliente'))
            if not cliente:
                raise ValueError('Escribe el nombre o razón social del cliente.')
            id_cliente = obtener_cliente(cur, cliente, ruc)
            cur.execute("""
                INSERT INTO ventas (fecha, cliente, ruc_cliente, mineral, toneladas, precio_tm, total, id_procesamiento,
                                    fecha_transporte, punto_partida, punto_llegada, placa, chofer, id_usuario, id_cliente)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
            """, (request.form.get('fecha'), cliente, ruc, request.form.get('mineral'),
                  toneladas, precio_tm, round(toneladas * precio_tm, 2), id_proc,
                  request.form.get('fecha_transporte') or request.form.get('fecha'),
                  oracion(request.form.get('punto_partida')), oracion(request.form.get('punto_llegada')),
                  placa_estandar(request.form.get('placa')), nombre_persona(request.form.get('chofer')),
                  session.get('user_id'), id_cliente))
            conn.commit()
            flash('Venta registrada. Ahora emite su guía de remisión y su factura.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar la venta: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_ventas'))

    cur.execute("""
        SELECT v.*, p.lote_origen, g.numero_guia, f.numero_factura
        FROM ventas v
        LEFT JOIN procesamiento p ON p.id_procesamiento = v.id_procesamiento
        LEFT JOIN guias_remision g ON g.id_venta = v.id_venta
        LEFT JOIN facturacion f ON f.id_venta = v.id_venta
        ORDER BY v.fecha DESC, v.id_venta DESC;
    """)
    ventas = cur.fetchall()
    cur.execute("SELECT * FROM (" + SQL_LOTES_DISPONIBLES + ") t WHERE disponible_tm > 0 ORDER BY fecha DESC;")
    lotes = cur.fetchall()
    cur.execute("SELECT razon_social, ruc FROM catalogo_clientes ORDER BY razon_social;")
    clientes = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('ventas.html', ventas=ventas, lotes=lotes, clientes=clientes, hoy=date.today().isoformat())


# ---------------------------------------------------------------------
# EMPLEADOS (RRHH)
# ---------------------------------------------------------------------
@app.route('/empleados', methods=['GET', 'POST'])
@login_required
@requerir_permiso('empleados', 'puede_ver')
def modulo_empleados():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        sistema_pension = request.form.get('sistema_pension')
        try:
            cur.execute("""
                INSERT INTO empleados (dni, nombres, apellidos, cargo, salario_base, sistema_pension, afp_nombre,
                                       id_rol, estado, con_seguro)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'activo', %s);
            """, (solo_dni(request.form.get('dni')), nombre_persona(request.form.get('nombres')), nombre_persona(request.form.get('apellidos')),
                  oracion(request.form.get('cargo')), request.form.get('salario_base'), sistema_pension,
                  request.form.get('afp_nombre') if sistema_pension == 'afp' else None,
                  request.form.get('id_rol') or None, bool(request.form.get('con_seguro'))))
            conn.commit()
            flash('Empleado registrado correctamente.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar empleado: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_empleados'))

    cur.execute("""
        SELECT e.id_empleado, e.dni, e.nombres, e.apellidos, e.cargo, e.salario_base, e.con_seguro,
               e.sistema_pension, e.afp_nombre, e.estado, e.id_rol, r.nombre_rol
        FROM empleados e LEFT JOIN roles r ON r.id_rol = e.id_rol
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
    sistema_pension = request.form.get('sistema_pension')
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            UPDATE empleados
            SET dni = %s, nombres = %s, apellidos = %s, cargo = %s, salario_base = %s,
                sistema_pension = %s, afp_nombre = %s, estado = %s, id_rol = %s, con_seguro = %s
            WHERE id_empleado = %s;
        """, (solo_dni(request.form.get('dni')), nombre_persona(request.form.get('nombres')),
              nombre_persona(request.form.get('apellidos')), oracion(request.form.get('cargo')), request.form.get('salario_base'), sistema_pension,
              request.form.get('afp_nombre') if sistema_pension == 'afp' else None,
              request.form.get('estado'), request.form.get('id_rol') or None,
              bool(request.form.get('con_seguro')), request.form.get('id_empleado')))
        conn.commit()
        flash('Datos del empleado actualizados con éxito.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'Error al actualizar empleado: {e}', 'danger')
    cur.close()
    conn.close()
    return redirect(url_for('modulo_empleados'))


# ---------------------------------------------------------------------
# COMPRAS → INVENTARIO → GASTOS
# ---------------------------------------------------------------------
# Rubros de compra (pestañas en Compras): clave, nombre, ícono, categorías de gasto que entran
RUBROS_COMPRA = [
    ('alimentacion', 'Alimentación', 'bi-basket', ['ALI']),
    ('epp', 'Implementos de seguridad', 'bi-cone-striped', ['EPP']),
    ('aceros', 'Aceros y herramientas', 'bi-hammer', ['ACE']),
    ('combustible', 'Combustible', 'bi-fuel-pump', ['GAS', 'GASO', 'MAQ']),
    ('medicina', 'Medicina', 'bi-capsule', ['MED']),
    ('campamento', 'Campamento y limpieza', 'bi-house-door', ['CAMP']),
]


@app.route('/compras', methods=['GET', 'POST'])
@login_required
@requerir_permiso('compras', 'puede_ver')
def modulo_compras():
    """Una compra = un comprobante con una o varias líneas (cada línea va a Inventario y a Gastos)."""
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            fecha = request.form.get('fecha')
            ruc = solo_digitos(request.form.get('ruc'))
            if not fecha:
                raise ValueError('Indica la fecha de la compra.')
            if not mayusculas(request.form.get('proveedor')):
                raise ValueError('Escribe el proveedor.')
            if ruc and not ruc_valido(ruc):
                raise ValueError('El RUC del proveedor debe tener 11 dígitos.')
            id_proveedor = obtener_proveedor(cur, request.form.get('proveedor'), ruc)
            proveedor = nombre_proveedor(cur, id_proveedor)
            tipo_comp = request.form.get('tipo_comprobante') or None
            num_comp = mayusculas(request.form.get('numero_comprobante'))
            generar_gasto = bool(request.form.get('generar_gasto'))

            desc = request.form.getlist('linea_descripcion')
            cats = request.form.getlist('linea_categoria')
            subs = request.form.getlist('linea_subcategoria')
            items = request.form.getlist('linea_item')
            cants = request.form.getlist('linea_cantidad')
            unids = request.form.getlist('linea_unidad')
            precios = request.form.getlist('linea_precio')
            lineas = []
            for n in range(len(desc)):
                if not limpiar_texto(desc[n]) and not a_numero(cants[n] if n < len(cants) else 0):
                    continue                     # línea vacía: se ignora
                cantidad = a_numero(cants[n] if n < len(cants) else '')
                precio = a_numero(precios[n] if n < len(precios) else '', -1)
                if not limpiar_texto(desc[n]):
                    raise ValueError(f'Línea {n + 1}: escribe qué se compró.')
                if cantidad <= 0 or precio < 0:
                    raise ValueError(f'Línea {n + 1} ({desc[n]}): revisa la cantidad y el precio.')
                lineas.append((oracion(desc[n]), cats[n] if n < len(cats) else '', subs[n] if n < len(subs) else '',
                               items[n] if n < len(items) else '', cantidad,
                               limpiar_texto(unids[n] if n < len(unids) else '') or 'und', precio))
            if not lineas:
                raise ValueError('Agrega al menos una línea con lo que se compró.')

            cur.execute("""
                INSERT INTO compras_documentos (fecha, id_proveedor, proveedor, ruc, tipo_comprobante, numero_comprobante,
                                                observacion, id_usuario)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id_documento;
            """, (fecha, id_proveedor, proveedor, ruc, tipo_comp, num_comp,
                  oracion(request.form.get('observacion')), session.get('user_id')))
            id_doc = cur.fetchone()['id_documento']

            total_doc = 0.0
            for n, (descripcion, id_cat, sub, opcion_item, cantidad, unidad, precio) in enumerate(lineas, 1):
                if not id_cat:
                    codigo, sub_sug = sugerir_categoria(descripcion)
                    cur.execute("SELECT id_categoria FROM categorias_gasto WHERE codigo = %s;", (codigo or 'OPE',))
                    id_cat = cur.fetchone()['id_categoria']
                    sub = sub or sub_sug
                cur.execute("SELECT id_categoria, nombre FROM categorias_gasto WHERE id_categoria = %s;", (id_cat,))
                cat = cur.fetchone()
                if not cat:
                    raise ValueError(f'Línea {n}: categoría no válida.')
                id_sub, sub = obtener_subcategoria(cur, cat['id_categoria'], sub, descripcion)

                id_item = None
                if opcion_item == 'nuevo':
                    # Insumo nuevo: si ya existe uno con el mismo nombre (sin importar tildes o mayúsculas) se usa ese
                    clave = clave_texto(descripcion)
                    cur.execute("SELECT id_item FROM inventario WHERE clave = %s;", (clave,))
                    fila = cur.fetchone()
                    if fila:
                        id_item = fila['id_item']
                    else:
                        cur.execute("SELECT COALESCE(MAX(id_item), 0) + 1 AS n FROM inventario;")
                        codigo_item = f"INV-{cur.fetchone()['n']:04d}"
                        cur.execute("""
                            INSERT INTO inventario (codigo_item, nombre_item, categoria, stock_actual, unidad_medida, clave)
                            VALUES (%s, %s, %s, 0, %s, %s) RETURNING id_item;
                        """, (codigo_item, descripcion, sub or cat['nombre'], unidad, clave))
                        id_item = cur.fetchone()['id_item']
                elif opcion_item:
                    id_item = int(opcion_item)

                total = round(cantidad * precio, 2)
                total_doc += total
                cur.execute("""
                    INSERT INTO compras (fecha, proveedor, ruc, categoria, descripcion, cantidad, precio_unitario, total,
                                         id_usuario, id_item, id_categoria, subcategoria, unidad_medida,
                                         tipo_comprobante, numero_comprobante, id_proveedor, id_subcategoria, id_documento)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id_compra;
                """, (fecha, proveedor, ruc, cat['nombre'], descripcion, cantidad, precio, total, session.get('user_id'),
                      id_item, cat['id_categoria'], sub, unidad, tipo_comp, num_comp, id_proveedor, id_sub, id_doc))
                id_compra = cur.fetchone()['id_compra']
                if id_item:
                    ingresar_a_inventario(cur, id_item, cantidad, precio)
                if generar_gasto:
                    crear_gasto(cur, fecha, None, descripcion, total, session.get('user_id'), subcategoria=sub,
                                proveedor=proveedor, tipo_comprobante=tipo_comp, numero_comprobante=num_comp,
                                origen='compra', id_compra=id_compra, id_categoria=cat['id_categoria'],
                                id_proveedor=id_proveedor)
            conn.commit()
            flash(f'Compra guardada: {len(lineas)} línea(s) de {proveedor}, total S/ {total_doc:,.2f}.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar la compra: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_compras', rubro=request.form.get('rubro') or None))

    cur.execute("""
        SELECT c.*, i.codigo_item, i.nombre_item, i.unidad_medida AS unidad_item, cg.codigo AS codigo_categoria,
               EXISTS (SELECT 1 FROM gastos g WHERE g.id_compra = c.id_compra) AS en_gastos
        FROM compras c LEFT JOIN inventario i ON i.id_item = c.id_item
        LEFT JOIN categorias_gasto cg ON cg.id_categoria = c.id_categoria
        ORDER BY c.fecha DESC, COALESCE(c.id_documento, 0) DESC, c.id_compra;
    """)
    todas = cur.fetchall()
    # Compras separadas por rubro (pestañas): cada línea cae en el rubro de su categoría
    def rubro_de(linea):
        for clave, _, _, codigos in RUBROS_COMPRA:
            if linea['codigo_categoria'] in codigos:
                return clave
        return 'otros'
    rubros = []
    for clave, nombre, icono, codigos in RUBROS_COMPRA + [('otros', 'Otros', 'bi-three-dots', [])]:
        del_rubro = [l for l in todas if rubro_de(l) == clave]
        subtotales = {}
        for l in del_rubro:
            subtotales[l['subcategoria'] or 'Sin subcategoría'] = subtotales.get(l['subcategoria'] or 'Sin subcategoría', 0) + float(l['total'] or 0)
        rubros.append({'clave': clave, 'nombre': nombre, 'icono': icono, 'codigos': codigos,
                       'total': sum(float(l['total'] or 0) for l in del_rubro), 'n': len(del_rubro),
                       'subtotales': sorted(subtotales.items(), key=lambda x: -x[1])})
    # Lo anotado en Gastos para las categorías de cada rubro (incluye cuaderno, combustibles, etc.)
    cur.execute("""SELECT c.codigo, c.id_categoria, COALESCE(SUM(g.monto), 0) AS total FROM categorias_gasto c
                   LEFT JOIN gastos g ON g.id_categoria = c.id_categoria GROUP BY c.codigo, c.id_categoria;""")
    en_gastos = {r['codigo']: r for r in cur.fetchall()}
    for r in rubros:
        r['en_gastos'] = sum(float(en_gastos[c]['total']) for c in r['codigos'] if c in en_gastos)
        r['id_cat_gastos'] = en_gastos[r['codigos'][0]]['id_categoria'] if len(r['codigos']) == 1 and r['codigos'][0] in en_gastos else None
    rubro = request.args.get('rubro') if request.args.get('rubro') in [r['clave'] for r in rubros] else None
    lineas = [l for l in todas if not rubro or rubro_de(l) == rubro]
    # Agrupa las líneas por comprobante (las compras antiguas quedan como documentos de una línea)
    documentos, por_doc = [], {}
    for l in lineas:
        clave = ('d', l['id_documento']) if l['id_documento'] else ('c', l['id_compra'])
        if clave not in por_doc:
            por_doc[clave] = {'fecha': l['fecha'], 'proveedor': l['proveedor'], 'ruc': l['ruc'],
                              'tipo_comprobante': l['tipo_comprobante'], 'numero_comprobante': l['numero_comprobante'],
                              'lineas': [], 'total': 0.0}
            documentos.append(por_doc[clave])
        por_doc[clave]['lineas'].append(l)
        por_doc[clave]['total'] += float(l['total'] or 0)
    catalogo = catalogo_categorias(cur)
    cur.execute("SELECT id_item, codigo_item, nombre_item, unidad_medida, stock_actual FROM inventario ORDER BY nombre_item;")
    items = cur.fetchall()
    cur.execute("SELECT razon_social, ruc FROM catalogo_proveedores ORDER BY razon_social;")
    proveedores = cur.fetchall()
    cur.close()
    conn.close()
    rubro_actual = next((r for r in rubros if r['clave'] == rubro), None)
    if rubro_actual:
        cats_rubro = [c['id'] for c in catalogo['categorias'] if c['codigo'] in rubro_actual['codigos']]
        rubro_actual['id_categoria'] = cats_rubro[0] if len(cats_rubro) == 1 else ''
    return render_template('compras.html', documentos=documentos, catalogo=catalogo, items=items, rubros=rubros,
                           rubro=rubro_actual, total_compras=sum(float(l['total'] or 0) for l in todas),
                           proveedores=proveedores, tipos_comprobante=TIPOS_COMPROBANTE, hoy=date.today().isoformat())


# ---------------------------------------------------------------------
# MAQUINARIA
# ---------------------------------------------------------------------
@app.route('/maquinaria', methods=['GET', 'POST'])
@login_required
@requerir_permiso('maquinaria', 'puede_ver')
def modulo_maquinaria():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            cur.execute("""
                INSERT INTO maquinaria (codigo, nombre, tipo, horometro_actual, estado, fecha_ultimo_mantenimiento)
                VALUES (%s, %s, %s, %s, %s, NULL);
            """, (mayusculas(request.form.get('codigo')), oracion(request.form.get('nombre')), request.form.get('tipo'),
                  a_numero(request.form.get('horometro_actual')), request.form.get('estado')))
            conn.commit()
            msg = 'Equipo registrado correctamente.'
            if request.form.get('estado') == 'mantenimiento':
                msg += ' Aparece en Gestión de Mantenimiento como equipo en mantenimiento.'
            flash(msg, 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar equipo: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_maquinaria'))

    cur.execute("""
        SELECT id_maquinaria, codigo, nombre, tipo, horometro_actual, estado, fecha_ultimo_mantenimiento
        FROM maquinaria ORDER BY codigo ASC;
    """)
    equipos = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('maquinaria.html', equipos=equipos)


# ---------------------------------------------------------------------
# VOLADURAS
# ---------------------------------------------------------------------
@app.route('/voladuras', methods=['GET', 'POST'])
@login_required
@requerir_permiso('voladuras', 'puede_ver')
def modulo_voladuras():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            id_zona = request.form.get('id_zona', type=int)
            cur.execute("SELECT nombre FROM zonas WHERE id_zona = %s;", (id_zona,))
            zona = cur.fetchone()
            if not zona:
                raise ValueError('Elige la zona de la voladura.')
            perforados = int(request.form.get('taladros_perforados') or 0)
            disparados = int(request.form.get('taladros_disparados') or 0)
            if disparados > perforados:
                raise ValueError('No pueden dispararse más taladros de los perforados.')
            labor = oracion(request.form.get('labor')) or ''
            fecha = request.form.get('fecha')
            cur.execute("""
                INSERT INTO voladuras (fecha, labor_zona, taladros_perforados, taladros_disparados, tonelaje_estimado,
                                       id_usuario, id_zona)
                VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id_voladura;
            """, (fecha, f"{zona['nombre']} - {labor}" if labor else zona['nombre'], perforados, disparados,
                  a_numero(request.form.get('tonelaje_estimado')), session.get('user_id'), id_zona))
            id_voladura = cur.fetchone()['id_voladura']
            # Explosivos usados: se descuentan del inventario y quedan enlazados a la voladura
            for n in range(1, 4):
                id_item = request.form.get(f'item_{n}', type=int)
                cantidad = a_numero(request.form.get(f'cant_{n}'))
                if id_item and cantidad > 0:
                    registrar_consumo(cur, fecha, 'mina', id_item, cantidad, session.get('user_id'),
                                      observacion=f'Voladura #{id_voladura}', id_voladura=id_voladura)
            conn.commit()
            flash('Reporte de voladura registrado correctamente.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar voladura: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_voladuras'))

    cur.execute("""
        SELECT v.id_voladura, v.fecha, v.labor_zona, v.taladros_perforados, v.taladros_disparados,
               v.tonelaje_estimado, z.nombre AS zona,
               (SELECT STRING_AGG(i.nombre_item || ' ' || cd.cantidad || ' ' || COALESCE(i.unidad_medida, ''), ', ')
                FROM consumo_diario cd JOIN inventario i ON i.id_item = cd.id_item
                WHERE cd.id_voladura = v.id_voladura) AS explosivos
        FROM voladuras v LEFT JOIN zonas z ON z.id_zona = v.id_zona
        ORDER BY v.fecha DESC, v.id_voladura DESC;
    """)
    voladuras = cur.fetchall()
    cur.execute("SELECT id_zona, nombre FROM zonas ORDER BY nombre;")
    zonas = cur.fetchall()
    cur.execute("""SELECT id_item, nombre_item, stock_actual, unidad_medida FROM inventario
                   WHERE stock_actual > 0 ORDER BY (LOWER(COALESCE(categoria, '')) LIKE 'explosiv%%') DESC, nombre_item;""")
    items = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('voladuras.html', voladuras=voladuras, zonas=zonas, items=items)


# ---------------------------------------------------------------------
# COSTOS: gastos (incluye compras, mantenimiento y maquila) + planilla
# ---------------------------------------------------------------------
@app.route('/costos')
@login_required
@requerir_permiso('costos', 'puede_ver')
def modulo_costos():
    periodo = request.args.get('periodo') or 'todos'
    if periodo != 'todos' and not periodo_valido(periodo):
        periodo = 'todos'
    filtro = "TRUE" if periodo == 'todos' else "TO_CHAR({col}, 'YYYY-MM') = %(p)s"
    params = {'p': periodo}

    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute(f"""
        SELECT c.nombre, COALESCE(SUM(g.monto), 0) AS total
        FROM categorias_gasto c
        LEFT JOIN gastos g ON g.id_categoria = c.id_categoria AND {filtro.format(col='g.fecha')}
        GROUP BY c.id_categoria ORDER BY c.orden;
    """, params)
    por_categoria = [{**r, 'total': float(r['total'])} for r in cur.fetchall()]

    cur.execute(f"""
        SELECT origen, COALESCE(SUM(monto), 0) AS total, COUNT(*) AS n
        FROM gastos g WHERE {filtro.format(col='g.fecha')} GROUP BY origen ORDER BY total DESC;
    """, params)
    por_origen = cur.fetchall()

    planilla_filtro = "TRUE" if periodo == 'todos' else "pl.periodo = %(p)s"
    cur.execute(f"""
        SELECT COALESCE(SUM(d.sueldo_base + d.essalud_empleador), 0) AS t
        FROM detalle_planilla d JOIN planillas pl ON pl.id_planilla = d.id_planilla
        JOIN empleados e ON e.id_empleado = d.id_empleado
        WHERE e.con_seguro AND {planilla_filtro};
    """, params)
    planilla = float(cur.fetchone()['t'])

    cur.execute(f"SELECT COALESCE(SUM(total), 0) AS t FROM ventas v WHERE {filtro.format(col='v.fecha')};", params)
    ventas = float(cur.fetchone()['t'])
    cur.execute(f"SELECT COALESCE(SUM(toneladas_extraidas), 0) AS t FROM produccion p WHERE {filtro.format(col='p.fecha')};", params)
    toneladas = float(cur.fetchone()['t'])
    cur.execute(f"SELECT COALESCE(SUM(cantidad * costo_unitario), 0) AS t FROM consumo_diario c WHERE {filtro.format(col='c.fecha')};", params)
    consumo = float(cur.fetchone()['t'])
    cur.execute("SELECT COALESCE(SUM(stock_actual * costo_unitario), 0) AS t FROM inventario;")
    valor_inventario = float(cur.fetchone()['t'])

    cur.execute("SELECT DISTINCT TO_CHAR(fecha, 'YYYY-MM') AS p FROM gastos ORDER BY 1 DESC;")
    periodos = [r['p'] for r in cur.fetchall()]
    cur.close()
    conn.close()

    total_gastos = sum(float(r['total']) for r in por_categoria)
    total = total_gastos + planilla
    return render_template('costos.html', periodo=periodo, periodos=periodos, por_categoria=por_categoria,
                           por_origen=por_origen, total_gastos=total_gastos, planilla=planilla, total=total,
                           ventas=ventas, margen=ventas - total, toneladas=toneladas,
                           costo_tm=(total / toneladas) if toneladas else 0, consumo=consumo,
                           valor_inventario=valor_inventario)


# ---------------------------------------------------------------------
# FACTURACIÓN — se emite desde una venta (jala cliente, RUC y monto)
# ---------------------------------------------------------------------
@app.route('/facturacion', methods=['GET', 'POST'])
@login_required
@requerir_permiso('facturacion', 'puede_ver')
def modulo_facturacion():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            id_venta = request.form.get('id_venta', type=int)
            cur.execute("SELECT * FROM ventas WHERE id_venta = %s;", (id_venta,))
            venta = cur.fetchone()
            if not venta:
                raise ValueError('Elige la venta que se va a facturar.')
            cur.execute("SELECT numero_factura FROM facturacion WHERE id_venta = %s;", (id_venta,))
            ya = cur.fetchone()
            if ya:
                raise ValueError(f"Esa venta ya tiene la factura {ya['numero_factura']}.")
            ruc = (request.form.get('ruc') or venta['ruc_cliente'] or '').strip()
            if not ruc_valido(ruc):
                raise ValueError('La venta no tiene un RUC válido; escríbelo (11 dígitos).')
            if not venta['ruc_cliente']:
                cur.execute("UPDATE ventas SET ruc_cliente = %s WHERE id_venta = %s;", (ruc, id_venta))
            cur.execute("""
                INSERT INTO facturacion (numero_factura, cliente, ruc, fecha, monto_total, id_venta)
                VALUES (%s, %s, %s, %s, %s, %s);
            """, (mayusculas(request.form.get('numero_factura')), venta['cliente'], ruc,
                  request.form.get('fecha') or venta['fecha'], venta['total'], id_venta))
            conn.commit()
            flash(f"Factura {request.form.get('numero_factura')} emitida para {venta['cliente']}.", 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al emitir la factura: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_facturacion'))

    cur.execute("""
        SELECT f.*, v.mineral, v.toneladas, g.numero_guia
        FROM facturacion f
        LEFT JOIN ventas v ON v.id_venta = f.id_venta
        LEFT JOIN guias_remision g ON g.id_venta = f.id_venta
        ORDER BY f.fecha DESC, f.id_factura DESC;
    """)
    facturas = cur.fetchall()
    cur.execute("""
        SELECT v.* FROM ventas v
        WHERE NOT EXISTS (SELECT 1 FROM facturacion f WHERE f.id_venta = v.id_venta)
        ORDER BY v.fecha DESC;
    """)
    pendientes = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('facturacion.html', facturas=facturas, pendientes=pendientes,
                           sel=request.args.get('id_venta', type=int), hoy=date.today().isoformat())


# ---------------------------------------------------------------------
# GESTIÓN DE MANTENIMIENTO — sobre la maquinaria registrada
# ---------------------------------------------------------------------
@app.route('/mantenimiento', methods=['GET', 'POST'])
@login_required
@requerir_permiso('mantenimiento', 'puede_ver')
def modulo_mantenimiento():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            id_maq = request.form.get('id_maquinaria', type=int)
            cur.execute("SELECT * FROM maquinaria WHERE id_maquinaria = %s;", (id_maq,))
            maq = cur.fetchone()
            if not maq:
                raise ValueError('Elige un equipo registrado en Maquinaria.')
            fecha = request.form.get('fecha')
            costo = a_numero(request.form.get('costo'))
            horometro = a_numero(request.form.get('horometro'), None)
            nuevo_estado = request.form.get('nuevo_estado') or 'operativo'
            equipo = f"{maq['codigo']} - {maq['nombre']}"
            cur.execute("""
                INSERT INTO mantenimiento (equipo, tipo_mantenimiento, descripcion, costo, fecha, id_maquinaria, horometro)
                VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id_mantenimiento;
            """, (equipo, request.form.get('tipo_mantenimiento'), oracion(request.form.get('descripcion')), costo, fecha,
                  id_maq, horometro))
            id_mant = cur.fetchone()['id_mantenimiento']
            cur.execute("""
                UPDATE maquinaria
                SET estado = %s,
                    fecha_ultimo_mantenimiento = GREATEST(COALESCE(fecha_ultimo_mantenimiento, %s::date), %s::date),
                    horometro_actual = GREATEST(horometro_actual, COALESCE(%s, horometro_actual))
                WHERE id_maquinaria = %s;
            """, (nuevo_estado, fecha, fecha, horometro, id_maq))
            if costo > 0 and request.form.get('generar_gasto'):
                sub = sugerir_categoria(f"reparacion {equipo}")
                crear_gasto(cur, fecha, 'MANT', f"Mantenimiento {request.form.get('tipo_mantenimiento')}: {equipo}",
                            costo, session.get('user_id'), subcategoria=sub[1] if sub[0] == 'MANT' else 'Mecánico',
                            origen='mantenimiento',
                            id_mantenimiento=id_mant)
            conn.commit()
            flash(f'Mantenimiento registrado para {equipo}. Estado del equipo: {nuevo_estado}.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar mantenimiento: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_mantenimiento'))

    cur.execute("""
        SELECT m.*, mq.codigo, mq.nombre AS nombre_equipo
        FROM mantenimiento m LEFT JOIN maquinaria mq ON mq.id_maquinaria = m.id_maquinaria
        ORDER BY m.fecha DESC, m.id_mantenimiento DESC;
    """)
    mantenimientos = cur.fetchall()
    cur.execute("""
        SELECT mq.*, COUNT(m.id_mantenimiento) AS n_mant, COALESCE(SUM(m.costo), 0) AS costo_total
        FROM maquinaria mq LEFT JOIN mantenimiento m ON m.id_maquinaria = mq.id_maquinaria
        GROUP BY mq.id_maquinaria
        ORDER BY (mq.estado = 'mantenimiento') DESC, mq.codigo;
    """)
    equipos = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('mantenimiento.html', mantenimientos=mantenimientos, equipos=equipos,
                           sel=request.args.get('id_maquinaria', type=int), hoy=date.today().isoformat())


# ---------------------------------------------------------------------
# INVENTARIO (con costo, stock mínimo y movimientos)
# ---------------------------------------------------------------------
@app.route('/inventario', methods=['GET', 'POST'])
@login_required
@requerir_permiso('inventario', 'puede_ver')
def modulo_inventario():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            nombre = oracion(request.form.get('nombre_item'))
            cur.execute("SELECT codigo_item FROM inventario WHERE clave = %s;", (clave_texto(nombre),))
            ya = cur.fetchone()
            if ya:
                raise ValueError(f'Ya existe ese insumo ({ya["codigo_item"]}). Para sumar stock registra una compra.')
            cur.execute("SELECT COALESCE(MAX(id_item), 0) + 1 AS n FROM inventario;")
            codigo = f"INV-{cur.fetchone()['n']:04d}"
            cur.execute("""
                INSERT INTO inventario (codigo_item, nombre_item, categoria, stock_actual, unidad_medida,
                                        costo_unitario, stock_minimo, clave)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
            """, (codigo, nombre, oracion(request.form.get('categoria')),
                  a_numero(request.form.get('stock_actual')), limpiar_texto(request.form.get('unidad_medida')),
                  a_numero(request.form.get('costo_unitario')), a_numero(request.form.get('stock_minimo')),
                  clave_texto(nombre)))
            conn.commit()
            flash(f'Ítem {codigo} agregado al inventario.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar ítem: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_inventario'))

    cur.execute("""
        SELECT i.*, (i.stock_actual * i.costo_unitario) AS valor,
               (i.stock_minimo > 0 AND i.stock_actual <= i.stock_minimo) AS bajo
        FROM inventario i ORDER BY bajo DESC, i.nombre_item;
    """)
    items = cur.fetchall()
    valor_total = sum(float(i['valor'] or 0) for i in items)

    item_sel, movimientos = None, []
    id_item = request.args.get('item', type=int)
    if id_item:
        cur.execute("SELECT * FROM inventario WHERE id_item = %s;", (id_item,))
        item_sel = cur.fetchone()
        cur.execute("""
            SELECT fecha, 'Entrada' AS tipo, 'Compra a ' || COALESCE(proveedor, '—') AS detalle,
                   cantidad, precio_unitario AS costo_unitario
            FROM compras WHERE id_item = %(i)s
            UNION ALL
            SELECT fecha, 'Salida', 'Consumo ' || area || COALESCE(' · ' || observacion, ''), -cantidad, costo_unitario
            FROM consumo_diario WHERE id_item = %(i)s
            ORDER BY fecha DESC;
        """, {'i': id_item})
        movimientos = cur.fetchall()

    cur.execute("SELECT COALESCE(MAX(id_item), 0) + 1 AS n FROM inventario;")
    proximo_codigo = f"INV-{cur.fetchone()['n']:04d}"
    cur.close()
    conn.close()
    return render_template('inventario.html', items=items, proximo_codigo=proximo_codigo, valor_total=valor_total,
                           item_sel=item_sel, movimientos=movimientos)


@app.route('/inventario/minimo', methods=['POST'])
@login_required
@requerir_permiso('inventario', 'puede_editar')
def inventario_minimo():
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("UPDATE inventario SET stock_minimo = %s WHERE id_item = %s;",
                    (a_numero(request.form.get('stock_minimo')), request.form.get('id_item')))
        conn.commit()
        flash('Stock mínimo actualizado.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'Error: {e}', 'danger')
    cur.close()
    conn.close()
    return redirect(url_for('modulo_inventario'))


# ---------------------------------------------------------------------
# PLANTA DE PROCESAMIENTO — leyes por tonelada del lote
# ---------------------------------------------------------------------
@app.route('/planta_procesamiento', methods=['GET', 'POST'])
@login_required
@requerir_permiso('planta_procesamiento', 'puede_ver')
def modulo_planta_procesamiento():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            id_proc = request.form.get('id_procesamiento', type=int)
            cur.execute("SELECT * FROM procesamiento WHERE id_procesamiento = %s;", (id_proc,))
            lote = cur.fetchone()
            if not lote:
                raise ValueError('Elige el lote procesado al que pertenecen estas leyes.')
            toneladas = a_numero(request.form.get('toneladas_procesadas')) or float(lote['tm_procesadas'])
            cur.execute("""
                INSERT INTO planta_procesamiento
                    (fecha, toneladas_procesadas, ley_cobre, ley_oro, ley_plata, ley_zinc, concentrado_producido, id_procesamiento)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
            """, (request.form.get('fecha'), toneladas, a_numero(request.form.get('ley_cobre')),
                  a_numero(request.form.get('ley_oro')), a_numero(request.form.get('ley_plata')),
                  a_numero(request.form.get('ley_zinc')), a_numero(request.form.get('concentrado_producido')), id_proc))
            conn.commit()
            flash('Reporte de planta registrado con sus leyes por tonelada.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al guardar reporte de planta: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_planta_procesamiento'))

    # Contenido metálico = toneladas × ley por tonelada
    cur.execute("""
        SELECT pl.*, p.lote_origen, p.planta_concentradora,
               ROUND(pl.toneladas_procesadas * pl.ley_cobre / 100, 3) AS cu_tm,
               ROUND(pl.toneladas_procesadas * pl.ley_oro, 2)         AS au_g,
               ROUND(pl.toneladas_procesadas * pl.ley_plata, 2)       AS ag_oz,
               ROUND(pl.toneladas_procesadas * pl.ley_zinc / 100, 3)  AS zn_tm,
               CASE WHEN pl.toneladas_procesadas > 0
                    THEN ROUND(pl.concentrado_producido / pl.toneladas_procesadas * 100, 1) END AS ratio
        FROM planta_procesamiento pl
        LEFT JOIN procesamiento p ON p.id_procesamiento = pl.id_procesamiento
        ORDER BY pl.fecha DESC, pl.id_planta DESC;
    """)
    plantas = cur.fetchall()
    cur.execute("""SELECT id_procesamiento, lote_origen, planta_concentradora, fecha, tm_procesadas
                   FROM procesamiento ORDER BY fecha DESC;""")
    lotes = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('planta_procesamiento.html', plantas=plantas, lotes=lotes)


# ---------------------------------------------------------------------
# AUDITORÍA Y LOGS
# ---------------------------------------------------------------------
@app.route('/auditoria')
@login_required
@requerir_permiso('auditoria', 'puede_ver')
def modulo_auditoria():
    f = {
        'usuario': request.args.get('usuario', ''),
        'modulo': request.args.get('modulo', ''),
        'resultado': request.args.get('resultado', ''),
        'desde': request.args.get('desde', ''),
        'hasta': request.args.get('hasta', ''),
    }
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT a.id_log, u.username, a.accion, a.modulo, a.resultado, a.ip, a.fecha_hora
        FROM auditoria_logs a LEFT JOIN usuarios u ON a.id_usuario = u.id_usuario
        WHERE (%(usuario)s = '' OR u.username = %(usuario)s)
          AND (%(modulo)s = '' OR a.modulo = %(modulo)s)
          AND (%(resultado)s = '' OR a.resultado = %(resultado)s)
          AND (%(desde)s = '' OR a.fecha_hora >= NULLIF(%(desde)s, '')::date)
          AND (%(hasta)s = '' OR a.fecha_hora < NULLIF(%(hasta)s, '')::date + 1)
        ORDER BY a.fecha_hora DESC LIMIT 300;
    """, f)
    logs = cur.fetchall()
    cur.execute("SELECT DISTINCT username FROM usuarios ORDER BY 1;")
    usuarios = [r['username'] for r in cur.fetchall()]
    cur.execute("SELECT DISTINCT modulo FROM auditoria_logs WHERE modulo IS NOT NULL ORDER BY 1;")
    modulos = [r['modulo'] for r in cur.fetchall()]
    cur.close()
    conn.close()
    return render_template('auditoria.html', logs=logs, f=f, usuarios=usuarios, modulos=modulos)


@app.route('/auditoria/verificacion')
@login_required
@requerir_permiso('auditoria', 'puede_ver')
def verificacion_integridad():
    """Corre todas las verificaciones de relaciones e integridad de datos."""
    conn = get_db_connection()
    cur = conn.cursor()
    resultados = ejecutar_verificaciones(cur)
    cur.execute("""
        SELECT c.relname AS tabla,
               STRING_AGG(DISTINCT cf.relname, ', ') FILTER (WHERE k.conrelid = c.oid) AS se_relaciona_con,
               (SELECT STRING_AGG(DISTINCT ch.relname, ', ') FROM pg_constraint k2 JOIN pg_class ch ON ch.oid = k2.conrelid
                WHERE k2.contype = 'f' AND k2.confrelid = c.oid) AS la_usan
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_constraint k ON k.contype = 'f' AND k.conrelid = c.oid
        LEFT JOIN pg_class cf ON cf.oid = k.confrelid
        WHERE n.nspname = 'public' AND c.relkind = 'r'
        GROUP BY c.oid, c.relname ORDER BY c.relname;
    """)
    tablas = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('verificacion.html', resultados=resultados, tablas=tablas)


# ---------------------------------------------------------------------
# SEGURIDAD
# ---------------------------------------------------------------------
@app.route('/seguridad', methods=['GET', 'POST'])
@login_required
@requerir_permiso('seguridad', 'puede_ver')
def modulo_seguridad():
    conn = get_db_connection()
    cur = conn.cursor()
    if request.method == 'POST':
        try:
            if not request.form.get('id_zona'):
                raise ValueError('Indica la zona donde ocurrió.')
            cur.execute("""
                INSERT INTO seguridad_incidentes (fecha, tipo, descripcion, nivel_riesgo, id_zona, id_empleado,
                                                  id_maquinaria, id_usuario)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
            """, (request.form.get('fecha'), request.form.get('tipo'), oracion(request.form.get('descripcion')),
                  request.form.get('nivel_riesgo'), request.form.get('id_zona'),
                  request.form.get('id_empleado') or None, request.form.get('id_maquinaria') or None,
                  session.get('user_id')))
            conn.commit()
            flash('Reporte de seguridad guardado.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al guardar el reporte: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_seguridad'))
    cur.execute("""
        SELECT s.*, z.nombre AS zona, e.nombres || ' ' || e.apellidos AS empleado,
               mq.codigo AS equipo, u.username AS reportado_por
        FROM seguridad_incidentes s
        LEFT JOIN zonas z ON z.id_zona = s.id_zona
        LEFT JOIN empleados e ON e.id_empleado = s.id_empleado
        LEFT JOIN maquinaria mq ON mq.id_maquinaria = s.id_maquinaria
        LEFT JOIN usuarios u ON u.id_usuario = s.id_usuario
        ORDER BY s.fecha DESC;
    """)
    incidentes = cur.fetchall()
    cur.execute("SELECT id_zona, nombre FROM zonas ORDER BY nombre;")
    zonas = cur.fetchall()
    cur.execute("SELECT id_empleado, nombres || ' ' || apellidos AS nombre FROM empleados WHERE estado = 'activo' ORDER BY apellidos;")
    personal = cur.fetchall()
    cur.execute("SELECT id_maquinaria, codigo, nombre FROM maquinaria ORDER BY codigo;")
    maquinas = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('seguridad.html', incidentes=incidentes, zonas=zonas, personal=personal, maquinas=maquinas)


# ---------------------------------------------------------------------
# GUÍAS DE REMISIÓN — jalan destinatario, RUC, peso (TM) y ruta de la venta
# ---------------------------------------------------------------------
@app.route('/guias_remision', methods=['GET', 'POST'])
@login_required
@requerir_permiso('guias_remision', 'puede_ver')
def modulo_guias_remision():
    conn = get_db_connection()
    cur = conn.cursor()
    if request.method == 'POST':
        try:
            id_venta = request.form.get('id_venta', type=int)
            cur.execute("SELECT * FROM ventas WHERE id_venta = %s;", (id_venta,))
            venta = cur.fetchone()
            if not venta:
                raise ValueError('La guía se emite desde una venta: elige la venta.')
            cur.execute("SELECT numero_guia FROM guias_remision WHERE id_venta = %s;", (id_venta,))
            ya = cur.fetchone()
            if ya:
                raise ValueError(f"Esa venta ya tiene la guía {ya['numero_guia']}.")
            numero = mayusculas(request.form.get('numero_guia')) or ''
            if not numero:
                raise ValueError('Escribe el número de guía.')
            if not request.form.get('fecha_traslado'):
                raise ValueError('Indica la fecha de traslado.')
            toneladas = float(venta['toneladas'])
            cur.execute("""
                INSERT INTO guias_remision (numero_guia, fecha_traslado, destinatario, ruc_destinatario, punto_partida,
                                            punto_llegada, peso_total_kg, peso_toneladas, id_venta, mineral,
                                            motivo_traslado, placa, chofer)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
            """, (numero, request.form.get('fecha_traslado'), venta['cliente'], venta['ruc_cliente'],
                  oracion(request.form.get('punto_partida')) or venta['punto_partida'],
                  oracion(request.form.get('punto_llegada')) or venta['punto_llegada'],
                  round(toneladas * 1000, 2), toneladas, id_venta, venta['mineral'],
                  request.form.get('motivo_traslado') or 'Venta', placa_estandar(request.form.get('placa')) or venta['placa'],
                  nombre_persona(request.form.get('chofer')) or venta['chofer']))
            cur.execute("UPDATE ventas SET guia_remision = %s WHERE id_venta = %s;", (numero, id_venta))
            conn.commit()
            flash(f'Guía de remisión {numero} emitida ({toneladas} TM para {venta["cliente"]}).', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al emitir la guía: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('modulo_guias_remision'))

    cur.execute("SELECT * FROM guias_remision ORDER BY fecha_traslado DESC, id_guia DESC;")
    guias = cur.fetchall()
    cur.execute("""
        SELECT v.* FROM ventas v
        WHERE NOT EXISTS (SELECT 1 FROM guias_remision g WHERE g.id_venta = v.id_venta)
        ORDER BY v.fecha DESC;
    """)
    pendientes = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('guias_remision.html', guias=guias, pendientes=pendientes,
                           sel=request.args.get('id_venta', type=int))


# ---------------------------------------------------------------------
# ARRANQUE LOCAL (en el servidor la app la sirve Gunicorn)
# ---------------------------------------------------------------------
if __name__ == '__main__':
    app.run(debug=True, port=5000)
