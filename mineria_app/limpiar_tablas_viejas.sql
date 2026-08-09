-- Borra las tablas sobrantes de una versión anterior del esquema
-- que no usa app.py. No afecta a las 23 tablas correctas.

DROP TABLE IF EXISTS auditoria CASCADE;
DROP TABLE IF EXISTS costos_produccion CASCADE;
DROP TABLE IF EXISTS documentos_tributarios CASCADE;
DROP TABLE IF EXISTS empresa CASCADE;
DROP TABLE IF EXISTS incidentes_seguridad CASCADE;
DROP TABLE IF EXISTS insumos CASCADE;
DROP TABLE IF EXISTS mantenimiento_maquinaria CASCADE;
DROP TABLE IF EXISTS maquinarias CASCADE;
DROP TABLE IF EXISTS movimientos_inventario CASCADE;
DROP TABLE IF EXISTS plantas_procesamiento CASCADE;
DROP TABLE IF EXISTS proveedores CASCADE;
DROP TABLE IF EXISTS tasas_planilla CASCADE;
DROP TABLE IF EXISTS ventas_ingresos CASCADE;
