-- =====================================================================
-- MIGRACIÓN v4: costos propios del viaje (alquiler de camioneta, combustible, pasajes)
-- Se puede ejecutar más de una vez sin problema. Correr en Neon → SQL Editor.
-- =====================================================================
ALTER TABLE viajes ADD COLUMN IF NOT EXISTS alquiler_camioneta NUMERIC(12,2) DEFAULT 0;
ALTER TABLE viajes ADD COLUMN IF NOT EXISTS combustible        NUMERIC(12,2) DEFAULT 0;
ALTER TABLE viajes ADD COLUMN IF NOT EXISTS otros_costos       NUMERIC(12,2) DEFAULT 0;
UPDATE viajes SET alquiler_camioneta = COALESCE(alquiler_camioneta, 0), combustible = COALESCE(combustible, 0),
                  otros_costos = COALESCE(otros_costos, 0);

DO $$ BEGIN
    ALTER TABLE viajes ADD CONSTRAINT ck_viajes_costos
        CHECK (alquiler_camioneta >= 0 AND combustible >= 0 AND otros_costos >= 0);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Cada costo del viaje genera su línea en Gastos (si se borra el viaje, se borran esas líneas)
ALTER TABLE gastos ADD COLUMN IF NOT EXISTS id_viaje INTEGER REFERENCES viajes(id_viaje) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS ix_gastos_viaje ON gastos (id_viaje);

-- Subcategorías que usan los viajes
INSERT INTO subcategorias_gasto (id_categoria, nombre, clave)
SELECT c.id_categoria, v.nombre, fn_clave(v.nombre)
FROM (VALUES ('ALQ', 'Camionetas'), ('GASO', 'Camioneta'), ('OPE', 'Pasajes y movilidad')) AS v(codigo, nombre)
JOIN categorias_gasto c ON c.codigo = v.codigo
ON CONFLICT (id_categoria, clave) DO NOTHING;

SELECT 'Migración v4 aplicada' AS resultado, COUNT(*) AS viajes FROM viajes;
