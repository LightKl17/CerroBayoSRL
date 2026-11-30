-- Jeremy (contador) ahora puede crear y editar empleados, no solo verlos
UPDATE permisos_modulo pm
SET puede_crear = TRUE, puede_editar = TRUE
FROM roles r, modulos m
WHERE pm.id_rol = r.id_rol AND pm.id_modulo = m.id_modulo
  AND r.nombre_rol = 'contador' AND m.nombre_modulo = 'empleados';
