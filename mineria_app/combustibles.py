"""
COMBUSTIBLES — registro de gas para cocina, gasolina, petróleo y lubricantes.

Cada registro (fecha, tipo, cantidad, precio, para qué equipo) se anota solo en Gastos
con su categoría: Gas para cocina, Gasolina o Combustible para máquinas.
Si se corrige o borra el registro, el gasto se corrige o borra también.
"""
from datetime import date
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from config import get_db_connection
from decoradores import login_required, requerir_permiso
from helpers import (a_numero, crear_gasto, obtener_proveedor, nombre_proveedor, sugerir_categoria, oracion, mayusculas,
                     nombre_persona, periodo_valido, TIPOS_COMPROBANTE)

combustibles_bp = Blueprint('combustibles', __name__)

# tipo → (categoría de gasto, unidad por defecto, subcategoría por defecto, ícono, color)
TIPOS_COMBUSTIBLE = {
    'Gas para cocina': ('GAS', 'balón', 'Balón de gas', 'bi-fire', '#c0392b'),
    'Gasolina': ('GASO', 'galón', 'Otros motores', 'bi-fuel-pump', '#b87333'),
    'Petróleo': ('MAQ', 'galón', 'Petróleo / diésel', 'bi-droplet-half', '#3d4450'),
    'Aceite y lubricantes': ('MAQ', 'galón', 'Lubricantes', 'bi-droplet', '#8a6d1f'),
}
CODIGOS_COMBUSTIBLE = ('GAS', 'GASO', 'MAQ')
UNIDADES = ['balón', 'galón', 'litro', 'cilindro', 'kg', 'und']


def validar_combustible(d):
    """Revisa y completa un registro (se usa al crear y al editar)."""
    if d.get('tipo') not in TIPOS_COMBUSTIBLE:
        raise ValueError('Elige el tipo: gas para cocina, gasolina, petróleo o aceite.')
    if not d.get('cantidad') or d['cantidad'] <= 0:
        raise ValueError('La cantidad debe ser mayor que cero.')
    if d.get('precio_unitario') is None or d['precio_unitario'] < 0:
        raise ValueError('Revisa el precio.')
    d['unidad'] = (d.get('unidad') or TIPOS_COMBUSTIBLE[d['tipo']][1]).strip().lower()
    d['total'] = round(d['cantidad'] * d['precio_unitario'], 2)
    return d


def sincronizar_gasto_combustible(cur, id_combustible, id_usuario):
    """Crea, actualiza o borra la línea de Gastos de un registro de combustible."""
    cur.execute("SELECT * FROM combustibles WHERE id_combustible = %s;", (id_combustible,))
    r = cur.fetchone()
    if not r:
        return
    codigo, _, sub_defecto, _, _ = TIPOS_COMBUSTIBLE[r['tipo']]
    sugerido, sub = sugerir_categoria(f"{r['tipo']} {r['uso'] or ''}")
    if sugerido != codigo or r['tipo'] == 'Aceite y lubricantes':
        sub = sub_defecto
    cur.execute("SELECT id_categoria FROM categorias_gasto WHERE codigo = %s;", (codigo,))
    id_cat = cur.fetchone()['id_categoria']
    concepto = f"{r['tipo']}: {float(r['cantidad']):g} {r['unidad']}" + (f" para {r['uso']}" if r['uso'] else '')
    cur.execute("SELECT id_gasto FROM gastos WHERE id_combustible = %s;", (id_combustible,))
    g = cur.fetchone()
    if g:
        cur.execute("DELETE FROM gastos WHERE id_gasto = %s;", (g['id_gasto'],))
    # el proveedor se vuelve a buscar por su nombre (por si se corrigió al editar)
    id_prov = obtener_proveedor(cur, r['proveedor']) if r['proveedor'] else None
    cur.execute("UPDATE combustibles SET id_proveedor = %s, proveedor = %s WHERE id_combustible = %s;",
                (id_prov, nombre_proveedor(cur, id_prov) if id_prov else None, id_combustible))
    if float(r['total']) > 0:
        id_gasto = crear_gasto(cur, r['fecha'], codigo, concepto, float(r['total']), id_usuario, subcategoria=sub,
                               tipo_comprobante=r['tipo_comprobante'], numero_comprobante=r['numero_comprobante'],
                               origen='combustible', id_categoria=id_cat, id_proveedor=id_prov)
        cur.execute("UPDATE gastos SET id_combustible = %s WHERE id_gasto = %s;", (id_combustible, id_gasto))


@combustibles_bp.route('/combustibles', methods=['GET', 'POST'])
@login_required
@requerir_permiso('combustibles', 'puede_ver')
def modulo_combustibles():
    conn = get_db_connection()
    cur = conn.cursor()
    if request.method == 'POST':
        try:
            d = validar_combustible({
                'tipo': request.form.get('tipo'), 'cantidad': a_numero(request.form.get('cantidad'), 0),
                'precio_unitario': a_numero(request.form.get('precio_unitario'), -1), 'unidad': request.form.get('unidad')})
            fecha = request.form.get('fecha')
            if not fecha:
                raise ValueError('Indica la fecha.')
            proveedor = mayusculas(request.form.get('proveedor'))
            id_prov = obtener_proveedor(cur, proveedor) if proveedor else None
            id_maq = request.form.get('id_maquinaria', type=int)
            uso = oracion(request.form.get('uso'))
            if id_maq and not uso:
                cur.execute("SELECT nombre FROM maquinaria WHERE id_maquinaria = %s;", (id_maq,))
                fila = cur.fetchone()
                uso = fila['nombre'] if fila else None
            cur.execute("""
                INSERT INTO combustibles (fecha, tipo, cantidad, unidad, precio_unitario, total, uso, id_maquinaria, proveedor,
                                          id_proveedor, tipo_comprobante, numero_comprobante, responsable, observacion, id_usuario)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id_combustible;
            """, (fecha, d['tipo'], d['cantidad'], d['unidad'], d['precio_unitario'], d['total'], uso, id_maq,
                  nombre_proveedor(cur, id_prov) if id_prov else None, id_prov, request.form.get('tipo_comprobante') or None,
                  mayusculas(request.form.get('numero_comprobante')), nombre_persona(request.form.get('responsable')),
                  oracion(request.form.get('observacion')), session.get('user_id')))
            id_c = cur.fetchone()['id_combustible']
            sincronizar_gasto_combustible(cur, id_c, session.get('user_id'))
            conn.commit()
            flash(f"{d['tipo']} registrado: {d['cantidad']:g} {d['unidad']} por S/ {d['total']:,.2f} (ya está en Gastos).", 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error al registrar el combustible: {e}', 'danger')
        cur.close()
        conn.close()
        return redirect(url_for('combustibles.modulo_combustibles', periodo=(request.form.get('fecha') or '')[:7] or None))

    periodo = request.args.get('periodo') or date.today().strftime('%Y-%m')
    if periodo != 'todos' and not periodo_valido(periodo):
        periodo = date.today().strftime('%Y-%m')
    tipo = request.args.get('tipo') if request.args.get('tipo') in TIPOS_COMBUSTIBLE else None
    filtro = "TRUE" if periodo == 'todos' else "TO_CHAR(fecha, 'YYYY-MM') = %(periodo)s"
    p = {'periodo': periodo, 'tipo': tipo}

    cur.execute(f"""SELECT tipo, COALESCE(SUM(total), 0) AS total, COALESCE(SUM(cantidad), 0) AS cantidad,
                           MIN(unidad) AS unidad, COUNT(*) AS n
                    FROM combustibles WHERE {filtro} GROUP BY tipo;""", p)
    por_tipo = {r['tipo']: r for r in cur.fetchall()}
    # Todo lo gastado en combustibles (incluye lo anotado directo en Gastos o en Compras)
    cur.execute(f"""SELECT c.codigo, c.nombre, COALESCE(SUM(g.monto), 0) AS total
                    FROM categorias_gasto c LEFT JOIN gastos g ON g.id_categoria = c.id_categoria AND {filtro.replace('fecha', 'g.fecha')}
                    WHERE c.codigo IN %(codigos)s GROUP BY c.codigo, c.nombre, c.orden ORDER BY c.orden;""", {**p, 'codigos': CODIGOS_COMBUSTIBLE})
    en_gastos = cur.fetchall()
    cur.execute(f"""SELECT COALESCE(uso, 'Sin especificar') AS uso, tipo, SUM(cantidad) AS cantidad, MIN(unidad) AS unidad, SUM(total) AS total
                    FROM combustibles WHERE {filtro} AND (%(tipo)s::text IS NULL OR tipo = %(tipo)s)
                    GROUP BY 1, 2 ORDER BY SUM(total) DESC LIMIT 12;""", p)
    por_uso = cur.fetchall()
    cur.execute(f"""SELECT c.*, m.codigo AS codigo_maquina FROM combustibles c LEFT JOIN maquinaria m ON m.id_maquinaria = c.id_maquinaria
                    WHERE {filtro.replace('fecha', 'c.fecha')} AND (%(tipo)s::text IS NULL OR c.tipo = %(tipo)s)
                    ORDER BY c.fecha DESC, c.id_combustible DESC;""", p)
    registros = cur.fetchall()
    cur.execute("""SELECT DISTINCT TO_CHAR(fecha, 'YYYY-MM') AS periodo FROM combustibles
                   UNION SELECT TO_CHAR(fecha, 'YYYY-MM') FROM gastos g JOIN categorias_gasto c USING (id_categoria)
                   WHERE c.codigo IN ('GAS', 'GASO', 'MAQ') UNION SELECT %s ORDER BY 1 DESC;""", (date.today().strftime('%Y-%m'),))
    periodos = [r['periodo'] for r in cur.fetchall()]
    cur.execute("SELECT id_maquinaria, codigo, nombre FROM maquinaria ORDER BY codigo;")
    maquinas = cur.fetchall()
    cur.execute("SELECT razon_social FROM catalogo_proveedores ORDER BY razon_social;")
    proveedores = [r['razon_social'] for r in cur.fetchall()]
    cur.close()
    conn.close()
    return render_template('combustibles.html', tipos=TIPOS_COMBUSTIBLE, por_tipo=por_tipo, en_gastos=en_gastos,
                           total_gastos=sum(float(r['total']) for r in en_gastos), por_uso=por_uso, registros=registros,
                           periodo=periodo, periodos=periodos, tipo=tipo, maquinas=maquinas, proveedores=proveedores,
                           unidades=UNIDADES, tipos_comprobante=TIPOS_COMPROBANTE, hoy=date.today().isoformat())
