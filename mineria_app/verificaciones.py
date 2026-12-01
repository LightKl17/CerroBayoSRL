"""
Verificaciones de integridad del sistema.
Cada verificación cuenta los registros con problema: 0 = correcto.
  nivel 'error' → dato incoherente que hay que corregir
  nivel 'aviso' → algo pendiente o incompleto (no rompe nada)
El mismo listado genera verificacion_bd.sql para correrlo directamente en Neon.
"""

VERIFICACIONES = [
    # ---------------------------------------------------------- relaciones
    ('Relaciones', 'error', 'Tablas sin ninguna relación (ni FK entrante ni saliente)', """
        SELECT COUNT(*) FROM pg_class t JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE n.nspname = 'public' AND t.relkind = 'r'
          AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.contype = 'f'
                          AND (k.conrelid = t.oid OR k.confrelid = t.oid))"""),
    ('Relaciones', 'error', 'Usuarios sin empleado', """
        SELECT COUNT(*) FROM usuarios u WHERE NOT EXISTS (SELECT 1 FROM empleados e WHERE e.id_empleado = u.id_empleado)"""),
    ('Relaciones', 'error', 'Usuarios del sistema cuyo empleado no tiene rol', """
        SELECT COUNT(*) FROM usuarios u JOIN empleados e ON e.id_empleado = u.id_empleado WHERE e.id_rol IS NULL"""),

    # ---------------------------------------------------------- operaciones
    ('Operaciones', 'aviso', 'Lotes de procesamiento sin producción de origen (registros antiguos)',
     "SELECT COUNT(*) FROM procesamiento WHERE id_produccion IS NULL"),
    ('Operaciones', 'error', 'Producciones con más toneladas procesadas que extraídas', """
        SELECT COUNT(*) FROM produccion pr
        WHERE (SELECT COALESCE(SUM(p.tm_procesadas), 0) FROM procesamiento p WHERE p.id_produccion = pr.id_produccion)
              > pr.toneladas_extraidas"""),
    ('Operaciones', 'aviso', 'Reportes de planta sin lote', "SELECT COUNT(*) FROM planta_procesamiento WHERE id_procesamiento IS NULL"),
    ('Operaciones', 'aviso', 'Voladuras sin zona (registros antiguos)', "SELECT COUNT(*) FROM voladuras WHERE id_zona IS NULL"),
    ('Operaciones', 'error', 'Voladuras con más taladros disparados que perforados',
     "SELECT COUNT(*) FROM voladuras WHERE taladros_disparados > taladros_perforados"),
    ('Operaciones', 'aviso', 'Incidentes de seguridad sin zona (registros antiguos)',
     "SELECT COUNT(*) FROM seguridad_incidentes WHERE id_zona IS NULL"),

    # ---------------------------------------------------------- comercial
    ('Comercial', 'aviso', 'Ventas sin lote procesado (registros antiguos)', "SELECT COUNT(*) FROM ventas WHERE id_procesamiento IS NULL"),
    ('Comercial', 'error', 'Lotes con más concentrado vendido que producido', """
        SELECT COUNT(*) FROM procesamiento p
        WHERE (SELECT COALESCE(SUM(v.toneladas), 0) FROM ventas v WHERE v.id_procesamiento = p.id_procesamiento)
              > p.concentrado_kg / 1000.0"""),
    ('Comercial', 'error', 'Ventas sin cliente del catálogo', "SELECT COUNT(*) FROM ventas WHERE id_cliente IS NULL AND id_procesamiento IS NOT NULL"),
    ('Comercial', 'aviso', 'Ventas sin guía de remisión', """
        SELECT COUNT(*) FROM ventas v WHERE NOT EXISTS (SELECT 1 FROM guias_remision g WHERE g.id_venta = v.id_venta)"""),
    ('Comercial', 'aviso', 'Ventas sin factura', """
        SELECT COUNT(*) FROM ventas v WHERE NOT EXISTS (SELECT 1 FROM facturacion f WHERE f.id_venta = v.id_venta)"""),
    ('Comercial', 'error', 'Guías cuyo peso no coincide con las toneladas de la venta', """
        SELECT COUNT(*) FROM guias_remision g JOIN ventas v ON v.id_venta = g.id_venta
        WHERE g.peso_toneladas <> v.toneladas OR g.destinatario <> v.cliente"""),
    ('Comercial', 'error', 'Facturas cuyo monto o RUC no coincide con la venta', """
        SELECT COUNT(*) FROM facturacion f JOIN ventas v ON v.id_venta = f.id_venta
        WHERE f.monto_total <> v.total OR f.ruc <> v.ruc_cliente"""),
    ('Comercial', 'aviso', 'Facturas o guías sin venta (registros antiguos)', """
        SELECT (SELECT COUNT(*) FROM facturacion WHERE id_venta IS NULL)
             + (SELECT COUNT(*) FROM guias_remision WHERE id_venta IS NULL)"""),

    # ---------------------------------------------------------- logística
    ('Logística', 'error', 'Insumos con stock negativo', "SELECT COUNT(*) FROM inventario WHERE stock_actual < 0"),
    ('Logística', 'aviso', 'Insumos bajo el stock mínimo', "SELECT COUNT(*) FROM inventario WHERE stock_minimo > 0 AND stock_actual <= stock_minimo"),
    ('Logística', 'error', 'Compras sin proveedor del catálogo', "SELECT COUNT(*) FROM compras WHERE id_proveedor IS NULL"),
    ('Logística', 'error', 'Gastos de compras cuyo monto no coincide con la compra', """
        SELECT COUNT(*) FROM gastos g JOIN compras c ON c.id_compra = g.id_compra WHERE g.monto <> c.total"""),
    ('Logística', 'aviso', 'Compras que no se anotaron en Gastos', """
        SELECT COUNT(*) FROM compras c WHERE NOT EXISTS (SELECT 1 FROM gastos g WHERE g.id_compra = c.id_compra)"""),
    ('Logística', 'aviso', 'Mantenimientos sin equipo de Maquinaria (registros antiguos)',
     "SELECT COUNT(*) FROM mantenimiento WHERE id_maquinaria IS NULL"),
    ('Logística', 'error', 'Equipos cuya fecha de último mantenimiento no está al día', """
        SELECT COUNT(*) FROM maquinaria mq
        WHERE (SELECT MAX(m.fecha) FROM mantenimiento m WHERE m.id_maquinaria = mq.id_maquinaria)
              > COALESCE(mq.fecha_ultimo_mantenimiento, DATE '1900-01-01')"""),

    # ---------------------------------------------------------- RRHH
    ('RRHH', 'error', 'Planillas con empleados que no existen o están inactivos', """
        SELECT COUNT(*) FROM detalle_planilla d JOIN empleados e ON e.id_empleado = d.id_empleado
        WHERE e.estado <> 'activo'"""),
    ('RRHH', 'aviso', 'Empleados activos que faltan en la última planilla', """
        SELECT COUNT(*) FROM empleados e
        WHERE e.estado = 'activo' AND EXISTS (SELECT 1 FROM planillas)
          AND NOT EXISTS (SELECT 1 FROM detalle_planilla d
                          WHERE d.id_empleado = e.id_empleado
                            AND d.id_planilla = (SELECT id_planilla FROM planillas ORDER BY periodo DESC LIMIT 1))"""),
    ('RRHH', 'error', 'Boletas de empleados sin seguro con descuentos de seguro', """
        SELECT COUNT(*) FROM detalle_planilla d JOIN empleados e ON e.id_empleado = d.id_empleado
        WHERE NOT e.con_seguro AND (d.aporte_pensionario > 0 OR d.essalud_empleador > 0)"""),
    ('RRHH', 'error', 'Asistencias con salida antes de la entrada', """
        SELECT COUNT(*) FROM asistencia WHERE hora_salida IS NOT NULL AND hora_salida < hora_entrada AND turno <> 'noche'"""),

    # ---------------------------------------------------------- finanzas
    ('Finanzas', 'aviso', 'Gastos marcados "por verificar"', "SELECT COUNT(*) FROM gastos WHERE por_verificar"),
    ('Finanzas', 'error', 'Gastos con proveedor escrito pero sin enlazar al catálogo', """
        SELECT COUNT(*) FROM gastos WHERE COALESCE(TRIM(proveedor), '') <> '' AND id_proveedor IS NULL"""),
    ('Finanzas', 'aviso', 'Pagos de "Planilla sin seguro" sin empleado enlazado', """
        SELECT COUNT(*) FROM gastos g JOIN categorias_gasto c ON c.id_categoria = g.id_categoria
        WHERE c.codigo = 'PLAN' AND g.id_empleado IS NULL"""),
    ('Finanzas', 'error', 'Gastos enlazados a un origen que no existe', """
        SELECT COUNT(*) FROM gastos
        WHERE (origen = 'compra' AND id_compra IS NULL) OR (origen = 'mantenimiento' AND id_mantenimiento IS NULL)
           OR (origen = 'maquila' AND id_procesamiento IS NULL)"""),
    ('Finanzas', 'error', 'Fotos de respaldo sin archivo guardado', """
        SELECT COUNT(*) FROM respaldos WHERE contenido IS NULL AND LEFT(archivo, 9) <> 'cuaderno_'"""),
    ('Finanzas', 'aviso', 'Categorías que superan su presupuesto del mes', """
        SELECT COUNT(*) FROM presupuestos p
        WHERE p.monto > 0 AND p.monto < (SELECT COALESCE(SUM(g.monto), 0) FROM gastos g
                                         WHERE g.id_categoria = p.id_categoria AND TO_CHAR(g.fecha, 'YYYY-MM') = p.periodo)"""),
    ('Datos limpios', 'error', 'Gastos sin subcategoría', "SELECT COUNT(*) FROM gastos WHERE id_subcategoria IS NULL"),
    ('Datos limpios', 'error', 'Gastos cuya subcategoría es de otra categoría', """
        SELECT COUNT(*) FROM gastos g JOIN subcategorias_gasto s ON s.id_subcategoria = g.id_subcategoria
        WHERE s.id_categoria <> g.id_categoria"""),
    ('Datos limpios', 'error', 'Proveedores repetidos (mismo nombre escrito distinto)', """
        SELECT COUNT(*) FROM (SELECT clave FROM catalogo_proveedores WHERE clave IS NOT NULL GROUP BY clave HAVING COUNT(*) > 1) x"""),
    ('Datos limpios', 'aviso', 'Insumos repetidos (mismo nombre escrito distinto)', """
        SELECT COUNT(*) FROM (SELECT clave FROM inventario WHERE clave IS NOT NULL GROUP BY clave HAVING COUNT(*) > 1) x"""),
    ('Datos limpios', 'error', 'Compras sin comprobante general', "SELECT COUNT(*) FROM compras WHERE id_documento IS NULL"),
    ('Datos limpios', 'aviso', 'Posibles gastos repetidos (mismo día y monto, o mismo comprobante)', """
        SELECT COUNT(*) FROM gastos a JOIN gastos b ON a.id_gasto < b.id_gasto
        WHERE (a.fecha = b.fecha AND a.monto = b.monto AND fn_clave(a.concepto) = fn_clave(b.concepto))
           OR (a.numero_comprobante IS NOT NULL AND UPPER(a.numero_comprobante) = UPPER(b.numero_comprobante)
               AND a.monto = b.monto)"""),
]


def ejecutar_verificaciones(cur):
    resultados = []
    for grupo, nivel, nombre, sql in VERIFICACIONES:
        cur.execute(sql)
        cantidad = list(cur.fetchone().values())[0] or 0
        resultados.append({'grupo': grupo, 'nivel': nivel, 'nombre': nombre, 'cantidad': cantidad,
                           'ok': cantidad == 0})
    return resultados


def generar_sql():
    """Genera una sola consulta para pegar en el SQL Editor de Neon."""
    partes = []
    for i, (grupo, nivel, nombre, sql) in enumerate(VERIFICACIONES, 1):
        sql_limpio = ' '.join(sql.split())
        partes.append(f"SELECT {i} AS n, '{grupo}' AS grupo, '{nivel}' AS nivel, "
                      f"'{nombre.replace(chr(39), chr(39) * 2)}' AS verificacion, ({sql_limpio}) AS cantidad")
    return ("-- =====================================================================\n"
            "-- VERIFICACIÓN DE INTEGRIDAD — Compañía Minera Cerro Bayo\n"
            "-- Pégalo en el SQL Editor de Neon. 'cantidad' = registros con problema.\n"
            "-- estado OK = todo bien · REVISAR = error que corregir · PENDIENTE = aviso\n"
            "-- (Generado desde verificaciones.py; la app muestra lo mismo en Auditoría → Verificación)\n"
            "-- =====================================================================\n"
            "SELECT n, grupo, verificacion, cantidad,\n"
            "       CASE WHEN cantidad = 0 THEN 'OK' WHEN nivel = 'error' THEN 'REVISAR' ELSE 'PENDIENTE' END AS estado\n"
            "FROM (\n" + "\nUNION ALL\n".join(partes) + "\n) v\nORDER BY n;\n")


if __name__ == '__main__':
    with open('verificacion_bd.sql', 'w', encoding='utf-8') as f:
        f.write(generar_sql())
    print('verificacion_bd.sql generado')
