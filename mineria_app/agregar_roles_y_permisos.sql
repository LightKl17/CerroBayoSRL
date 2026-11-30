-- Agrega el nuevo rol 'encargado_campo'
INSERT INTO roles (nombre_rol) VALUES ('encargado_campo')
ON CONFLICT (nombre_rol) DO NOTHING;

-- Ajusta permisos del CONTADOR: ver+crear en financieros, sin editar/borrar,
-- solo ver empleados, sin acceso a maquinaria/mantenimiento/seguridad/auditoría
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, FALSE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'contador'
  AND m.nombre_modulo IN ('planilla', 'costos', 'facturacion', 'compras', 'ventas', 'guias_remision')
ON CONFLICT (id_rol, id_modulo) DO UPDATE
SET puede_ver = TRUE, puede_crear = TRUE, puede_editar = FALSE, puede_eliminar = FALSE;

INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, FALSE, FALSE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'contador' AND m.nombre_modulo = 'empleados'
ON CONFLICT (id_rol, id_modulo) DO UPDATE
SET puede_ver = TRUE, puede_crear = FALSE, puede_editar = FALSE, puede_eliminar = FALSE;

-- Quita del contador cualquier permiso que hubiera quedado de antes en módulos
-- que ya no le corresponden (auditoria, inventario, maquinaria, mantenimiento, seguridad)
DELETE FROM permisos_modulo pm
USING roles r, modulos m
WHERE pm.id_rol = r.id_rol AND pm.id_modulo = m.id_modulo
  AND r.nombre_rol = 'contador'
  AND m.nombre_modulo IN ('auditoria', 'inventario', 'maquinaria', 'mantenimiento', 'seguridad');

-- Permisos del ENCARGADO DE CAMPO
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, TRUE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'encargado_campo' AND m.nombre_modulo IN ('asistencia', 'alimentacion')
ON CONFLICT (id_rol, id_modulo) DO NOTHING;

INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, FALSE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'encargado_campo' AND m.nombre_modulo = 'produccion'
ON CONFLICT (id_rol, id_modulo) DO NOTHING;
