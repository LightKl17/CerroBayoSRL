-- =====================================================================
-- MIGRACIÓN v5: Combustibles en el menú y compras por rubro
--   * Categoría nueva "Aceros y herramientas" (barrenos, brocas, herramientas)
--   * Subdivisiones de Medicinas
--   * Registro de combustibles (gas para cocina, gasolina, petróleo, lubricantes)
-- Se puede ejecutar más de una vez. Correr en Neon → SQL Editor (después de v3 y v4).
-- =====================================================================

-- 1) Aceros y herramientas
INSERT INTO categorias_gasto (codigo, nombre, descripcion, orden)
VALUES ('ACE', 'Aceros y herramientas', 'Barrenos, brocas, aceros de perforación y herramientas', 7)
ON CONFLICT (codigo) DO NOTHING;
INSERT INTO categorias_gasto (codigo, nombre, descripcion, orden)
VALUES ('CAMP', 'Campamento y limpieza', 'Frazadas, lavado de frazadas, limpieza, aseo y menaje del campamento', 8)
ON CONFLICT (codigo) DO NOTHING;

UPDATE categorias_gasto SET orden = v.orden
FROM (VALUES ('ALI',1),('GASO',2),('MAQ',3),('GAS',4),('ALQ',5),('EPP',6),('ACE',7),('CAMP',8),('MANT',9),('PLANTA',10),
             ('PLAN',11),('TRANS',12),('MED',13),('OPE',14)) AS v(codigo, orden)
WHERE categorias_gasto.codigo = v.codigo;

INSERT INTO subcategorias_gasto (id_categoria, nombre, clave)
SELECT c.id_categoria, v.nombre, fn_clave(v.nombre)
FROM (VALUES ('ACE','Barrenos'), ('ACE','Brocas'), ('ACE','Aceros de perforación'), ('ACE','Herramientas'),
             ('ACE','Otros aceros y herramientas'),
             ('MED','Medicamentos'), ('MED','Primeros auxilios'), ('MED','Atención y exámenes médicos'),
             ('MAQ','Lubricantes'), ('GAS','Balón de gas'),
             ('CAMP','Frazadas y ropa de cama'), ('CAMP','Lavado de frazadas'), ('CAMP','Limpieza y aseo'),
             ('CAMP','Menaje de cocina'), ('CAMP','Otros del campamento')) AS v(codigo, nombre)
JOIN categorias_gasto c ON c.codigo = v.codigo
ON CONFLICT (id_categoria, clave) DO NOTHING;

-- Lo que estaba en Operaciones › Perforación / Herramientas pasa a la categoría nueva
DO $$
DECLARE ace INT; ope INT; s_acero INT; s_herr INT;
BEGIN
    SELECT id_categoria INTO ace FROM categorias_gasto WHERE codigo = 'ACE';
    SELECT id_categoria INTO ope FROM categorias_gasto WHERE codigo = 'OPE';
    SELECT id_subcategoria INTO s_acero FROM subcategorias_gasto WHERE id_categoria = ace AND clave = fn_clave('Aceros de perforación');
    SELECT id_subcategoria INTO s_herr  FROM subcategorias_gasto WHERE id_categoria = ace AND clave = fn_clave('Herramientas');
    UPDATE gastos SET id_categoria = ace, id_subcategoria = s_acero, subcategoria = 'Aceros de perforación'
     WHERE id_categoria = ope AND id_subcategoria IN (SELECT id_subcategoria FROM subcategorias_gasto WHERE id_categoria = ope AND clave = fn_clave('Perforación'));
    UPDATE gastos SET id_categoria = ace, id_subcategoria = s_herr, subcategoria = 'Herramientas'
     WHERE id_categoria = ope AND id_subcategoria IN (SELECT id_subcategoria FROM subcategorias_gasto WHERE id_categoria = ope AND clave = fn_clave('Herramientas'));
    UPDATE compras SET id_categoria = ace, categoria = 'Aceros y herramientas', id_subcategoria = s_acero, subcategoria = 'Aceros de perforación'
     WHERE id_categoria = ope AND id_subcategoria IN (SELECT id_subcategoria FROM subcategorias_gasto WHERE id_categoria = ope AND clave = fn_clave('Perforación'));
    UPDATE compras SET id_categoria = ace, categoria = 'Aceros y herramientas', id_subcategoria = s_herr, subcategoria = 'Herramientas'
     WHERE id_categoria = ope AND id_subcategoria IN (SELECT id_subcategoria FROM subcategorias_gasto WHERE id_categoria = ope AND clave = fn_clave('Herramientas'));
    -- Barrenos y brocas escritos en el concepto
    UPDATE gastos SET id_subcategoria = (SELECT id_subcategoria FROM subcategorias_gasto WHERE id_categoria = ace AND clave = fn_clave('Barrenos')), subcategoria = 'Barrenos'
     WHERE id_categoria = ace AND fn_clave(concepto) LIKE '%barreno%';
    UPDATE gastos SET id_subcategoria = (SELECT id_subcategoria FROM subcategorias_gasto WHERE id_categoria = ace AND clave = fn_clave('Brocas')), subcategoria = 'Brocas'
     WHERE id_categoria = ace AND fn_clave(concepto) LIKE '%broca%';
END $$;

-- Lo que estaba en Operaciones › Campamento pasa a "Campamento y limpieza"
DO $$
DECLARE camp INT; ope INT;
BEGIN
    SELECT id_categoria INTO camp FROM categorias_gasto WHERE codigo = 'CAMP';
    SELECT id_categoria INTO ope FROM categorias_gasto WHERE codigo = 'OPE';
    UPDATE gastos g SET id_categoria = camp,
           subcategoria = CASE WHEN fn_clave(g.concepto) LIKE '%lavad%' THEN 'Lavado de frazadas'
                               WHEN fn_clave(g.concepto) ~ '(frazad|sabana|colchon|almohad)' THEN 'Frazadas y ropa de cama'
                               ELSE 'Otros del campamento' END
     WHERE g.id_categoria = ope AND g.id_subcategoria IN (SELECT id_subcategoria FROM subcategorias_gasto WHERE id_categoria = ope AND clave = fn_clave('Campamento'));
    UPDATE gastos g SET id_subcategoria = s.id_subcategoria FROM subcategorias_gasto s
     WHERE g.id_categoria = camp AND s.id_categoria = camp AND s.clave = fn_clave(g.subcategoria);
    UPDATE compras c SET id_categoria = camp, categoria = 'Campamento y limpieza', subcategoria = 'Otros del campamento',
           id_subcategoria = (SELECT id_subcategoria FROM subcategorias_gasto WHERE id_categoria = camp AND clave = fn_clave('Otros del campamento'))
     WHERE c.id_categoria = ope AND c.id_subcategoria IN (SELECT id_subcategoria FROM subcategorias_gasto WHERE id_categoria = ope AND clave = fn_clave('Campamento'));
END $$;

-- 2) Registro de combustibles
CREATE TABLE IF NOT EXISTS combustibles (
    id_combustible     SERIAL PRIMARY KEY,
    fecha              DATE NOT NULL,
    tipo               VARCHAR(30) NOT NULL CHECK (tipo IN ('Gas para cocina', 'Gasolina', 'Petróleo', 'Aceite y lubricantes')),
    cantidad           NUMERIC(12,2) NOT NULL CHECK (cantidad > 0),
    unidad             VARCHAR(20) NOT NULL DEFAULT 'galón',
    precio_unitario    NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (precio_unitario >= 0),
    total              NUMERIC(12,2) NOT NULL DEFAULT 0,
    uso                VARCHAR(120),           -- para qué / qué equipo: cocina, camioneta, scoop, generador...
    id_maquinaria      INTEGER REFERENCES maquinaria(id_maquinaria) ON DELETE SET NULL,
    proveedor          VARCHAR(150),
    id_proveedor       INTEGER REFERENCES catalogo_proveedores(id_proveedor) ON DELETE SET NULL,
    tipo_comprobante   VARCHAR(40),
    numero_comprobante VARCHAR(40),
    responsable        VARCHAR(120),
    observacion        TEXT,
    id_usuario         INTEGER REFERENCES usuarios(id_usuario) ON DELETE SET NULL,
    creado_en          TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_combustibles_fecha ON combustibles (fecha);
ALTER TABLE gastos ADD COLUMN IF NOT EXISTS id_combustible INTEGER REFERENCES combustibles(id_combustible) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS ix_gastos_combustible ON gastos (id_combustible);

-- 3) Opción "Combustibles" en el menú (mismos permisos que Compras)
INSERT INTO modulos (nombre_modulo, nombre_display, categoria, icono, ruta)
VALUES ('combustibles', 'Combustibles', 'Logística', 'bi-fuel-pump', '/combustibles')
ON CONFLICT (nombre_modulo) DO NOTHING;
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT p.id_rol, (SELECT id_modulo FROM modulos WHERE nombre_modulo = 'combustibles'),
       p.puede_ver, p.puede_crear, p.puede_editar, p.puede_eliminar
FROM permisos_modulo p JOIN modulos m ON m.id_modulo = p.id_modulo AND m.nombre_modulo = 'compras'
WHERE NOT EXISTS (SELECT 1 FROM permisos_modulo x WHERE x.id_rol = p.id_rol
                  AND x.id_modulo = (SELECT id_modulo FROM modulos WHERE nombre_modulo = 'combustibles'));

-- 4) Los viajes a la mina los hace César: así se ve en el menú
UPDATE modulos SET nombre_display = 'Viajes a la mina (César)' WHERE nombre_modulo = 'viajes';

SELECT 'Migración v5 aplicada' AS resultado,
       (SELECT COUNT(*) FROM gastos g JOIN categorias_gasto c USING (id_categoria) WHERE c.codigo = 'ACE') AS gastos_aceros;
