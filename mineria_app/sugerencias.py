"""
Listas de sugerencias para los campos de texto: se puede elegir un valor que ya existe
o escribir uno nuevo. Ayuda a que todos escriban lo mismo igual (estandarización).
"""
from flask import Blueprint, jsonify, abort
from config import get_db_connection
from decoradores import login_required, tiene_permiso

sugerencias_bp = Blueprint('sugerencias', __name__)

# campo → (módulos con permiso de ver cualquiera de ellos, consulta que devuelve la columna "v")
CAMPOS = {
    'proveedor': (('gastos', 'compras'), "SELECT razon_social AS v FROM catalogo_proveedores"),
    'cliente': (('ventas', 'facturacion', 'guias_remision'), "SELECT razon_social AS v FROM catalogo_clientes"),
    'concepto': (('gastos',), "SELECT concepto AS v FROM gastos GROUP BY concepto ORDER BY COUNT(*) DESC, concepto LIMIT 400"),
    'descripcion_compra': (('compras',), "SELECT descripcion AS v FROM compras WHERE descripcion IS NOT NULL GROUP BY descripcion "
                                         "UNION SELECT nombre_item FROM inventario"),
    'subcategoria': (('gastos', 'compras'), "SELECT DISTINCT nombre AS v FROM subcategorias_gasto WHERE activo"),
    'planta': (('procesamiento',), "SELECT DISTINCT planta_concentradora AS v FROM procesamiento"),
    'punto': (('ventas', 'guias_remision'), "SELECT punto_partida AS v FROM ventas UNION SELECT punto_llegada FROM ventas "
                                           "UNION SELECT punto_partida FROM guias_remision UNION SELECT punto_llegada FROM guias_remision"),
    'placa': (('ventas', 'guias_remision'), "SELECT placa AS v FROM ventas UNION SELECT placa FROM guias_remision"),
    'chofer': (('ventas', 'guias_remision'), "SELECT chofer AS v FROM ventas UNION SELECT chofer FROM guias_remision"),
    'labor': (('voladuras',), "SELECT DISTINCT labor_zona AS v FROM voladuras"),
    'menu': (('alimentacion',), "SELECT menu AS v FROM alimentacion WHERE menu IS NOT NULL GROUP BY menu ORDER BY COUNT(*) DESC LIMIT 300"),
    'cargo': (('empleados',), "SELECT DISTINCT cargo AS v FROM empleados"),
    'destino': (('viajes',), "SELECT DISTINCT destino AS v FROM viajes UNION SELECT 'ECB' UNION SELECT 'Huaraz' UNION SELECT 'Lima'"),
    'responsable': (('viajes',), "SELECT DISTINCT responsable AS v FROM viajes UNION "
                                 "SELECT nombres || ' ' || apellidos FROM empleados WHERE estado = 'activo'"),
    'uso_combustible': (('combustibles',), "SELECT DISTINCT uso AS v FROM combustibles WHERE uso IS NOT NULL UNION SELECT nombre FROM maquinaria "
                                           "UNION SELECT u FROM (VALUES ('Cocina'), ('Camioneta'), ('Generador'), ('Motobomba'), "
                                           "('Compresora'), ('Scoop'), ('Volquete')) t(u)"),
    'vehiculo': (('viajes',), "SELECT DISTINCT vehiculo AS v FROM viajes"),
    'entregado_por': (('gastos',), "SELECT DISTINCT entregado_por AS v FROM adelantos"),
    'medio': (('gastos',), "SELECT DISTINCT medio AS v FROM adelantos UNION SELECT 'Efectivo' UNION SELECT 'Transferencia' "
                           "UNION SELECT 'Yape' UNION SELECT 'Depósito'"),
    'unidad': (('compras', 'inventario'), "SELECT DISTINCT unidad_medida AS v FROM inventario UNION SELECT unidad_medida FROM compras "
                                          "UNION SELECT u FROM (VALUES ('kg'), ('und'), ('saco'), ('gal'), ('litro'), ('caja'), "
                                          "('balón'), ('metro'), ('par'), ('paquete')) t(u)"),
    'insumo': (('inventario', 'compras', 'consumo_diario'), "SELECT nombre_item AS v FROM inventario"),
    'categoria_item': (('inventario',), "SELECT DISTINCT categoria AS v FROM inventario UNION SELECT nombre FROM categorias_gasto"),
    'descripcion_seguridad': (('seguridad',), "SELECT DISTINCT descripcion AS v FROM seguridad_incidentes"),
    'trabajo_mant': (('mantenimiento',), "SELECT DISTINCT descripcion AS v FROM mantenimiento"),
    'equipo': (('maquinaria',), "SELECT DISTINCT nombre AS v FROM maquinaria"),
    'observacion_consumo': (('consumo_diario',), "SELECT DISTINCT observacion AS v FROM consumo_diario"),
}


@sugerencias_bp.route('/api/sugerencias/<campo>')
@login_required
def sugerencias(campo):
    definicion = CAMPOS.get(campo)
    if not definicion:
        abort(404)
    modulos, sql = definicion
    if not any(tiene_permiso(m) for m in modulos):
        return jsonify([])
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(f"SELECT v FROM ({sql}) t WHERE v IS NOT NULL AND TRIM(v) <> '' LIMIT 500;")
    valores = sorted({r['v'].strip() for r in cur.fetchall()}, key=lambda x: x.lower())
    cur.close()
    conn.close()
    respuesta = jsonify(valores)
    respuesta.headers['Cache-Control'] = 'private, max-age=60'
    return respuesta
