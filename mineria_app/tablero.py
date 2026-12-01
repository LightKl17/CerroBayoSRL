"""
TABLERO DE ANÁLISIS (estilo Power BI): gráficos interactivos con filtros cruzados
(al tocar una barra se filtra todo el tablero) y exportación a CSV para Excel o Power BI.
"""
import csv
import io
from datetime import date, timedelta
from flask import Blueprint, render_template, request, Response
from config import get_db_connection
from decoradores import login_required, requerir_permiso

tablero_bp = Blueprint('tablero', __name__)


def _filtros():
    hoy = date.today()
    try:
        hasta = date.fromisoformat(request.args.get('hasta') or hoy.isoformat())
    except ValueError:
        hasta = hoy
    try:
        desde = date.fromisoformat(request.args.get('desde') or '')
    except ValueError:
        desde = (hasta.replace(day=1) - timedelta(days=62)).replace(day=1)
    if desde > hasta:
        desde, hasta = hasta, desde
    return {'desde': desde, 'hasta': hasta,
            'categoria': request.args.get('categoria', type=int),
            'proveedor': request.args.get('proveedor', type=int)}


def _where(f, alias='g'):
    cond = [f"{alias}.fecha BETWEEN %(desde)s AND %(hasta)s"]
    if f['categoria']:
        cond.append(f"{alias}.id_categoria = %(categoria)s")
    if f['proveedor']:
        cond.append(f"{alias}.id_proveedor = %(proveedor)s")
    return ' AND '.join(cond)


@tablero_bp.route('/tablero')
@login_required
@requerir_permiso('tablero', 'puede_ver')
def modulo_tablero():
    f = _filtros()
    w = _where(f)
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute(f"""SELECT COALESCE(SUM(monto), 0) AS total, COUNT(*) AS n, COUNT(DISTINCT fecha) AS dias,
                           COUNT(*) FILTER (WHERE por_verificar) AS verificar
                    FROM gastos g WHERE {w};""", f)
    k = cur.fetchone()
    cur.execute("SELECT COALESCE(SUM(total), 0) AS t FROM ventas WHERE fecha BETWEEN %(desde)s AND %(hasta)s;", f)
    ventas = float(cur.fetchone()['t'])
    cur.execute("SELECT COALESCE(SUM(toneladas_extraidas), 0) AS t FROM produccion WHERE fecha BETWEEN %(desde)s AND %(hasta)s;", f)
    toneladas = float(cur.fetchone()['t'])
    cur.execute("""SELECT moneda, SUM(monto) AS t FROM adelantos WHERE fecha BETWEEN %(desde)s AND %(hasta)s
                   GROUP BY moneda ORDER BY moneda;""", f)
    adelantos = cur.fetchall()

    # Por categoría (sin el filtro de categoría, para poder cambiar de una a otra)
    f_sin_cat = dict(f, categoria=None)
    cur.execute(f"""SELECT c.id_categoria AS id, c.nombre, COALESCE(SUM(g.monto), 0) AS total
                    FROM categorias_gasto c LEFT JOIN gastos g ON g.id_categoria = c.id_categoria AND {_where(f_sin_cat)}
                    GROUP BY c.id_categoria ORDER BY total DESC;""", f_sin_cat)
    por_categoria = [dict(r, total=float(r['total'])) for r in cur.fetchall()]

    cur.execute(f"""SELECT COALESCE(g.subcategoria, 'Sin subcategoría') AS nombre, SUM(g.monto) AS total
                    FROM gastos g WHERE {w} GROUP BY 1 ORDER BY total DESC LIMIT 12;""", f)
    por_sub = [dict(r, total=float(r['total'])) for r in cur.fetchall()]

    cur.execute(f"""SELECT g.id_proveedor AS id, COALESCE(g.proveedor, 'Sin proveedor') AS nombre, SUM(g.monto) AS total
                    FROM gastos g WHERE {_where(dict(f, proveedor=None))}
                    GROUP BY 1, 2 ORDER BY total DESC LIMIT 10;""", dict(f, proveedor=None))
    proveedores = [dict(r, total=float(r['total'])) for r in cur.fetchall()]

    cur.execute("""
        SELECT m.mes, COALESCE(p.tm, 0) AS tm, COALESCE(v.ventas, 0) AS ventas, COALESCE(g.gastos, 0) AS gastos FROM
          (SELECT DISTINCT TO_CHAR(d, 'YYYY-MM') AS mes FROM generate_series(%(desde)s::date, %(hasta)s::date, '1 month') d
           UNION SELECT TO_CHAR(%(hasta)s::date, 'YYYY-MM')) m
          LEFT JOIN (SELECT TO_CHAR(fecha, 'YYYY-MM') AS mes, SUM(toneladas_extraidas) AS tm FROM produccion GROUP BY 1) p USING (mes)
          LEFT JOIN (SELECT TO_CHAR(fecha, 'YYYY-MM') AS mes, SUM(total) AS ventas FROM ventas GROUP BY 1) v USING (mes)
          LEFT JOIN (SELECT TO_CHAR(fecha, 'YYYY-MM') AS mes, SUM(monto) AS gastos FROM gastos GROUP BY 1) g USING (mes)
        ORDER BY m.mes;""", f)
    mensual = [dict(r, tm=float(r['tm']), ventas=float(r['ventas']), gastos=float(r['gastos'])) for r in cur.fetchall()]

    # KPI: gastos con sustento (comprobante). Meta: 80 % del monto.
    CON_COMPROBANTE = """((g.tipo_comprobante IS NOT NULL AND g.tipo_comprobante <> 'Efectivo')
                          OR NULLIF(TRIM(g.numero_comprobante), '') IS NOT NULL)"""
    cur.execute(f"""SELECT c.id_categoria AS id, c.nombre,
                           COALESCE(SUM(g.monto) FILTER (WHERE {CON_COMPROBANTE}), 0) AS con,
                           COALESCE(SUM(g.monto) FILTER (WHERE NOT {CON_COMPROBANTE}), 0) AS sin
                    FROM categorias_gasto c JOIN gastos g ON g.id_categoria = c.id_categoria AND {_where(f_sin_cat)}
                    GROUP BY c.id_categoria ORDER BY SUM(g.monto) DESC;""", f_sin_cat)
    sustento = [dict(r, con=float(r['con']), sin=float(r['sin'])) for r in cur.fetchall()]
    cur.execute(f"SELECT COALESCE(SUM(g.monto) FILTER (WHERE {CON_COMPROBANTE}), 0) AS con FROM gastos g WHERE {w};", f)
    con_comprobante = float(cur.fetchone()['con'])
    cur.execute("""SELECT COALESCE(SUM(monto), 0) AS t FROM presupuestos
                   WHERE periodo BETWEEN TO_CHAR(%(desde)s::date, 'YYYY-MM') AND TO_CHAR(%(hasta)s::date, 'YYYY-MM')
                     AND (%(categoria)s::int IS NULL OR id_categoria = %(categoria)s::int);""", f)
    presupuesto = float(cur.fetchone()['t'])

    cur.execute(f"""SELECT g.fecha, c.nombre AS categoria, g.subcategoria, g.concepto, g.proveedor, g.monto, g.por_verificar
                    FROM gastos g JOIN categorias_gasto c ON c.id_categoria = g.id_categoria
                    WHERE {w} ORDER BY g.monto DESC LIMIT 15;""", f)
    mayores = cur.fetchall()

    nombre_cat = next((c['nombre'] for c in por_categoria if c['id'] == f['categoria']), None) if f['categoria'] else None
    nombre_prov = next((p['nombre'] for p in proveedores if p['id'] == f['proveedor']), None) if f['proveedor'] else None
    if f['proveedor'] and not nombre_prov:
        cur.execute("SELECT razon_social FROM catalogo_proveedores WHERE id_proveedor = %s;", (f['proveedor'],))
        fila = cur.fetchone()
        nombre_prov = fila['razon_social'] if fila else None
    cur.close()
    conn.close()

    total = float(k['total'])
    return render_template('tablero.html', f=f, total=total, n=k['n'], verificar=k['verificar'],
                           promedio=(total / k['dias']) if k['dias'] else 0, ventas=ventas, toneladas=toneladas,
                           costo_tm=(total / toneladas) if toneladas else 0, adelantos=adelantos,
                           por_categoria=por_categoria, por_sub=por_sub, proveedores=proveedores,
                           mensual=mensual, mayores=mayores,
                           nombre_cat=nombre_cat, nombre_prov=nombre_prov, sustento=sustento,
                           con_comprobante=con_comprobante, sin_comprobante=total - con_comprobante,
                           pct_comprobante=(con_comprobante / total * 100) if total else 0, META_COMPROBANTE=80,
                           presupuesto=presupuesto)


@tablero_bp.route('/tablero/exportar.csv')
@login_required
@requerir_permiso('tablero', 'puede_ver')
def exportar():
    """Los gastos filtrados en un CSV que abre Excel y se puede cargar en Power BI."""
    f = _filtros()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(f"""SELECT g.fecha, c.nombre AS categoria, g.subcategoria, g.concepto, g.proveedor, p.ruc AS ruc_proveedor,
                           g.tipo_comprobante, g.numero_comprobante, g.monto, g.moneda, g.origen, g.por_verificar,
                           g.observacion, g.fuente
                    FROM gastos g JOIN categorias_gasto c ON c.id_categoria = g.id_categoria
                    LEFT JOIN catalogo_proveedores p ON p.id_proveedor = g.id_proveedor
                    WHERE {_where(f)} ORDER BY g.fecha, g.id_gasto;""", f)
    filas = cur.fetchall()
    cur.close()
    conn.close()
    salida = io.StringIO()
    salida.write('﻿')     # para que Excel lea bien las tildes
    escritor = csv.writer(salida)
    escritor.writerow(['Fecha', 'Categoría', 'Subcategoría', 'Concepto', 'Proveedor', 'RUC proveedor', 'Tipo comprobante',
                       'N° comprobante', 'Monto', 'Moneda', 'Origen', 'Por verificar', 'Observación', 'Fuente'])
    for r in filas:
        escritor.writerow([r['fecha'].isoformat(), r['categoria'], r['subcategoria'] or '', r['concepto'], r['proveedor'] or '',
                           r['ruc_proveedor'] or '', r['tipo_comprobante'] or '', r['numero_comprobante'] or '',
                           f"{float(r['monto']):.2f}", r['moneda'], r['origen'], 'Sí' if r['por_verificar'] else 'No',
                           r['observacion'] or '', r['fuente'] or ''])
    nombre = f"gastos_{f['desde']}_{f['hasta']}.csv"
    return Response(salida.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="{nombre}"'})
