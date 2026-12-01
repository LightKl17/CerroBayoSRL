"""
LIMPIEZA DE DATOS (ETL: Extraer → Transformar → Cargar)

  * Detecta valores parecidos escritos de distinta forma ("Mercado Huaraz" / "MERCADO HUARAZ SAC",
    "EPP Sayexa" / "EPPs Sayexa", "Arroz saco" / "arroz (saco)") y permite unificarlos.
  * "Estandarizar todo" aplica las mismas reglas de escritura que se usan al guardar.
"""
from difflib import SequenceMatcher
from flask import Blueprint, render_template, request, redirect, url_for, flash
from config import get_db_connection
from decoradores import login_required, requerir_permiso
from helpers import clave_texto, oracion, mayusculas, placa_estandar, nombre_persona

limpieza_bp = Blueprint('limpieza', __name__)


def _parecidos(filas, umbral=0.84):
    """Agrupa filas cuya 'clave' es igual o muy parecida. filas: [{'id', 'texto', 'clave', ...}]"""
    padres = list(range(len(filas)))

    def raiz(i):
        while padres[i] != i:
            padres[i] = padres[padres[i]]
            i = padres[i]
        return i
    for i in range(len(filas)):
        for j in range(i + 1, len(filas)):
            a, b = filas[i]['clave'] or '', filas[j]['clave'] or ''
            if not a or not b:
                continue
            parecido = a == b or (min(len(a), len(b)) >= 5 and (a in b or b in a)) \
                or SequenceMatcher(None, a, b).ratio() >= umbral
            if parecido:
                padres[raiz(i)] = raiz(j)
    grupos = {}
    for i, f in enumerate(filas):
        grupos.setdefault(raiz(i), []).append(f)
    return [sorted(g, key=lambda x: -x['usos']) for g in grupos.values() if len(g) > 1]


def _datos(cur):
    cur.execute("""
        SELECT p.id_proveedor AS id, p.razon_social AS texto, p.ruc, p.clave,
               (SELECT COUNT(*) FROM compras c WHERE c.id_proveedor = p.id_proveedor)
             + (SELECT COUNT(*) FROM gastos g WHERE g.id_proveedor = p.id_proveedor) AS usos
        FROM catalogo_proveedores p ORDER BY p.razon_social;""")
    proveedores = cur.fetchall()
    cur.execute("""
        SELECT i.id_item AS id, i.nombre_item AS texto, i.codigo_item AS ruc, COALESCE(i.clave, '') AS clave,
               i.stock_actual, i.unidad_medida,
               (SELECT COUNT(*) FROM compras c WHERE c.id_item = i.id_item)
             + (SELECT COUNT(*) FROM consumo_diario d WHERE d.id_item = i.id_item) AS usos
        FROM inventario i ORDER BY i.nombre_item;""")
    insumos = cur.fetchall()
    cur.execute("""
        SELECT s.id_subcategoria AS id, s.nombre AS texto, c.nombre AS ruc, s.clave, s.id_categoria,
               (SELECT COUNT(*) FROM gastos g WHERE g.id_subcategoria = s.id_subcategoria)
             + (SELECT COUNT(*) FROM compras k WHERE k.id_subcategoria = s.id_subcategoria) AS usos
        FROM subcategorias_gasto s JOIN categorias_gasto c ON c.id_categoria = s.id_categoria
        ORDER BY c.orden, s.nombre;""")
    subs = cur.fetchall()
    cur.execute("""
        SELECT MIN(id_gasto) AS id, concepto AS texto, '' AS ruc, COUNT(*) AS usos
        FROM gastos GROUP BY concepto ORDER BY concepto;""")
    conceptos = [dict(r, clave=clave_texto(r['texto'])) for r in cur.fetchall()]

    grupos_subs = []
    por_cat = {}
    for s in subs:
        por_cat.setdefault(s['id_categoria'], []).append(s)
    for lista in por_cat.values():
        grupos_subs += _parecidos(lista, 0.8)
    return {
        'proveedor': _parecidos(proveedores),
        'insumo': _parecidos(insumos),
        'subcategoria': grupos_subs,
        'concepto': _parecidos(conceptos, 0.9),
        'totales': {'proveedores': len(proveedores), 'insumos': len(insumos), 'subcategorias': len(subs),
                    'conceptos': len(conceptos)},
    }


def _pendientes_estandarizar(cur):
    """Cuenta textos que todavía no siguen las reglas (espacios dobles, mayúsculas, placas)."""
    revisiones = [
        ("Conceptos de gastos con espacios de más o en minúscula inicial",
         "SELECT COUNT(*) AS n FROM gastos WHERE concepto ~ '(^\\s|\\s$|\\s\\s)' OR concepto ~ '^[a-záéíóúñ]'"),
        ("Descripciones de compras con espacios de más o en minúscula inicial",
         "SELECT COUNT(*) AS n FROM compras WHERE descripcion ~ '(^\\s|\\s$|\\s\\s)' OR descripcion ~ '^[a-záéíóúñ]'"),
        ("Proveedores o clientes que no están en MAYÚSCULAS",
         "SELECT (SELECT COUNT(*) FROM catalogo_proveedores WHERE razon_social <> UPPER(razon_social))"
         " + (SELECT COUNT(*) FROM catalogo_clientes WHERE razon_social <> UPPER(razon_social)) AS n"),
        ("Placas en minúscula o con espacios",
         "SELECT (SELECT COUNT(*) FROM ventas WHERE placa <> UPPER(REPLACE(placa, ' ', '')))"
         " + (SELECT COUNT(*) FROM guias_remision WHERE placa <> UPPER(REPLACE(placa, ' ', ''))) AS n"),
        ("Insumos sin clave de comparación", "SELECT COUNT(*) AS n FROM inventario WHERE clave IS NULL"),
    ]
    salida = []
    for nombre, sql in revisiones:
        cur.execute(sql)
        salida.append({'nombre': nombre, 'n': cur.fetchone()['n'] or 0})
    return salida


@limpieza_bp.route('/limpieza')
@login_required
@requerir_permiso('limpieza', 'puede_ver')
def modulo_limpieza():
    conn = get_db_connection()
    cur = conn.cursor()
    datos = _datos(cur)
    pendientes = _pendientes_estandarizar(cur)
    cur.close()
    conn.close()
    return render_template('limpieza.html', datos=datos, pendientes=pendientes)


@limpieza_bp.route('/limpieza/unificar', methods=['POST'])
@login_required
@requerir_permiso('limpieza', 'puede_editar')
def unificar():
    tipo = request.form.get('tipo')
    destino = request.form.get('destino')
    origenes = [o for o in request.form.getlist('origen') if o and o != destino]
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if not destino or not origenes:
            raise ValueError('Elige cuál se queda y marca al menos otro para unir.')
        if tipo == 'proveedor':
            cur.execute("SELECT razon_social FROM catalogo_proveedores WHERE id_proveedor = %s;", (destino,))
            nombre = cur.fetchone()['razon_social']
            for o in origenes:
                cur.execute("SELECT ruc FROM catalogo_proveedores WHERE id_proveedor = %s;", (o,))
                ruc_o = (cur.fetchone() or {}).get('ruc')
                for tabla in ('compras', 'gastos', 'compras_documentos'):
                    cur.execute(f"UPDATE {tabla} SET id_proveedor = %s, proveedor = %s WHERE id_proveedor = %s;",
                                (destino, nombre, o))
                cur.execute("DELETE FROM catalogo_proveedores WHERE id_proveedor = %s;", (o,))
                if ruc_o:
                    cur.execute("UPDATE catalogo_proveedores SET ruc = COALESCE(ruc, %s) WHERE id_proveedor = %s;",
                                (ruc_o, destino))
            mensaje = f'Proveedores unidos en «{nombre}».'
        elif tipo == 'insumo':
            cur.execute("SELECT * FROM inventario WHERE id_item = %s FOR UPDATE;", (destino,))
            d = cur.fetchone()
            stock, valor = float(d['stock_actual']), float(d['stock_actual']) * float(d['costo_unitario'])
            for o in origenes:
                cur.execute("SELECT * FROM inventario WHERE id_item = %s FOR UPDATE;", (o,))
                x = cur.fetchone()
                stock += float(x['stock_actual'])
                valor += float(x['stock_actual']) * float(x['costo_unitario'])
                for tabla in ('compras', 'consumo_diario'):
                    cur.execute(f"UPDATE {tabla} SET id_item = %s WHERE id_item = %s;", (destino, o))
                cur.execute("DELETE FROM inventario WHERE id_item = %s;", (o,))
            cur.execute("UPDATE inventario SET stock_actual = %s, costo_unitario = %s WHERE id_item = %s;",
                        (round(stock, 2), round(valor / stock, 2) if stock > 0 else d['costo_unitario'], destino))
            mensaje = f'Insumos unidos en «{d["nombre_item"]}» (stock total {round(stock, 2)}).'
        elif tipo == 'subcategoria':
            cur.execute("SELECT nombre, id_categoria FROM subcategorias_gasto WHERE id_subcategoria = %s;", (destino,))
            d = cur.fetchone()
            for o in origenes:
                for tabla in ('gastos', 'compras'):
                    cur.execute(f"""UPDATE {tabla} SET id_subcategoria = %s, subcategoria = %s, id_categoria = %s
                                    WHERE id_subcategoria = %s;""", (destino, d['nombre'], d['id_categoria'], o))
                cur.execute("DELETE FROM subcategorias_gasto WHERE id_subcategoria = %s;", (o,))
            mensaje = f'Subcategorías unidas en «{d["nombre"]}».'
        elif tipo == 'concepto':
            cur.execute("SELECT concepto FROM gastos WHERE id_gasto = %s;", (destino,))
            texto = cur.fetchone()['concepto']
            cur.execute("""UPDATE gastos SET concepto = %s
                           WHERE concepto IN (SELECT concepto FROM gastos WHERE id_gasto = ANY(%s::int[]));""",
                        (texto, origenes))
            mensaje = f'{cur.rowcount} gasto(s) ahora dicen «{texto}».'
        else:
            raise ValueError('Tipo no válido.')
        conn.commit()
        flash(mensaje, 'success')
    except Exception as e:
        conn.rollback()
        flash(f'No se pudo unificar: {e}', 'danger')
    cur.close()
    conn.close()
    return redirect(url_for('limpieza.modulo_limpieza'))


@limpieza_bp.route('/limpieza/estandarizar', methods=['POST'])
@login_required
@requerir_permiso('limpieza', 'puede_editar')
def estandarizar():
    """Aplica a lo ya guardado las mismas reglas de escritura que se usan al registrar."""
    reglas = [
        ('gastos', 'id_gasto', 'concepto', oracion), ('gastos', 'id_gasto', 'observacion', oracion),
        ('compras', 'id_compra', 'descripcion', oracion), ('catalogo_proveedores', 'id_proveedor', 'razon_social', mayusculas),
        ('catalogo_clientes', 'id_cliente', 'razon_social', mayusculas), ('ventas', 'id_venta', 'cliente', mayusculas),
        ('ventas', 'id_venta', 'placa', placa_estandar), ('ventas', 'id_venta', 'chofer', nombre_persona),
        ('guias_remision', 'id_guia', 'placa', placa_estandar), ('guias_remision', 'id_guia', 'chofer', nombre_persona),
        ('viajes', 'id_viaje', 'responsable', nombre_persona), ('viajes', 'id_viaje', 'detalle', oracion),
        ('inventario', 'id_item', 'nombre_item', oracion), ('alimentacion', 'id_alimentacion', 'menu', oracion),
        ('empleados', 'id_empleado', 'nombres', nombre_persona), ('empleados', 'id_empleado', 'apellidos', nombre_persona),
        ('adelantos', 'id_adelanto', 'entregado_por', nombre_persona), ('voladuras', 'id_voladura', 'labor_zona', oracion),
    ]
    conn = get_db_connection()
    cur = conn.cursor()
    cambios = 0
    try:
        for tabla, pk, col, f in reglas:
            cur.execute(f"SELECT {pk} AS id, {col} AS v FROM {tabla} WHERE {col} IS NOT NULL;")
            for fila in cur.fetchall():
                nuevo = f(fila['v'])
                if nuevo and nuevo != fila['v']:
                    cur.execute(f"UPDATE {tabla} SET {col} = %s WHERE {pk} = %s;", (nuevo, fila['id']))
                    cambios += 1
        cur.execute("UPDATE inventario SET clave = fn_clave(nombre_item) WHERE clave IS DISTINCT FROM fn_clave(nombre_item);")
        cur.execute("UPDATE catalogo_clientes SET clave = fn_clave(razon_social, TRUE) WHERE clave IS DISTINCT FROM fn_clave(razon_social, TRUE);")
        cur.execute("""UPDATE gastos g SET proveedor = p.razon_social FROM catalogo_proveedores p
                       WHERE p.id_proveedor = g.id_proveedor AND g.proveedor IS DISTINCT FROM p.razon_social;""")
        cur.execute("""UPDATE compras c SET proveedor = p.razon_social FROM catalogo_proveedores p
                       WHERE p.id_proveedor = c.id_proveedor AND c.proveedor IS DISTINCT FROM p.razon_social;""")
        conn.commit()
        flash(f'Datos estandarizados: {cambios} texto(s) corregidos.', 'success')
    except Exception as e:
        conn.rollback()
        flash(f'No se pudo estandarizar: {e}', 'danger')
    cur.close()
    conn.close()
    return redirect(url_for('limpieza.modulo_limpieza'))

