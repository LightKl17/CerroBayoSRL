"""
Control del campamento (ECB): gastos por categoría, presupuesto, adelantos de dinero,
fotos de respaldo, viajes de abastecimiento y consumo diario (comedor, mina, máquinas).
"""
from datetime import date, timedelta
import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, Response, abort, send_from_directory
from config import get_db_connection
from decoradores import login_required, requerir_permiso
from helpers import (buscar_repetido, COSTOS_VIAJE, sincronizar_costos_viaje, a_numero, periodo_actual, periodo_con_datos, periodo_valido, guardar_respaldo, CARPETA_RESPALDOS,
                     registrar_consumo, obtener_proveedor, nombre_proveedor, obtener_subcategoria, catalogo_categorias,
                     oracion, mayusculas, limpiar_texto, nombre_persona, AREAS_CONSUMO, TIPOS_COMPROBANTE)

control_bp = Blueprint('control', __name__)


def _categorias(cur):
    cur.execute("SELECT id_categoria, codigo, nombre FROM categorias_gasto WHERE activo ORDER BY orden;")
    return cur.fetchall()


def _validar_gasto(cur):
    """Lee el formulario de gasto, valida y devuelve los valores enlazados (proveedor y empleado)."""
    monto = a_numero(request.form.get('monto'))
    if monto < 0:
        raise ValueError('El monto no puede ser negativo.')
    if not request.form.get('concepto', '').strip():
        raise ValueError('Escribe el concepto del gasto.')
    cur.execute("SELECT codigo FROM categorias_gasto WHERE id_categoria = %s;", (request.form.get('id_categoria'),))
    cat = cur.fetchone()
    if not cat:
        raise ValueError('Elige una categoría.')
    id_empleado = request.form.get('id_empleado', type=int)
    if cat['codigo'] == 'PLAN' and not id_empleado and not request.form.get('proveedor'):
        raise ValueError('Para "Planilla sin seguro" indica el empleado o a quién se pagó.')
    id_proveedor = obtener_proveedor(cur, request.form.get('proveedor')) if limpiar_texto(request.form.get('proveedor')) else None
    id_sub, sub = obtener_subcategoria(cur, request.form.get('id_categoria'), request.form.get('subcategoria'),
                                       request.form.get('concepto'))
    return {'monto': monto, 'id_proveedor': id_proveedor, 'id_empleado': id_empleado,
            'proveedor': nombre_proveedor(cur, id_proveedor), 'id_subcategoria': id_sub, 'subcategoria': sub,
            'concepto': oracion(request.form.get('concepto')), 'numero': mayusculas(request.form.get('numero_comprobante')),
            'observacion': oracion(request.form.get('observacion'))}


# ---------------------------------------------------------------------
# GASTOS Y PRESUPUESTO
# ---------------------------------------------------------------------
@control_bp.route('/gastos', methods=['GET', 'POST'])
@login_required
@requerir_permiso('gastos', 'puede_ver')
def modulo_gastos():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            v = _validar_gasto(cur)
            monto = v['monto']
            cur.execute("""
                INSERT INTO gastos (fecha, id_categoria, subcategoria, concepto, monto, proveedor,
                                    tipo_comprobante, numero_comprobante, por_verificar, observacion, id_usuario,
                                    id_proveedor, id_empleado, id_subcategoria)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id_gasto;
            """, (request.form.get('fecha'), request.form.get('id_categoria'), v['subcategoria'], v['concepto'],
                  monto, v['proveedor'], request.form.get('tipo_comprobante') or None, v['numero'],
                  bool(request.form.get('por_verificar')), v['observacion'], session.get('user_id'),
                  v['id_proveedor'], v['id_empleado'], v['id_subcategoria']))
            id_gasto = cur.fetchone()['id_gasto']

            guardar_respaldo(cur, request.files.get('foto'), f"Comprobante: {request.form.get('concepto', '')[:120]}",
                             'gastos', session.get('user_id'), id_gasto=id_gasto)
            aviso = buscar_repetido(cur, request.form.get('fecha'), monto, v['concepto'], v['numero'], excluir=id_gasto)
            if aviso:
                cur.execute("UPDATE gastos SET por_verificar = TRUE WHERE id_gasto = %s;", (id_gasto,))
            conn.commit()
            extra = f' ⚠ Ojo: {aviso["mensaje"]}. Quedó marcado «por verificar».' if aviso else ''
            flash(f'Gasto registrado: {v["concepto"]} (S/ {monto:,.2f}).{extra}', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar el gasto: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('control.modulo_gastos', periodo=(request.form.get('fecha') or '')[:7]))

    periodo = request.args.get('periodo') or periodo_con_datos(cur)
    if periodo != 'todos' and not periodo_valido(periodo):
        periodo = periodo_con_datos(cur)
    id_cat = request.args.get('categoria', type=int)
    solo_verificar = request.args.get('verificar') == '1'
    # Ver solo los gastos de un día (se usa desde Viajes para corregir el costo de ese día)
    dia = request.args.get('dia')
    try:
        dia = date.fromisoformat(dia).isoformat() if dia else None
    except ValueError:
        dia = None
    if dia:
        periodo = dia[:7]

    filtro_periodo = "TRUE" if periodo == 'todos' else "TO_CHAR(g.fecha, 'YYYY-MM') = %(periodo)s"
    params = {'periodo': periodo, 'cat': id_cat, 'dia': dia}

    cur.execute(f"""
        SELECT c.id_categoria, c.nombre, c.codigo,
               COALESCE(SUM(g.monto), 0) AS ejecutado, COUNT(g.id_gasto) AS registros,
               COALESCE((SELECT SUM(p.monto) FROM presupuestos p
                         WHERE p.id_categoria = c.id_categoria
                           AND (%(periodo)s = 'todos' OR p.periodo = %(periodo)s)), 0) AS presupuesto
        FROM categorias_gasto c
        LEFT JOIN gastos g ON g.id_categoria = c.id_categoria AND {filtro_periodo}
        WHERE c.activo
        GROUP BY c.id_categoria
        ORDER BY c.orden;
    """, params)
    resumen = cur.fetchall()
    total = sum(float(r['ejecutado']) for r in resumen)
    total_presupuesto = sum(float(r['presupuesto']) for r in resumen)

    condiciones = [filtro_periodo]
    if id_cat:
        condiciones.append("g.id_categoria = %(cat)s")
    if solo_verificar:
        condiciones.append("g.por_verificar")
    if dia:
        condiciones.append("g.fecha = %(dia)s")
    cur.execute(f"""
        SELECT g.*, c.nombre AS categoria, e.nombres || ' ' || e.apellidos AS empleado,
               (SELECT COUNT(*) FROM respaldos r WHERE r.id_gasto = g.id_gasto) AS fotos,
               (SELECT r.id_respaldo FROM respaldos r WHERE r.id_gasto = g.id_gasto ORDER BY r.id_respaldo LIMIT 1) AS foto
        FROM gastos g
        JOIN categorias_gasto c ON c.id_categoria = g.id_categoria
        LEFT JOIN empleados e ON e.id_empleado = g.id_empleado
        WHERE {' AND '.join(condiciones)}
        ORDER BY g.fecha DESC, g.id_gasto DESC;
    """, params)
    gastos = cur.fetchall()

    cur.execute(f"SELECT COUNT(*) AS n FROM gastos g WHERE g.por_verificar AND {filtro_periodo};", params)
    n_verificar = cur.fetchone()['n']

    cur.execute("""
        SELECT DISTINCT TO_CHAR(fecha, 'YYYY-MM') AS periodo FROM gastos
        UNION SELECT %s ORDER BY 1 DESC;
    """, (periodo_actual(),))
    periodos = [r['periodo'] for r in cur.fetchall()]

    cur.execute("SELECT * FROM adelantos ORDER BY fecha DESC, id_adelanto DESC;")
    adelantos = cur.fetchall()
    cur.execute("SELECT moneda, SUM(monto) AS total FROM adelantos GROUP BY moneda ORDER BY moneda;")
    total_adelantos = cur.fetchall()

    cur.execute("""
        SELECT r.id_respaldo, r.titulo, r.descripcion, r.archivo, r.tipo_mime, g.concepto, g.fecha AS fecha_gasto
        FROM respaldos r LEFT JOIN gastos g ON g.id_gasto = r.id_gasto
        WHERE r.modulo = 'gastos'
        ORDER BY r.id_gasto NULLS FIRST, r.fecha_subida DESC;
    """)
    respaldos = cur.fetchall()

    categorias = _categorias(cur)
    cur.execute("SELECT id_empleado, nombres || ' ' || apellidos AS nombre, con_seguro FROM empleados "
                "WHERE estado = 'activo' ORDER BY apellidos;")
    empleados = cur.fetchall()
    cur.execute("SELECT razon_social FROM catalogo_proveedores ORDER BY razon_social;")
    proveedores = cur.fetchall()
    catalogo = catalogo_categorias(cur)
    cur.close()
    conn.close()

    return render_template('gastos.html', empleados=empleados, proveedores=proveedores, catalogo=catalogo, resumen=resumen, total=total, total_presupuesto=total_presupuesto,
                           gastos=gastos, periodo=periodo, periodos=periodos, id_cat=id_cat,
                           solo_verificar=solo_verificar, dia=dia, n_verificar=n_verificar, adelantos=adelantos,
                           total_adelantos=total_adelantos, respaldos=respaldos, categorias=categorias,
                           tipos_comprobante=TIPOS_COMPROBANTE, hoy=date.today().isoformat())


@control_bp.route('/gastos/editar', methods=['POST'])
@login_required
@requerir_permiso('gastos', 'puede_editar')
def editar_gasto():
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT origen FROM gastos WHERE id_gasto = %s;", (request.form.get('id_gasto'),))
        fila = cur.fetchone()
        if not fila:
            raise ValueError('El gasto no existe.')
        if fila['origen'] != 'manual':
            raise ValueError(f"Este gasto viene del módulo de {fila['origen']}; corrígelo allí.")
        v = _validar_gasto(cur)
        cur.execute("""
            UPDATE gastos SET fecha = %s, id_categoria = %s, subcategoria = %s, concepto = %s, monto = %s,
                   proveedor = %s, tipo_comprobante = %s, numero_comprobante = %s,
                   por_verificar = %s, observacion = %s, id_proveedor = %s, id_empleado = %s, id_subcategoria = %s
            WHERE id_gasto = %s;
        """, (request.form.get('fecha'), request.form.get('id_categoria'), v['subcategoria'], v['concepto'], v['monto'],
              v['proveedor'], request.form.get('tipo_comprobante') or None, v['numero'],
              bool(request.form.get('por_verificar')), v['observacion'], v['id_proveedor'], v['id_empleado'],
              v['id_subcategoria'], request.form.get('id_gasto')))
        guardar_respaldo(cur, request.files.get('foto'), f"Comprobante: {request.form.get('concepto', '')[:120]}",
                         'gastos', session.get('user_id'), id_gasto=request.form.get('id_gasto'))
        conn.commit()
        flash(f'Gasto #{request.form.get("id_gasto")} actualizado.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'Error al actualizar el gasto: {e}', 'danger')
    cur.close()
    conn.close()
    return redirect(request.referrer or url_for('control.modulo_gastos'))


@control_bp.route('/gastos/eliminar', methods=['POST'])
@login_required
@requerir_permiso('gastos', 'puede_eliminar')
def eliminar_gasto():
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM gastos WHERE id_gasto = %s AND origen = 'manual' RETURNING concepto;",
                    (request.form.get('id_gasto'),))
        fila = cur.fetchone()
        if not fila:
            raise ValueError('Solo se pueden eliminar gastos registrados a mano en este módulo.')
        conn.commit()
        flash(f'Gasto eliminado: {fila["concepto"]}.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'Error al eliminar el gasto: {e}', 'danger')
    cur.close()
    conn.close()
    return redirect(request.referrer or url_for('control.modulo_gastos'))


@control_bp.route('/gastos/presupuesto', methods=['POST'])
@login_required
@requerir_permiso('gastos', 'puede_editar')
def guardar_presupuesto():
    periodo = request.form.get('periodo')
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if not periodo_valido(periodo):
            raise ValueError('Elige un mes válido.')
        for cat in _categorias(cur):
            valor = request.form.get(f"monto_{cat['id_categoria']}")
            if valor in (None, ''):
                continue
            cur.execute("""
                INSERT INTO presupuestos (periodo, id_categoria, monto) VALUES (%s, %s, %s)
                ON CONFLICT (periodo, id_categoria) DO UPDATE SET monto = EXCLUDED.monto;
            """, (periodo, cat['id_categoria'], a_numero(valor)))
        conn.commit()
        flash(f'Presupuesto de {periodo} guardado.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'Error al guardar el presupuesto: {e}', 'danger')
    cur.close()
    conn.close()
    return redirect(url_for('control.modulo_gastos', periodo=periodo))


@control_bp.route('/gastos/adelanto', methods=['POST'])
@login_required
@requerir_permiso('gastos', 'puede_crear')
def registrar_adelanto():
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        monto = a_numero(request.form.get('monto'))
        if monto <= 0:
            raise ValueError('El monto debe ser mayor que cero.')
        cur.execute("""
            INSERT INTO adelantos (fecha, entregado_por, destino, monto, moneda, medio, observacion, id_usuario)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
        """, (request.form.get('fecha'), nombre_persona(request.form.get('entregado_por')),
              mayusculas(request.form.get('destino')) or 'ECB', monto, request.form.get('moneda') or 'PEN',
              oracion(request.form.get('medio')), oracion(request.form.get('observacion')), session.get('user_id')))
        conn.commit()
        flash('Adelanto de dinero registrado.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'Error al registrar el adelanto: {e}', 'danger')
    cur.close()
    conn.close()
    return redirect(url_for('control.modulo_gastos', tab='adelantos'))


def _guardar_respaldo(modulo):
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if not guardar_respaldo(cur, request.files.get('archivo'), request.form.get('titulo', '').strip() or 'Foto de respaldo',
                                modulo, session.get('user_id'), descripcion=request.form.get('descripcion') or None):
            raise ValueError('Selecciona una foto o PDF.')
        conn.commit()
        flash('Foto de respaldo guardada.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'Error al subir la foto: {e}', 'danger')
    cur.close()
    conn.close()


@control_bp.route('/gastos/respaldo', methods=['POST'])
@login_required
@requerir_permiso('gastos', 'puede_crear')
def subir_respaldo():
    _guardar_respaldo('gastos')
    return redirect(url_for('control.modulo_gastos', tab='fotos'))


@control_bp.route('/viajes/respaldo', methods=['POST'])
@login_required
@requerir_permiso('viajes', 'puede_crear')
def subir_respaldo_viajes():
    _guardar_respaldo('viajes')
    return redirect(url_for('control.modulo_viajes'))


# ---------------------------------------------------------------------
# VIAJES DE ABASTECIMIENTO
# ---------------------------------------------------------------------
@control_bp.route('/viajes', methods=['GET', 'POST'])
@login_required
@requerir_permiso('viajes', 'puede_ver')
def modulo_viajes():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            id_empleado = request.form.get('id_empleado', type=int)
            responsable = nombre_persona(request.form.get('responsable')) or ''
            if id_empleado:
                cur.execute("SELECT nombres || ' ' || apellidos AS n FROM empleados WHERE id_empleado = %s;", (id_empleado,))
                fila = cur.fetchone()
                if not fila:
                    raise ValueError('Ese empleado no existe.')
                responsable = responsable or fila['n']
            if not responsable:
                raise ValueError('Indica quién hizo el viaje.')
            costos = {}
            for col, _, _, texto in COSTOS_VIAJE:
                valor = a_numero(request.form.get(col), 0) or 0
                if valor < 0:
                    raise ValueError(f'{texto}: el monto no puede ser negativo.')
                costos[col] = valor
            cur.execute("""
                INSERT INTO viajes (fecha, responsable, destino, detalle, vehiculo, id_usuario, id_empleado,
                                    alquiler_camioneta, combustible, otros_costos)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id_viaje;
            """, (request.form.get('fecha'), responsable,
                  oracion(request.form.get('destino')) or 'ECB', oracion(request.form.get('detalle')),
                  oracion(request.form.get('vehiculo')), session.get('user_id'), id_empleado,
                  costos['alquiler_camioneta'], costos['combustible'], costos['otros_costos']))
            sincronizar_costos_viaje(cur, cur.fetchone()['id_viaje'], session.get('user_id'))
            conn.commit()
            total_viaje = sum(costos.values())
            flash('Viaje registrado' + (f' con costo de S/ {total_viaje:,.2f} (ya está en Gastos).' if total_viaje else '.'), 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar el viaje: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('control.modulo_viajes'))

    # Cada viaje se muestra junto con lo gastado ese mismo día
    cur.execute("""
        SELECT v.*, e.cargo,
               COALESCE(v.alquiler_camioneta, 0) + COALESCE(v.combustible, 0) + COALESCE(v.otros_costos, 0) AS costo_viaje,
               COALESCE((SELECT SUM(g.monto) FROM gastos g WHERE g.fecha = v.fecha
                         AND g.id_viaje IS DISTINCT FROM v.id_viaje), 0) AS gasto_dia
        FROM viajes v LEFT JOIN empleados e ON e.id_empleado = v.id_empleado
        ORDER BY v.fecha DESC, v.id_viaje DESC;
    """)
    viajes = cur.fetchall()
    # Quien hace los viajes (César): viene marcado en el formulario
    cur.execute("""SELECT COALESCE(
                       (SELECT id_empleado FROM viajes WHERE id_empleado IS NOT NULL GROUP BY id_empleado ORDER BY COUNT(*) DESC LIMIT 1),
                       (SELECT id_empleado FROM empleados WHERE fn_clave(nombres) LIKE 'cesar%%' AND estado = 'activo' ORDER BY id_empleado LIMIT 1)
                   ) AS id;""")
    id_habitual = cur.fetchone()['id']
    cur.execute("SELECT responsable, COUNT(*) AS n FROM viajes GROUP BY responsable ORDER BY n DESC;")
    por_responsable = cur.fetchall()
    cur.execute("SELECT id_respaldo, titulo, archivo, tipo_mime FROM respaldos WHERE modulo = 'viajes' ORDER BY fecha_subida DESC;")
    respaldos = cur.fetchall()
    cur.execute("SELECT id_empleado, nombres || ' ' || apellidos AS nombre FROM empleados "
                "WHERE estado = 'activo' ORDER BY apellidos;")
    personal = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('viajes.html', id_habitual=id_habitual, viajes=viajes, por_responsable=por_responsable,
                           respaldos=respaldos, personal=personal, hoy=date.today().isoformat())


# ---------------------------------------------------------------------
# CONSUMO DIARIO (lo que se cocina y lo que se usa cada día)
# ---------------------------------------------------------------------
@control_bp.route('/consumo_diario', methods=['GET', 'POST'])
@login_required
@requerir_permiso('consumo_diario', 'puede_ver')
def modulo_consumo():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        try:
            registrar_consumo(cur, request.form.get('fecha'), request.form.get('area'),
                              int(request.form.get('id_item')), a_numero(request.form.get('cantidad')),
                              session.get('user_id'),
                              id_responsable=request.form.get('id_responsable') or None,
                              id_maquinaria=request.form.get('id_maquinaria') or None,
                              observacion=request.form.get('observacion') or None)
            conn.commit()
            flash('Consumo registrado y descontado del inventario.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'No se registró el consumo: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('control.modulo_consumo'))

    hasta = request.args.get('hasta') or date.today().isoformat()
    desde = request.args.get('desde') or (date.fromisoformat(hasta) - timedelta(days=13)).isoformat()
    area = request.args.get('area') or ''

    cur.execute("""
        SELECT cd.*, i.nombre_item, i.unidad_medida, (cd.cantidad * cd.costo_unitario) AS costo,
               mq.codigo AS maquina, e.nombres || ' ' || e.apellidos AS responsable
        FROM consumo_diario cd
        JOIN inventario i ON i.id_item = cd.id_item
        LEFT JOIN maquinaria mq ON mq.id_maquinaria = cd.id_maquinaria
        LEFT JOIN empleados e ON e.id_empleado = cd.id_responsable
        WHERE cd.fecha BETWEEN %(desde)s AND %(hasta)s AND (%(area)s = '' OR cd.area = %(area)s)
        ORDER BY cd.fecha DESC, cd.area, cd.id_consumo;
    """, {'desde': desde, 'hasta': hasta, 'area': area})
    consumos = cur.fetchall()

    cur.execute("""
        SELECT fecha, tipo_comida, menu, cantidad_personas, costo FROM alimentacion
        WHERE fecha BETWEEN %s AND %s ORDER BY fecha DESC,
              CASE tipo_comida WHEN 'desayuno' THEN 1 WHEN 'almuerzo' THEN 2 ELSE 3 END;
    """, (desde, hasta))
    comidas = cur.fetchall()

    cur.execute("""
        SELECT fecha, SUM(monto) AS total, COUNT(*) AS n FROM gastos
        WHERE fecha BETWEEN %s AND %s GROUP BY fecha;
    """, (desde, hasta))
    gastos_dia = {r['fecha']: r for r in cur.fetchall()}

    # Arma el historial día por día
    dias = {}
    for c in consumos:
        dias.setdefault(c['fecha'], {'consumos': [], 'comidas': [], 'costo': 0.0})
        dias[c['fecha']]['consumos'].append(c)
        dias[c['fecha']]['costo'] += float(c['costo'] or 0)
    if not area or area == 'comedor':
        for m in comidas:
            dias.setdefault(m['fecha'], {'consumos': [], 'comidas': [], 'costo': 0.0})
            dias[m['fecha']]['comidas'].append(m)
    historial = [{'fecha': f, **dias[f], 'gastos': gastos_dia.get(f)} for f in sorted(dias, reverse=True)]

    cur.execute("""SELECT id_item, codigo_item, nombre_item, stock_actual, unidad_medida
                   FROM inventario WHERE stock_actual > 0 ORDER BY nombre_item;""")
    items = cur.fetchall()
    cur.execute("SELECT id_maquinaria, codigo, nombre FROM maquinaria ORDER BY codigo;")
    maquinas = cur.fetchall()
    cur.execute("""SELECT id_empleado, nombres || ' ' || apellidos AS nombre FROM empleados
                   WHERE estado = 'activo' ORDER BY apellidos;""")
    personal = cur.fetchall()
    cur.close()
    conn.close()

    return render_template('consumo_diario.html', historial=historial, items=items, maquinas=maquinas,
                           personal=personal, areas=AREAS_CONSUMO, desde=desde, hasta=hasta, area=area,
                           hoy=date.today().isoformat())


# ---------------------------------------------------------------------
# VER UNA FOTO O PDF DE RESPALDO (guardado en la base de datos)
# ---------------------------------------------------------------------
@control_bp.route('/respaldo/<int:id_respaldo>')
@login_required
def ver_respaldo(id_respaldo):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT archivo, contenido, tipo_mime FROM respaldos WHERE id_respaldo = %s;", (id_respaldo,))
    r = cur.fetchone()
    cur.close()
    conn.close()
    if not r:
        abort(404)
    if r['contenido'] is not None:
        return Response(bytes(r['contenido']), mimetype=r['tipo_mime'] or 'application/octet-stream',
                        headers={'Content-Disposition': f'inline; filename="{r["archivo"]}"',
                                 'Cache-Control': 'private, max-age=86400'})
    # Fotos del cuaderno que vienen dentro del proyecto (static/uploads/respaldos)
    if os.path.exists(os.path.join(CARPETA_RESPALDOS, r['archivo'])):
        return send_from_directory(CARPETA_RESPALDOS, r['archivo'])
    abort(404)
