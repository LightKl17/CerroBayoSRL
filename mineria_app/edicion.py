"""
EDITAR Y ELIMINAR en todos los módulos.

Cada módulo se describe en ENTIDADES: qué campos se pueden editar y qué reglas
hay que cumplir para que los datos no se descuadren (stock, ventas, guías,
facturas y gastos enlazados). Los permisos salen de la tabla permisos_modulo:
  - editar   → puede_editar
  - eliminar → puede_eliminar  (solo Gerente General y Subgerente)
"""
from datetime import date, time
import psycopg2
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, abort
from config import get_db_connection
from decoradores import login_required, tiene_permiso
from combustibles import validar_combustible, sincronizar_gasto_combustible, TIPOS_COMBUSTIBLE, UNIDADES
from helpers import (a_numero, sincronizar_costos_viaje, ruc_valido, obtener_cliente, obtener_proveedor, crear_gasto, nombre_proveedor,
                     obtener_subcategoria, sugerir_categoria, limpiar_texto, oracion, mayusculas, placa_estandar,
                     nombre_persona, solo_digitos, clave_texto, AREAS_CONSUMO, TIPOS_COMPROBANTE)

edicion_bp = Blueprint('edicion', __name__)

TURNOS = [('dia', 'Día'), ('noche', 'Noche')]
MINERALES = [(m, m) for m in ['Concentrado de Cobre', 'Concentrado de Oro / Plata', 'Concentrado Polimetálico',
                              'Concentrado de Plomo / Zinc', 'Mineral de Cobre', 'Mineral de Oro', 'Mineral Polimetálico']]

# Listas para los campos que se eligen de otra tabla (relaciones)
OPCIONES_SQL = {
    'zonas': "SELECT id_zona AS v, nombre AS t FROM zonas ORDER BY nombre",
    'empleados': "SELECT id_empleado AS v, nombres || ' ' || apellidos AS t FROM empleados ORDER BY apellidos",
    'maquinaria': "SELECT id_maquinaria AS v, codigo || ' - ' || nombre AS t FROM maquinaria ORDER BY codigo",
    'categorias': "SELECT id_categoria AS v, nombre AS t FROM categorias_gasto ORDER BY orden",
    'producciones': """SELECT pr.id_produccion AS v, TO_CHAR(pr.fecha, 'DD/MM/YYYY') || ' · ' || z.nombre || ' · ' ||
                              pr.turno || ' · ' || pr.toneladas_extraidas || ' TM' AS t
                       FROM produccion pr JOIN zonas z ON z.id_zona = pr.id_zona ORDER BY pr.fecha DESC""",
    'lotes': """SELECT id_procesamiento AS v, TO_CHAR(fecha, 'DD/MM/YYYY') || ' · ' || COALESCE(lote_origen, 'Lote') ||
                       ' · ' || planta_concentradora AS t FROM procesamiento ORDER BY fecha DESC""",
}


FORMATOS = {'oracion': oracion, 'mayus': mayusculas, 'placa': placa_estandar, 'persona': nombre_persona,
            'digitos': solo_digitos}


def C(col, etiqueta, tipo='text', requerido=True, opciones=None, ayuda=None, formato='oracion', sugerir=None):
    """Define un campo editable. tipo: text, textarea, number, int, date, time, select, fk.
    formato: cómo se estandariza el texto al guardar. sugerir: lista de sugerencias (ver /api/sugerencias)."""
    return {'col': col, 'etiqueta': etiqueta, 'tipo': tipo, 'requerido': requerido, 'opciones': opciones, 'ayuda': ayuda,
            'formato': formato, 'sugerir': sugerir}


# ---------------------------------------------------------------------
# REGLAS DE NEGOCIO (se ejecutan dentro de la misma transacción)
# ---------------------------------------------------------------------
def _ajustar_stock(cur, id_item, delta, que):
    """Suma (o resta) stock; nunca deja el inventario en negativo."""
    if not id_item or not delta:
        return
    cur.execute("SELECT nombre_item, stock_actual FROM inventario WHERE id_item = %s FOR UPDATE;", (id_item,))
    item = cur.fetchone()
    if item and float(item['stock_actual']) + delta < 0:
        raise ValueError(f"No se puede {que}: {item['nombre_item']} quedaría con stock negativo "
                         f"(hay {item['stock_actual']}). Probablemente ya se consumió.")
    cur.execute("UPDATE inventario SET stock_actual = stock_actual + %s WHERE id_item = %s;", (delta, id_item))


def _devolver_consumos(cur, columna, id_registro):
    """Antes de borrar una comida o voladura, devuelve al inventario lo que se había descontado."""
    cur.execute(f"SELECT id_item, cantidad FROM consumo_diario WHERE {columna} = %s;", (id_registro,))
    for c in cur.fetchall():
        _ajustar_stock(cur, c['id_item'], float(c['cantidad']), 'devolver el stock')


def _sincronizar_gasto(cur, columna, id_origen, fecha, monto, concepto, origen, subcategoria, proveedor=None, codigo='OPE'):
    """Mantiene al día la línea de Gastos que nació de una maquila o un mantenimiento."""
    cur.execute(f"SELECT id_gasto FROM gastos WHERE {columna} = %s;", (id_origen,))
    g = cur.fetchone()
    if g and monto > 0:
        id_prov = obtener_proveedor(cur, proveedor) if proveedor else None
        cur.execute("""UPDATE gastos SET fecha = %s, monto = %s, concepto = %s, proveedor = %s, id_proveedor = %s
                       WHERE id_gasto = %s;""", (fecha, monto, concepto[:200], proveedor, id_prov, g['id_gasto']))
    elif g:
        cur.execute("DELETE FROM gastos WHERE id_gasto = %s;", (g['id_gasto'],))
    elif monto > 0:
        crear_gasto(cur, fecha, codigo, concepto, monto, session.get('user_id'), subcategoria=subcategoria,
                    proveedor=proveedor, origen=origen, **{columna: id_origen})


def produccion_antes(cur, id_, d, actual):
    cur.execute("SELECT COALESCE(SUM(tm_procesadas), 0) AS t FROM procesamiento WHERE id_produccion = %s;", (id_,))
    procesado = float(cur.fetchone()['t'])
    if d['toneladas_extraidas'] <= 0:
        raise ValueError('Las toneladas deben ser mayores que cero.')
    if d['toneladas_extraidas'] < procesado:
        raise ValueError(f'Ya se procesaron {procesado} TM de esta producción; no puede quedar con menos.')


def procesamiento_antes(cur, id_, d, actual):
    if d['id_produccion']:
        cur.execute("""SELECT pr.toneladas_extraidas - COALESCE((SELECT SUM(p.tm_procesadas) FROM procesamiento p
                       WHERE p.id_produccion = pr.id_produccion AND p.id_procesamiento <> %s), 0) AS disp
                       FROM produccion pr WHERE pr.id_produccion = %s;""", (id_, d['id_produccion']))
        disp = float(cur.fetchone()['disp'])
        if d['tm_procesadas'] > disp:
            raise ValueError(f'De esa producción solo quedan {disp} TM por procesar.')
    cur.execute("SELECT COALESCE(SUM(toneladas), 0) AS t FROM ventas WHERE id_procesamiento = %s;", (id_,))
    vendido = float(cur.fetchone()['t'])
    if d['concentrado_kg'] / 1000 < vendido:
        raise ValueError(f'De este lote ya se vendieron {vendido} TM; el concentrado no puede ser menor.')


def procesamiento_despues(cur, id_, d, actual):
    _sincronizar_gasto(cur, 'id_procesamiento', id_, d['fecha'], d['costo_maquila'],
                       f"Maquila lote {d['lote_origen'] or id_}", 'maquila', 'Maquila', d['planta_concentradora'], codigo='PLANTA')


def ventas_antes(cur, id_, d, actual):
    if not ruc_valido(d['ruc_cliente']):
        raise ValueError('El RUC del cliente debe tener 11 dígitos (empieza en 10 o 20).')
    if d['toneladas'] <= 0 or d['precio_tm'] <= 0:
        raise ValueError('Las toneladas y el precio deben ser mayores que cero.')
    if d['id_procesamiento']:
        cur.execute("""SELECT p.concentrado_kg / 1000.0 - COALESCE((SELECT SUM(v.toneladas) FROM ventas v
                       WHERE v.id_procesamiento = p.id_procesamiento AND v.id_venta <> %s), 0) AS disp
                       FROM procesamiento p WHERE p.id_procesamiento = %s;""", (id_, d['id_procesamiento']))
        disp = round(float(cur.fetchone()['disp']), 2)
        if d['toneladas'] > disp:
            raise ValueError(f'De ese lote solo hay {disp} TM de concentrado disponibles.')
    d['total'] = round(d['toneladas'] * d['precio_tm'], 2)
    d['cliente'] = mayusculas(d['cliente'])
    d['id_cliente'] = obtener_cliente(cur, d['cliente'], d['ruc_cliente'])
    cambia_doc = (float(actual['toneladas']) != d['toneladas'] or actual['cliente'] != d['cliente']
                  or (actual['ruc_cliente'] or '') != d['ruc_cliente'])
    cur.execute("SELECT numero_guia FROM guias_remision WHERE id_venta = %s;", (id_,))
    guia = cur.fetchone()
    if guia and cambia_doc:
        raise ValueError(f"Esta venta ya tiene la guía {guia['numero_guia']}: para cambiar cliente, RUC o toneladas, "
                         f"elimina primero la guía.")
    cur.execute("SELECT numero_factura FROM facturacion WHERE id_venta = %s;", (id_,))
    fac = cur.fetchone()
    if fac and (cambia_doc or float(actual['total']) != d['total']):
        raise ValueError(f"Esta venta ya tiene la factura {fac['numero_factura']}: para cambiar cliente, RUC, "
                         f"toneladas o precio, elimina primero la factura.")


def ventas_eliminar(cur, id_, actual):
    cur.execute("""SELECT (SELECT numero_guia FROM guias_remision WHERE id_venta = %(v)s) AS g,
                          (SELECT numero_factura FROM facturacion WHERE id_venta = %(v)s) AS f;""", {'v': id_})
    r = cur.fetchone()
    if r['g'] or r['f']:
        raise ValueError('Esta venta tiene guía o factura. Elimínalas primero (en sus módulos) y luego la venta.')


def guias_eliminar(cur, id_, actual):
    if actual.get('id_venta'):
        cur.execute("UPDATE ventas SET guia_remision = NULL WHERE id_venta = %s;", (actual['id_venta'],))


def compras_antes(cur, id_, d, actual):
    if d['ruc'] and not ruc_valido(d['ruc']):
        raise ValueError('El RUC del proveedor debe tener 11 dígitos.')
    if d['cantidad'] <= 0 or d['precio_unitario'] < 0:
        raise ValueError('Revisa la cantidad y el precio.')
    d['total'] = round(d['cantidad'] * d['precio_unitario'], 2)
    d['id_proveedor'] = obtener_proveedor(cur, d['proveedor'], d['ruc'])
    d['proveedor'] = nombre_proveedor(cur, d['id_proveedor'])
    cur.execute("SELECT nombre FROM categorias_gasto WHERE id_categoria = %s;", (d['id_categoria'],))
    d['categoria'] = cur.fetchone()['nombre']
    d['id_subcategoria'], d['subcategoria'] = obtener_subcategoria(cur, d['id_categoria'], d['subcategoria'], d.get('descripcion'))
    _ajustar_stock(cur, actual['id_item'], d['cantidad'] - float(actual['cantidad']), 'cambiar la cantidad')


def compras_despues(cur, id_, d, actual):
    cur.execute("""UPDATE gastos SET fecha = %s, id_categoria = %s, subcategoria = %s, concepto = %s, monto = %s,
                   proveedor = %s, id_proveedor = %s, tipo_comprobante = %s, numero_comprobante = %s,
                   id_subcategoria = %s
                   WHERE id_compra = %s;""",
                (d['fecha'], d['id_categoria'], d['subcategoria'], (d['descripcion'] or 'Compra')[:200], d['total'],
                 d['proveedor'], d['id_proveedor'], d['tipo_comprobante'], d['numero_comprobante'],
                 d['id_subcategoria'], id_))
    if actual.get('id_documento'):
        cur.execute("""UPDATE compras_documentos SET fecha = %s, proveedor = %s, id_proveedor = %s, ruc = %s,
                       tipo_comprobante = %s, numero_comprobante = %s WHERE id_documento = %s;""",
                    (d['fecha'], d['proveedor'], d['id_proveedor'], d['ruc'], d['tipo_comprobante'],
                     d['numero_comprobante'], actual['id_documento']))
        cur.execute("""UPDATE compras SET fecha = %s, proveedor = %s, id_proveedor = %s, ruc = %s,
                       tipo_comprobante = %s, numero_comprobante = %s WHERE id_documento = %s AND id_compra <> %s;""",
                    (d['fecha'], d['proveedor'], d['id_proveedor'], d['ruc'], d['tipo_comprobante'],
                     d['numero_comprobante'], actual['id_documento'], id_))


def compras_eliminar(cur, id_, actual):
    _ajustar_stock(cur, actual['id_item'], -float(actual['cantidad']), 'eliminar la compra')


def compras_despues_eliminar(cur, id_, actual):
    # Si el comprobante se quedó sin líneas, se borra también
    if actual.get('id_documento'):
        cur.execute("""DELETE FROM compras_documentos d WHERE d.id_documento = %s
                       AND NOT EXISTS (SELECT 1 FROM compras c WHERE c.id_documento = d.id_documento);""",
                    (actual['id_documento'],))


def consumo_antes(cur, id_, d, actual):
    if d['cantidad'] <= 0:
        raise ValueError('La cantidad debe ser mayor que cero.')
    _ajustar_stock(cur, actual['id_item'], float(actual['cantidad']) - d['cantidad'], 'aumentar el consumo')


def consumo_eliminar(cur, id_, actual):
    _ajustar_stock(cur, actual['id_item'], float(actual['cantidad']), 'devolver el stock')


def voladuras_antes(cur, id_, d, actual):
    if d['taladros_disparados'] > d['taladros_perforados']:
        raise ValueError('No pueden dispararse más taladros de los perforados.')


def mantenimiento_antes(cur, id_, d, actual):
    cur.execute("SELECT codigo, nombre FROM maquinaria WHERE id_maquinaria = %s;", (d['id_maquinaria'],))
    m = cur.fetchone()
    d['equipo'] = f"{m['codigo']} - {m['nombre']}"


def mantenimiento_despues(cur, id_, d, actual):
    _sincronizar_gasto(cur, 'id_mantenimiento', id_, d['fecha'], d['costo'],
                       f"Mantenimiento {d['tipo_mantenimiento']}: {d['equipo']}", 'mantenimiento',
                       sugerir_categoria(f"reparacion {d['equipo']}")[1] or 'Mecánico', codigo='MANT')
    cur.execute("""UPDATE maquinaria SET fecha_ultimo_mantenimiento =
                   (SELECT MAX(fecha) FROM mantenimiento WHERE id_maquinaria = %(m)s) WHERE id_maquinaria = %(m)s;""",
                {'m': d['id_maquinaria']})


def asistencia_antes(cur, id_, d, actual):
    if not d['hora_salida']:
        d['horas_trabajadas'] = None
    elif d['turno'] != 'noche' and d['hora_salida'] < d['hora_entrada']:
        raise ValueError('En el turno de día la salida no puede ser antes de la entrada.')


def empleados_eliminar(cur, id_, actual):
    cur.execute("""SELECT (SELECT COUNT(*) FROM usuarios WHERE id_empleado = %(e)s)
                        + (SELECT COUNT(*) FROM asistencia WHERE id_empleado = %(e)s)
                        + (SELECT COUNT(*) FROM detalle_planilla WHERE id_empleado = %(e)s) AS n;""", {'e': id_})
    if cur.fetchone()['n']:
        raise ValueError('Este empleado tiene usuario, asistencias o boletas. Para no perder ese historial, '
                         'edítalo y ponlo como "inactivo" en vez de eliminarlo.')


def inventario_antes(cur, id_, d, actual):
    if d['stock_actual'] < 0:
        raise ValueError('El stock no puede ser negativo.')
    d['clave'] = clave_texto(d['nombre_item'])
    cur.execute("SELECT codigo_item FROM inventario WHERE clave = %s AND id_item <> %s;", (d['clave'], id_))
    otro = cur.fetchone()
    if otro:
        raise ValueError(f"Ya existe otro insumo con ese nombre ({otro['codigo_item']}). Úsalo o únelos en Limpieza de datos.")


# ---------------------------------------------------------------------
# DEFINICIÓN DE CADA MÓDULO
# ---------------------------------------------------------------------
ENTIDADES = {
    'produccion': dict(modulo='produccion', tabla='produccion', pk='id_produccion', nombre='reporte de producción',
                       volver='modulo_produccion', antes=produccion_antes, campos=[
        C('fecha', 'Fecha', 'date'), C('id_zona', 'Zona', 'fk', opciones='zonas'),
        C('turno', 'Turno', 'select', opciones=TURNOS), C('toneladas_extraidas', 'Toneladas extraídas', 'number')]),
    'procesamiento': dict(modulo='procesamiento', tabla='procesamiento', pk='id_procesamiento', nombre='lote procesado',
                          volver='modulo_procesamiento', antes=procesamiento_antes, despues=procesamiento_despues, campos=[
        C('fecha', 'Fecha', 'date'), C('id_produccion', 'Producción de origen', 'fk', requerido=False, opciones='producciones'),
        C('planta_concentradora', 'Planta concentradora', sugerir='planta'), C('lote_origen', 'Nombre del lote', requerido=False),
        C('tm_procesadas', 'TM procesadas', 'number'), C('concentrado_kg', 'Concentrado (kg)', 'number'),
        C('costo_maquila', 'Costo de maquila (S/)', 'number', ayuda='Se actualiza también en Gastos.')]),
    'planta_procesamiento': dict(modulo='planta_procesamiento', tabla='planta_procesamiento', pk='id_planta',
                                 nombre='reporte de planta', volver='modulo_planta_procesamiento', campos=[
        C('fecha', 'Fecha', 'date'), C('id_procesamiento', 'Lote', 'fk', requerido=False, opciones='lotes'),
        C('toneladas_procesadas', 'Toneladas tratadas', 'number'),
        C('ley_cobre', 'Ley Cu (%)', 'number', requerido=False), C('ley_oro', 'Ley Au (g/t)', 'number', requerido=False),
        C('ley_plata', 'Ley Ag (oz/t)', 'number', requerido=False), C('ley_zinc', 'Ley Zn (%)', 'number', requerido=False),
        C('concentrado_producido', 'Concentrado producido (TM)', 'number')]),
    'ventas': dict(modulo='ventas', tabla='ventas', pk='id_venta', nombre='venta', volver='modulo_ventas',
                   antes=ventas_antes, eliminar=ventas_eliminar, extra=['total', 'id_cliente'], campos=[
        C('fecha', 'Fecha de venta', 'date'), C('id_procesamiento', 'Lote procesado', 'fk', requerido=False, opciones='lotes',
          ayuda='Para ventas antiguas, elige aquí el lote del que salió el mineral.'),
        C('cliente', 'Cliente', formato='mayus', sugerir='cliente'), C('ruc_cliente', 'RUC del cliente', formato='digitos'), C('mineral', 'Mineral', 'select', opciones=MINERALES),
        C('toneladas', 'Toneladas (TM)', 'number'), C('precio_tm', 'Precio por TM (S/)', 'number'),
        C('fecha_transporte', 'Fecha de transporte', 'date', requerido=False),
        C('punto_partida', 'Punto de partida', requerido=False, sugerir='punto'),
        C('punto_llegada', 'Punto de llegada', requerido=False, sugerir='punto'),
        C('placa', 'Placa', requerido=False, formato='placa', sugerir='placa'),
        C('chofer', 'Chofer', requerido=False, formato='persona', sugerir='chofer')]),
    'guias_remision': dict(modulo='guias_remision', tabla='guias_remision', pk='id_guia', nombre='guía de remisión',
                           volver='modulo_guias_remision', eliminar=guias_eliminar, campos=[
        C('numero_guia', 'N° de guía', formato='mayus'), C('fecha_traslado', 'Fecha de traslado', 'date'),
        C('motivo_traslado', 'Motivo', 'select', requerido=False, opciones=[(m, m) for m in
          ['Venta', 'Traslado a planta', 'Traslado entre almacenes', 'Otros']]),
        C('punto_partida', 'Punto de partida', sugerir='punto'), C('punto_llegada', 'Punto de llegada', sugerir='punto'),
        C('placa', 'Placa', requerido=False, formato='placa', sugerir='placa'),
        C('chofer', 'Chofer', requerido=False, formato='persona', sugerir='chofer')]),
    'facturacion': dict(modulo='facturacion', tabla='facturacion', pk='id_factura', nombre='factura',
                        volver='modulo_facturacion', campos=[
        C('numero_factura', 'N° de factura', formato='mayus'), C('fecha', 'Fecha', 'date')]),
    'compras': dict(modulo='compras', tabla='compras', pk='id_compra', nombre='compra', volver='modulo_compras',
                    antes=compras_antes, despues=compras_despues, eliminar=compras_eliminar,
                    despues_eliminar=compras_despues_eliminar,
                    extra=['total', 'id_proveedor', 'categoria', 'id_subcategoria'], campos=[
        C('fecha', 'Fecha', 'date'), C('id_categoria', 'Categoría', 'fk', opciones='categorias'),
        C('subcategoria', 'Subcategoría', requerido=False, sugerir='subcategoria'),
        C('proveedor', 'Proveedor', formato='mayus', sugerir='proveedor'),
        C('ruc', 'RUC del proveedor', requerido=False, formato='digitos'),
        C('descripcion', 'Descripción', sugerir='descripcion_compra'),
        C('cantidad', 'Cantidad', 'number', ayuda='El inventario se ajusta solo con la diferencia.'),
        C('precio_unitario', 'Precio unitario (S/)', 'number'),
        C('tipo_comprobante', 'Comprobante', 'select', requerido=False, opciones=[(t, t) for t in TIPOS_COMPROBANTE]),
        C('numero_comprobante', 'N° de comprobante', requerido=False, formato='mayus')]),
    'inventario': dict(modulo='inventario', tabla='inventario', pk='id_item', nombre='ítem de inventario',
                       volver='modulo_inventario', antes=inventario_antes, extra=['clave'], campos=[
        C('nombre_item', 'Nombre', sugerir='insumo'), C('categoria', 'Categoría', requerido=False, sugerir='categoria_item'),
        C('unidad_medida', 'Unidad', formato='libre', sugerir='unidad'),
        C('stock_actual', 'Stock actual', 'number', ayuda='Úsalo solo para corregir un conteo físico.'),
        C('costo_unitario', 'Costo unitario (S/)', 'number'), C('stock_minimo', 'Stock mínimo', 'number')]),
    'consumo_diario': dict(modulo='consumo_diario', tabla='consumo_diario', pk='id_consumo', nombre='consumo',
                           volver='control.modulo_consumo', antes=consumo_antes, eliminar=consumo_eliminar, campos=[
        C('fecha', 'Fecha', 'date'), C('area', 'Área', 'select', opciones=AREAS_CONSUMO),
        C('cantidad', 'Cantidad usada', 'number', ayuda='El inventario se ajusta solo con la diferencia.'),
        C('observacion', 'Observación', requerido=False)]),
    'alimentacion': dict(modulo='alimentacion', tabla='alimentacion', pk='id_alimentacion', nombre='registro de comedor',
                         volver='modulo_alimentacion',
                         eliminar=lambda cur, id_, a: _devolver_consumos(cur, 'id_alimentacion', id_), campos=[
        C('fecha', 'Fecha', 'date'), C('tipo_comida', 'Comida', 'select',
          opciones=[('desayuno', 'Desayuno'), ('almuerzo', 'Almuerzo'), ('cena', 'Cena')]),
        C('cantidad_personas', 'Personas', 'int'), C('menu', 'Menú', requerido=False, sugerir='menu'),
        C('costo', 'Costo (S/)', 'number'), C('id_responsable', 'Responsable', 'fk', requerido=False, opciones='empleados')]),
    'voladuras': dict(modulo='voladuras', tabla='voladuras', pk='id_voladura', nombre='voladura', volver='modulo_voladuras',
                      antes=voladuras_antes,
                      eliminar=lambda cur, id_, a: _devolver_consumos(cur, 'id_voladura', id_), campos=[
        C('fecha', 'Fecha', 'date'), C('id_zona', 'Zona', 'fk', opciones='zonas'), C('labor_zona', 'Labor', sugerir='labor'),
        C('taladros_perforados', 'Taladros perforados', 'int'), C('taladros_disparados', 'Taladros disparados', 'int'),
        C('tonelaje_estimado', 'Tonelaje roto (TM)', 'number')]),
    'maquinaria': dict(modulo='maquinaria', tabla='maquinaria', pk='id_maquinaria', nombre='equipo',
                       volver='modulo_maquinaria', campos=[
        C('codigo', 'Código', formato='mayus'), C('nombre', 'Nombre', sugerir='equipo'),
        C('tipo', 'Tipo', 'select', opciones=[('pesada', 'Línea pesada'), ('perforacion', 'Perforación'),
                                              ('transporte', 'Transporte / Dumper'), ('auxiliar', 'Auxiliar / Compresora')]),
        C('horometro_actual', 'Horómetro (h)', 'number'),
        C('estado', 'Estado', 'select', opciones=[('operativo', 'Operativo'), ('mantenimiento', 'En mantenimiento'),
                                                  ('inoperativo', 'Inoperativo')]),
        C('fecha_ultimo_mantenimiento', 'Último mantenimiento', 'date', requerido=False)]),
    'mantenimiento': dict(modulo='mantenimiento', tabla='mantenimiento', pk='id_mantenimiento', nombre='mantenimiento',
                          volver='modulo_mantenimiento', antes=mantenimiento_antes, despues=mantenimiento_despues,
                          extra=['equipo'], campos=[
        C('id_maquinaria', 'Equipo', 'fk', opciones='maquinaria'), C('fecha', 'Fecha', 'date'),
        C('tipo_mantenimiento', 'Tipo', 'select', opciones=[('preventivo', 'Preventivo'), ('correctivo', 'Correctivo')]),
        C('descripcion', 'Trabajo realizado', sugerir='trabajo_mant'), C('costo', 'Costo (S/)', 'number', ayuda='Se actualiza también en Gastos.'),
        C('horometro', 'Horómetro (h)', 'number', requerido=False)]),
    'asistencia': dict(modulo='asistencia', tabla='asistencia', pk='id_asistencia', nombre='asistencia',
                       volver='modulo_asistencia', antes=asistencia_antes, extra=['horas_trabajadas'], campos=[
        C('fecha', 'Fecha', 'date'), C('turno', 'Turno', 'select', opciones=TURNOS),
        C('hora_entrada', 'Hora de entrada', 'time'), C('hora_salida', 'Hora de salida', 'time', requerido=False)]),
    'empleados': dict(modulo='empleados', tabla='empleados', pk='id_empleado', nombre='empleado',
                      volver='modulo_empleados', eliminar=empleados_eliminar, campos=[]),
    'planillas': dict(modulo='planilla', tabla='planillas', pk='id_planilla', nombre='planilla',
                      volver='modulo_planilla', campos=[]),
    'seguridad': dict(modulo='seguridad', tabla='seguridad_incidentes', pk='id_incidente', nombre='reporte de seguridad',
                      volver='modulo_seguridad', campos=[
        C('fecha', 'Fecha', 'date'),
        C('tipo', 'Tipo', 'select', opciones=[('incidente', 'Incidente'), ('accidente', 'Accidente'),
                                              ('inspeccion', 'Inspección de rutina')]),
        C('id_zona', 'Zona', 'fk', opciones='zonas'), C('descripcion', 'Descripción', sugerir='descripcion_seguridad'),
        C('id_empleado', 'Persona involucrada', 'fk', requerido=False, opciones='empleados'),
        C('id_maquinaria', 'Equipo involucrado', 'fk', requerido=False, opciones='maquinaria'),
        C('nivel_riesgo', 'Nivel de riesgo', 'select', opciones=[('bajo', 'Bajo'), ('medio', 'Medio'), ('alto', 'Alto')])]),
    'viajes': dict(modulo='viajes', tabla='viajes', pk='id_viaje', nombre='viaje', volver='control.modulo_viajes',
                   despues=lambda cur, id_, d, actual: sincronizar_costos_viaje(cur, id_, session.get('user_id')), campos=[
        C('fecha', 'Fecha', 'date'), C('responsable', 'Responsable', formato='persona', sugerir='responsable'),
        C('id_empleado', 'Empleado', 'fk', requerido=False, opciones='empleados'),
        C('destino', 'Destino', sugerir='destino'), C('detalle', 'Qué llevó / motivo', 'textarea', requerido=False),
        C('vehiculo', 'Vehículo', requerido=False, sugerir='vehiculo'),
        dict(C('alquiler_camioneta', 'Alquiler de camioneta (S/)', 'number', requerido=False, ayuda='Va a Gastos → Alquileres / Camionetas.'), cero=True),
        dict(C('combustible', 'Combustible de la camioneta (S/)', 'number', requerido=False, ayuda='Va a Gastos → Gasolina.'), cero=True),
        dict(C('otros_costos', 'Pasajes y otros costos (S/)', 'number', requerido=False, ayuda='Va a Gastos → Operaciones / Pasajes y movilidad.'), cero=True)]),
    'combustibles': dict(modulo='combustibles', tabla='combustibles', pk='id_combustible', nombre='registro de combustible',
                         volver='combustibles.modulo_combustibles', extra=['total'],
                         antes=lambda cur, id_, d, actual: validar_combustible(d),
                         despues=lambda cur, id_, d, actual: sincronizar_gasto_combustible(cur, id_, session.get('user_id')), campos=[
        C('fecha', 'Fecha', 'date'), C('tipo', 'Tipo', 'select', opciones=[(t, t) for t in TIPOS_COMBUSTIBLE]),
        C('cantidad', 'Cantidad', 'number'), C('unidad', 'Unidad', 'select', opciones=[(u, u) for u in UNIDADES]),
        C('precio_unitario', 'Precio por unidad (S/)', 'number', ayuda='El total se calcula solo y se actualiza en Gastos.'),
        C('uso', 'Para qué / equipo', requerido=False, sugerir='uso_combustible'),
        C('id_maquinaria', 'Máquina', 'fk', requerido=False, opciones='maquinaria'),
        C('proveedor', 'Proveedor (grifo)', requerido=False, formato='mayus', sugerir='proveedor'),
        C('tipo_comprobante', 'Comprobante', 'select', requerido=False, opciones=[(t, t) for t in TIPOS_COMPROBANTE]),
        C('numero_comprobante', 'N° de comprobante', requerido=False, formato='mayus'),
        C('responsable', 'Responsable', requerido=False, formato='persona', sugerir='responsable'),
        C('observacion', 'Observación', 'textarea', requerido=False)]),
    'adelantos': dict(modulo='gastos', tabla='adelantos', pk='id_adelanto', nombre='adelanto',
                      volver='control.modulo_gastos', campos=[
        C('fecha', 'Fecha', 'date'), C('entregado_por', 'Entregado por', formato='persona', sugerir='entregado_por'),
        C('destino', 'Destino', formato='mayus'),
        C('monto', 'Monto', 'number'), C('moneda', 'Moneda', 'select', opciones=[('PEN', 'Soles (S/)'), ('USD', 'Dólares (US$)')]),
        C('medio', 'Medio', requerido=False, sugerir='medio'), C('observacion', 'Observación', requerido=False)]),
    'respaldos': dict(modulo='gastos', tabla='respaldos', pk='id_respaldo', nombre='foto', volver='control.modulo_gastos',
                      campos=[]),
    'respaldos_viajes': dict(modulo='viajes', tabla='respaldos', pk='id_respaldo', nombre='foto',
                             volver='control.modulo_viajes', campos=[]),
}


# ---------------------------------------------------------------------
# RUTAS
# ---------------------------------------------------------------------
def _entidad(nombre, accion):
    ent = ENTIDADES.get(nombre)
    if not ent:
        abort(404)
    if not tiene_permiso(ent['modulo'], accion):
        flash(f"No tienes privilegios ({accion}) para el módulo: {ent['modulo']}.", 'danger')
        return ent, False
    return ent, True


def _leer_valor(campo):
    crudo = (request.form.get(campo['col']) or '').strip()
    if crudo == '':
        if campo['requerido']:
            raise ValueError(f"Completa el campo «{campo['etiqueta']}».")
        return 0.0 if campo['tipo'] == 'number' and (campo['col'].startswith('ley_') or campo.get('cero')) else None
    if campo['tipo'] == 'number':
        valor = a_numero(crudo, None)
        if valor is None:
            raise ValueError(f"«{campo['etiqueta']}» debe ser un número.")
        if valor < 0:
            raise ValueError(f"«{campo['etiqueta']}» no puede ser negativo.")
        return valor
    if campo['tipo'] in ('int', 'fk'):
        try:
            valor = int(crudo)
        except ValueError:
            raise ValueError(f"«{campo['etiqueta']}» no es válido.")
        if valor < 0:
            raise ValueError(f"«{campo['etiqueta']}» no puede ser negativo.")
        return valor
    if campo['tipo'] == 'date':
        try:
            return date.fromisoformat(crudo).isoformat()
        except ValueError:
            raise ValueError(f"«{campo['etiqueta']}» no es una fecha válida.")
    if campo['tipo'] == 'time':
        try:
            return time.fromisoformat(crudo).strftime('%H:%M')
        except ValueError:
            raise ValueError(f"«{campo['etiqueta']}» no es una hora válida.")
    if campo['tipo'] == 'select' and crudo not in [str(v) for v, _ in campo['opciones']]:
        raise ValueError(f"Elige una opción válida en «{campo['etiqueta']}».")
    if campo['tipo'] in ('text', 'textarea'):
        return FORMATOS.get(campo['formato'], limpiar_texto)(crudo)
    return crudo


def _volver(ent):
    destino = request.form.get('volver') or request.args.get('volver')
    if destino and destino.startswith('/') and not destino.startswith('//'):
        return redirect(destino)
    return redirect(url_for(ent['volver']))


@edicion_bp.route('/editar/<entidad>/<int:id_>', methods=['GET', 'POST'])
@login_required
def editar(entidad, id_):
    ent, ok = _entidad(entidad, 'puede_editar')
    if not ok:
        return redirect(url_for('dashboard'))
    if not ent['campos']:
        abort(404)
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM {ent['tabla']} WHERE {ent['pk']} = %s;", (id_,))
    actual = cur.fetchone()
    if not actual:
        cur.close()
        conn.close()
        flash(f"Ese {ent['nombre']} ya no existe.", 'danger')
        return redirect(url_for(ent['volver']))

    if request.method == 'POST':
        try:
            datos = {c['col']: _leer_valor(c) for c in ent['campos']}
            if ent.get('antes'):
                ent['antes'](cur, id_, datos, actual)
            columnas = [c['col'] for c in ent['campos']] + [x for x in ent.get('extra', []) if x in datos]
            sets = ', '.join(f"{col} = %({col})s" for col in columnas)
            cur.execute(f"UPDATE {ent['tabla']} SET {sets} WHERE {ent['pk']} = %(pk_)s;", {**datos, 'pk_': id_})
            if ent.get('despues'):
                ent['despues'](cur, id_, datos, actual)
            conn.commit()
            flash(f"{ent['nombre'].capitalize()} #{id_} actualizado.", 'success')
            cur.close()
            conn.close()
            return _volver(ent)
        except psycopg2.Error as e:
            conn.rollback()
            flash(f"No se pudo guardar: {e.diag.message_primary or e}", 'danger')
        except Exception as e:
            conn.rollback()
            flash(f'No se pudo guardar: {e}', 'danger')
        valores = {c['col']: request.form.get(c['col'], '') for c in ent['campos']}
    else:
        valores = {}
        for c in ent['campos']:
            v = actual.get(c['col'])
            if v is None:
                valores[c['col']] = ''
            elif c['tipo'] == 'time':
                valores[c['col']] = v.strftime('%H:%M')
            elif c['tipo'] == 'number':
                valores[c['col']] = f"{float(v):g}"
            else:
                valores[c['col']] = str(v)

    opciones = {}
    for c in ent['campos']:
        if c['tipo'] == 'fk':
            cur.execute(OPCIONES_SQL[c['opciones']])
            opciones[c['col']] = [(str(r['v']), r['t']) for r in cur.fetchall()]
        elif c['tipo'] == 'select':
            opciones[c['col']] = [(str(v), t) for v, t in c['opciones']]
    cur.close()
    conn.close()
    return render_template('editar.html', ent=ent, entidad=entidad, id_=id_, valores=valores, opciones=opciones,
                           volver=request.args.get('volver') or request.form.get('volver') or url_for(ent['volver']))


@edicion_bp.route('/eliminar/<entidad>/<int:id_>', methods=['POST'])
@login_required
def eliminar(entidad, id_):
    ent, ok = _entidad(entidad, 'puede_eliminar')
    if not ok:
        return redirect(url_for('dashboard'))
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(f"SELECT * FROM {ent['tabla']} WHERE {ent['pk']} = %s FOR UPDATE;", (id_,))
        actual = cur.fetchone()
        if not actual:
            raise ValueError(f"Ese {ent['nombre']} ya no existe.")
        if ent.get('eliminar'):
            ent['eliminar'](cur, id_, actual)
        cur.execute(f"DELETE FROM {ent['tabla']} WHERE {ent['pk']} = %s;", (id_,))
        if ent.get('despues_eliminar'):
            ent['despues_eliminar'](cur, id_, actual)
        conn.commit()
        flash(f"{ent['nombre'].capitalize()} #{id_} eliminado.", 'success')
    except psycopg2.errors.ForeignKeyViolation as e:
        conn.rollback()
        tabla = (e.diag.table_name or 'otro módulo').replace('_', ' ')
        flash(f"No se puede eliminar este {ent['nombre']}: otros registros dependen de él ({tabla}). "
              f"Elimina o corrige primero esos registros.", 'danger')
    except Exception as e:
        conn.rollback()
        flash(f'No se pudo eliminar: {e}', 'danger')
    cur.close()
    conn.close()
    return _volver(ent)
