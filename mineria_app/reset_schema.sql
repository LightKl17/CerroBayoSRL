-- =====================================================================
-- BORRA TODAS LAS TABLAS VIEJAS (estaban vacías / eran de prueba)
-- Ejecuta esto UNA VEZ, y luego corre schema.sql completo a continuación.
-- =====================================================================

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
