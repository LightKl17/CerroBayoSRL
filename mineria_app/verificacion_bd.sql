-- =====================================================================
-- VERIFICACIÓN DE INTEGRIDAD — Compañía Minera Cerro Bayo
-- Pégalo en el SQL Editor de Neon. 'cantidad' = registros con problema.
-- estado OK = todo bien · REVISAR = error que corregir · PENDIENTE = aviso
-- (Generado desde verificaciones.py; la app muestra lo mismo en Auditoría → Verificación)
-- =====================================================================
SELECT n, grupo, verificacion, cantidad,
       CASE WHEN cantidad = 0 THEN 'OK' WHEN nivel = 'error' THEN 'REVISAR' ELSE 'PENDIENTE' END AS estado
FROM (
SELECT 1 AS n, 'Relaciones' AS grupo, 'error' AS nivel, 'Tablas sin ninguna relación (ni FK entrante ni saliente)' AS verificacion, (SELECT COUNT(*) FROM pg_class t JOIN pg_namespace n ON n.oid = t.relnamespace WHERE n.nspname = 'public' AND t.relkind = 'r' AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.contype = 'f' AND (k.conrelid = t.oid OR k.confrelid = t.oid))) AS cantidad
UNION ALL
SELECT 2 AS n, 'Relaciones' AS grupo, 'error' AS nivel, 'Usuarios sin empleado' AS verificacion, (SELECT COUNT(*) FROM usuarios u WHERE NOT EXISTS (SELECT 1 FROM empleados e WHERE e.id_empleado = u.id_empleado)) AS cantidad
UNION ALL
SELECT 3 AS n, 'Relaciones' AS grupo, 'error' AS nivel, 'Usuarios del sistema cuyo empleado no tiene rol' AS verificacion, (SELECT COUNT(*) FROM usuarios u JOIN empleados e ON e.id_empleado = u.id_empleado WHERE e.id_rol IS NULL) AS cantidad
UNION ALL
SELECT 4 AS n, 'Operaciones' AS grupo, 'aviso' AS nivel, 'Lotes de procesamiento sin producción de origen (registros antiguos)' AS verificacion, (SELECT COUNT(*) FROM procesamiento WHERE id_produccion IS NULL) AS cantidad
UNION ALL
SELECT 5 AS n, 'Operaciones' AS grupo, 'error' AS nivel, 'Producciones con más toneladas procesadas que extraídas' AS verificacion, (SELECT COUNT(*) FROM produccion pr WHERE (SELECT COALESCE(SUM(p.tm_procesadas), 0) FROM procesamiento p WHERE p.id_produccion = pr.id_produccion) > pr.toneladas_extraidas) AS cantidad
UNION ALL
SELECT 6 AS n, 'Operaciones' AS grupo, 'aviso' AS nivel, 'Reportes de planta sin lote' AS verificacion, (SELECT COUNT(*) FROM planta_procesamiento WHERE id_procesamiento IS NULL) AS cantidad
UNION ALL
SELECT 7 AS n, 'Operaciones' AS grupo, 'aviso' AS nivel, 'Voladuras sin zona (registros antiguos)' AS verificacion, (SELECT COUNT(*) FROM voladuras WHERE id_zona IS NULL) AS cantidad
UNION ALL
SELECT 8 AS n, 'Operaciones' AS grupo, 'error' AS nivel, 'Voladuras con más taladros disparados que perforados' AS verificacion, (SELECT COUNT(*) FROM voladuras WHERE taladros_disparados > taladros_perforados) AS cantidad
UNION ALL
SELECT 9 AS n, 'Operaciones' AS grupo, 'aviso' AS nivel, 'Incidentes de seguridad sin zona (registros antiguos)' AS verificacion, (SELECT COUNT(*) FROM seguridad_incidentes WHERE id_zona IS NULL) AS cantidad
UNION ALL
SELECT 10 AS n, 'Comercial' AS grupo, 'aviso' AS nivel, 'Ventas sin lote procesado (registros antiguos)' AS verificacion, (SELECT COUNT(*) FROM ventas WHERE id_procesamiento IS NULL) AS cantidad
UNION ALL
SELECT 11 AS n, 'Comercial' AS grupo, 'error' AS nivel, 'Lotes con más concentrado vendido que producido' AS verificacion, (SELECT COUNT(*) FROM procesamiento p WHERE (SELECT COALESCE(SUM(v.toneladas), 0) FROM ventas v WHERE v.id_procesamiento = p.id_procesamiento) > p.concentrado_kg / 1000.0) AS cantidad
UNION ALL
SELECT 12 AS n, 'Comercial' AS grupo, 'error' AS nivel, 'Ventas sin cliente del catálogo' AS verificacion, (SELECT COUNT(*) FROM ventas WHERE id_cliente IS NULL AND id_procesamiento IS NOT NULL) AS cantidad
UNION ALL
SELECT 13 AS n, 'Comercial' AS grupo, 'aviso' AS nivel, 'Ventas sin guía de remisión' AS verificacion, (SELECT COUNT(*) FROM ventas v WHERE NOT EXISTS (SELECT 1 FROM guias_remision g WHERE g.id_venta = v.id_venta)) AS cantidad
UNION ALL
SELECT 14 AS n, 'Comercial' AS grupo, 'aviso' AS nivel, 'Ventas sin factura' AS verificacion, (SELECT COUNT(*) FROM ventas v WHERE NOT EXISTS (SELECT 1 FROM facturacion f WHERE f.id_venta = v.id_venta)) AS cantidad
UNION ALL
SELECT 15 AS n, 'Comercial' AS grupo, 'error' AS nivel, 'Guías cuyo peso no coincide con las toneladas de la venta' AS verificacion, (SELECT COUNT(*) FROM guias_remision g JOIN ventas v ON v.id_venta = g.id_venta WHERE g.peso_toneladas <> v.toneladas OR g.destinatario <> v.cliente) AS cantidad
UNION ALL
SELECT 16 AS n, 'Comercial' AS grupo, 'error' AS nivel, 'Facturas cuyo monto o RUC no coincide con la venta' AS verificacion, (SELECT COUNT(*) FROM facturacion f JOIN ventas v ON v.id_venta = f.id_venta WHERE f.monto_total <> v.total OR f.ruc <> v.ruc_cliente) AS cantidad
UNION ALL
SELECT 17 AS n, 'Comercial' AS grupo, 'aviso' AS nivel, 'Facturas o guías sin venta (registros antiguos)' AS verificacion, (SELECT (SELECT COUNT(*) FROM facturacion WHERE id_venta IS NULL) + (SELECT COUNT(*) FROM guias_remision WHERE id_venta IS NULL)) AS cantidad
UNION ALL
SELECT 18 AS n, 'Logística' AS grupo, 'error' AS nivel, 'Insumos con stock negativo' AS verificacion, (SELECT COUNT(*) FROM inventario WHERE stock_actual < 0) AS cantidad
UNION ALL
SELECT 19 AS n, 'Logística' AS grupo, 'aviso' AS nivel, 'Insumos bajo el stock mínimo' AS verificacion, (SELECT COUNT(*) FROM inventario WHERE stock_minimo > 0 AND stock_actual <= stock_minimo) AS cantidad
UNION ALL
SELECT 20 AS n, 'Logística' AS grupo, 'error' AS nivel, 'Compras sin proveedor del catálogo' AS verificacion, (SELECT COUNT(*) FROM compras WHERE id_proveedor IS NULL) AS cantidad
UNION ALL
SELECT 21 AS n, 'Logística' AS grupo, 'error' AS nivel, 'Gastos de compras cuyo monto no coincide con la compra' AS verificacion, (SELECT COUNT(*) FROM gastos g JOIN compras c ON c.id_compra = g.id_compra WHERE g.monto <> c.total) AS cantidad
UNION ALL
SELECT 22 AS n, 'Logística' AS grupo, 'aviso' AS nivel, 'Compras que no se anotaron en Gastos' AS verificacion, (SELECT COUNT(*) FROM compras c WHERE NOT EXISTS (SELECT 1 FROM gastos g WHERE g.id_compra = c.id_compra)) AS cantidad
UNION ALL
SELECT 23 AS n, 'Logística' AS grupo, 'aviso' AS nivel, 'Mantenimientos sin equipo de Maquinaria (registros antiguos)' AS verificacion, (SELECT COUNT(*) FROM mantenimiento WHERE id_maquinaria IS NULL) AS cantidad
UNION ALL
SELECT 24 AS n, 'Logística' AS grupo, 'error' AS nivel, 'Equipos cuya fecha de último mantenimiento no está al día' AS verificacion, (SELECT COUNT(*) FROM maquinaria mq WHERE (SELECT MAX(m.fecha) FROM mantenimiento m WHERE m.id_maquinaria = mq.id_maquinaria) > COALESCE(mq.fecha_ultimo_mantenimiento, DATE '1900-01-01')) AS cantidad
UNION ALL
SELECT 25 AS n, 'RRHH' AS grupo, 'error' AS nivel, 'Planillas con empleados que no existen o están inactivos' AS verificacion, (SELECT COUNT(*) FROM detalle_planilla d JOIN empleados e ON e.id_empleado = d.id_empleado WHERE e.estado <> 'activo') AS cantidad
UNION ALL
SELECT 26 AS n, 'RRHH' AS grupo, 'aviso' AS nivel, 'Empleados activos que faltan en la última planilla' AS verificacion, (SELECT COUNT(*) FROM empleados e WHERE e.estado = 'activo' AND EXISTS (SELECT 1 FROM planillas) AND NOT EXISTS (SELECT 1 FROM detalle_planilla d WHERE d.id_empleado = e.id_empleado AND d.id_planilla = (SELECT id_planilla FROM planillas ORDER BY periodo DESC LIMIT 1))) AS cantidad
UNION ALL
SELECT 27 AS n, 'RRHH' AS grupo, 'error' AS nivel, 'Boletas de empleados sin seguro con descuentos de seguro' AS verificacion, (SELECT COUNT(*) FROM detalle_planilla d JOIN empleados e ON e.id_empleado = d.id_empleado WHERE NOT e.con_seguro AND (d.aporte_pensionario > 0 OR d.essalud_empleador > 0)) AS cantidad
UNION ALL
SELECT 28 AS n, 'RRHH' AS grupo, 'error' AS nivel, 'Asistencias con salida antes de la entrada' AS verificacion, (SELECT COUNT(*) FROM asistencia WHERE hora_salida IS NOT NULL AND hora_salida < hora_entrada AND turno <> 'noche') AS cantidad
UNION ALL
SELECT 29 AS n, 'Finanzas' AS grupo, 'aviso' AS nivel, 'Gastos marcados "por verificar"' AS verificacion, (SELECT COUNT(*) FROM gastos WHERE por_verificar) AS cantidad
UNION ALL
SELECT 30 AS n, 'Finanzas' AS grupo, 'error' AS nivel, 'Gastos con proveedor escrito pero sin enlazar al catálogo' AS verificacion, (SELECT COUNT(*) FROM gastos WHERE COALESCE(TRIM(proveedor), '') <> '' AND id_proveedor IS NULL) AS cantidad
UNION ALL
SELECT 31 AS n, 'Finanzas' AS grupo, 'aviso' AS nivel, 'Pagos de "Planilla sin seguro" sin empleado enlazado' AS verificacion, (SELECT COUNT(*) FROM gastos g JOIN categorias_gasto c ON c.id_categoria = g.id_categoria WHERE c.codigo = 'PLAN' AND g.id_empleado IS NULL) AS cantidad
UNION ALL
SELECT 32 AS n, 'Finanzas' AS grupo, 'error' AS nivel, 'Gastos enlazados a un origen que no existe' AS verificacion, (SELECT COUNT(*) FROM gastos WHERE (origen = 'compra' AND id_compra IS NULL) OR (origen = 'mantenimiento' AND id_mantenimiento IS NULL) OR (origen = 'maquila' AND id_procesamiento IS NULL)) AS cantidad
UNION ALL
SELECT 33 AS n, 'Finanzas' AS grupo, 'error' AS nivel, 'Fotos de respaldo sin archivo guardado' AS verificacion, (SELECT COUNT(*) FROM respaldos WHERE contenido IS NULL AND LEFT(archivo, 9) <> 'cuaderno_') AS cantidad
UNION ALL
SELECT 34 AS n, 'Finanzas' AS grupo, 'aviso' AS nivel, 'Categorías que superan su presupuesto del mes' AS verificacion, (SELECT COUNT(*) FROM presupuestos p WHERE p.monto > 0 AND p.monto < (SELECT COALESCE(SUM(g.monto), 0) FROM gastos g WHERE g.id_categoria = p.id_categoria AND TO_CHAR(g.fecha, 'YYYY-MM') = p.periodo)) AS cantidad
UNION ALL
SELECT 35 AS n, 'Datos limpios' AS grupo, 'error' AS nivel, 'Gastos sin subcategoría' AS verificacion, (SELECT COUNT(*) FROM gastos WHERE id_subcategoria IS NULL) AS cantidad
UNION ALL
SELECT 36 AS n, 'Datos limpios' AS grupo, 'error' AS nivel, 'Gastos cuya subcategoría es de otra categoría' AS verificacion, (SELECT COUNT(*) FROM gastos g JOIN subcategorias_gasto s ON s.id_subcategoria = g.id_subcategoria WHERE s.id_categoria <> g.id_categoria) AS cantidad
UNION ALL
SELECT 37 AS n, 'Datos limpios' AS grupo, 'error' AS nivel, 'Proveedores repetidos (mismo nombre escrito distinto)' AS verificacion, (SELECT COUNT(*) FROM (SELECT clave FROM catalogo_proveedores WHERE clave IS NOT NULL GROUP BY clave HAVING COUNT(*) > 1) x) AS cantidad
UNION ALL
SELECT 38 AS n, 'Datos limpios' AS grupo, 'aviso' AS nivel, 'Insumos repetidos (mismo nombre escrito distinto)' AS verificacion, (SELECT COUNT(*) FROM (SELECT clave FROM inventario WHERE clave IS NOT NULL GROUP BY clave HAVING COUNT(*) > 1) x) AS cantidad
UNION ALL
SELECT 39 AS n, 'Datos limpios' AS grupo, 'error' AS nivel, 'Compras sin comprobante general' AS verificacion, (SELECT COUNT(*) FROM compras WHERE id_documento IS NULL) AS cantidad
UNION ALL
SELECT 40 AS n, 'Datos limpios' AS grupo, 'aviso' AS nivel, 'Posibles gastos repetidos (mismo día y monto, o mismo comprobante)' AS verificacion, (SELECT COUNT(*) FROM gastos a JOIN gastos b ON a.id_gasto < b.id_gasto WHERE (a.fecha = b.fecha AND a.monto = b.monto AND fn_clave(a.concepto) = fn_clave(b.concepto)) OR (a.numero_comprobante IS NOT NULL AND UPPER(a.numero_comprobante) = UPPER(b.numero_comprobante) AND a.monto = b.monto)) AS cantidad
) v
ORDER BY n;
