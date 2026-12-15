-- =====================================================================
-- BORRA TODAS LAS TABLAS VIEJAS (estaban vacías / eran de prueba)
-- ¡CUIDADO! Borra TODOS los datos, incluidos los gastos del cuaderno.
-- Después corre, en orden: schema.sql, migracion_v2.sql, datos_cuaderno_ecb_2026.sql, migracion_v3.sql, migracion_v4.sql y migracion_v5.sql.
-- =====================================================================

-- Tablas de las versiones 2 y 3 (primero, porque dependen de las demás)
DROP TABLE IF EXISTS combustibles CASCADE;
DROP TABLE IF EXISTS envios_offline CASCADE;
DROP TABLE IF EXISTS compras_documentos CASCADE;
DROP TABLE IF EXISTS subcategorias_gasto CASCADE;
DROP FUNCTION IF EXISTS fn_clave(TEXT, BOOLEAN) CASCADE;
DROP TABLE IF EXISTS respaldos CASCADE;
DROP TABLE IF EXISTS consumo_diario CASCADE;
DROP TABLE IF EXISTS gastos CASCADE;
DROP TABLE IF EXISTS presupuestos CASCADE;
DROP TABLE IF EXISTS adelantos CASCADE;
DROP TABLE IF EXISTS viajes CASCADE;
DROP TABLE IF EXISTS categorias_gasto CASCADE;
DROP TABLE IF EXISTS catalogo_clientes CASCADE;
DROP TABLE IF EXISTS catalogo_proveedores CASCADE;
DROP TABLE IF EXISTS auditoria_logs CASCADE;
DROP TABLE IF EXISTS seguridad_incidentes CASCADE;
DROP TABLE IF EXISTS voladuras CASCADE;
DROP TABLE IF EXISTS inventario CASCADE;
DROP TABLE IF EXISTS mantenimiento CASCADE;
DROP TABLE IF EXISTS maquinaria CASCADE;
DROP TABLE IF EXISTS guias_remision CASCADE;
DROP TABLE IF EXISTS facturacion CASCADE;
DROP TABLE IF EXISTS compras CASCADE;
DROP TABLE IF EXISTS ventas CASCADE;
DROP TABLE IF EXISTS planta_procesamiento CASCADE;
DROP TABLE IF EXISTS procesamiento CASCADE;
DROP TABLE IF EXISTS detalle_planilla CASCADE;
DROP TABLE IF EXISTS planillas CASCADE;
DROP TABLE IF EXISTS alimentacion CASCADE;
DROP TABLE IF EXISTS asistencia CASCADE;
DROP TABLE IF EXISTS produccion CASCADE;
DROP TABLE IF EXISTS zonas CASCADE;
DROP TABLE IF EXISTS usuarios CASCADE;
DROP TABLE IF EXISTS empleados CASCADE;
DROP TABLE IF EXISTS permisos_modulo CASCADE;
DROP TABLE IF EXISTS modulos CASCADE;
DROP TABLE IF EXISTS roles CASCADE;

-- También limpia funciones y triggers viejos si existían con otra forma
DROP FUNCTION IF EXISTS sp_generar_detalle_planilla(INTEGER, INTEGER) CASCADE;
DROP FUNCTION IF EXISTS fn_calcular_horas_trabajadas() CASCADE;
