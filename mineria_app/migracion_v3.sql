-- =====================================================================
-- MIGRACIÓN V3 — COMPAÑÍA MINERA CERRO BAYO S.R.L.
-- Ejecutar DESPUÉS de migracion_v2.sql (y de datos_cuaderno_ecb_2026.sql).
-- Idempotente: se puede volver a correr sin duplicar ni romper nada.
--
--   1. Categorías nuevas: Gasolina, Alquileres, Gas para cocina, EPP,
--      Mantenimiento y reparación, Planta y ensayes metalúrgicos.
--   2. Catálogo de subcategorías (camas, camionetas, volquetes, etc.).
--   3. Estandarización: claves sin tildes ni espacios para no duplicar
--      proveedores, insumos ni subcategorías (ETL).
--   4. Compras con varias líneas (un comprobante = un documento).
--   5. Lectura de fotos con IA, tablero de análisis, limpieza de datos
--      y registros hechos sin internet.
-- =====================================================================

BEGIN;

-- Función de apoyo: convierte un texto en una "clave" comparable
-- ("Mercado  Huaraz S.A.C." y "mercado huaraz sac" → "mercadohuaraz")
CREATE OR REPLACE FUNCTION fn_clave(texto TEXT, quitar_razon BOOLEAN DEFAULT FALSE)
RETURNS TEXT AS $$
DECLARE
    c TEXT;
BEGIN
    IF texto IS NULL THEN RETURN NULL; END IF;
    c := LOWER(TRANSLATE(texto, 'áéíóúàèìòùäëïöüâêîôûÁÉÍÓÚÀÈÌÒÙÄËÏÖÜÂÊÎÔÛñÑ',
                                'aeiouaeiouaeiouaeiouAEIOUAEIOUAEIOUAEIOUnN'));
    c := REGEXP_REPLACE(c, '[^a-z0-9]', '', 'g');
    IF quitar_razon THEN
        c := REGEXP_REPLACE(c, '(sac|srl|eirl|saa|sa|scrl)$', '');
    END IF;
    RETURN NULLIF(c, '');
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- ---------------------------------------------------------------------
-- 1. CATEGORÍAS
-- ---------------------------------------------------------------------
UPDATE categorias_gasto SET codigo = 'GASO'
WHERE codigo = 'COMB' AND NOT EXISTS (SELECT 1 FROM categorias_gasto WHERE codigo = 'GASO');
-- Si por correr scripts en otro orden quedaron las dos, todo pasa a GASO y se borra la antigua
UPDATE gastos SET id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'GASO')
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'COMB');
UPDATE compras SET id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'GASO')
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'COMB');
DELETE FROM presupuestos WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'COMB');
DELETE FROM categorias_gasto WHERE codigo = 'COMB';
UPDATE categorias_gasto SET nombre = 'Gasolina',
       descripcion = 'Gasolina para motores: generador, camioneta, motobomba' WHERE codigo = 'GASO';
UPDATE categorias_gasto SET nombre = 'Combustible para máquinas',
       descripcion = 'Petróleo / diésel y lubricantes de scoop, volquete, compresora y equipos' WHERE codigo = 'MAQ';
UPDATE categorias_gasto SET nombre = 'Alquileres',
       descripcion = 'Alquiler de camionetas, camas, volquetes, equipos y cochera' WHERE codigo = 'ALQ';
UPDATE categorias_gasto SET nombre = 'Gas para cocina', descripcion = 'Balones de gas para la cocina' WHERE codigo = 'GAS';
UPDATE categorias_gasto SET descripcion = 'Explosivos, materiales, perforación, herramientas, servicios, trámites y campamento'
WHERE codigo = 'OPE';

INSERT INTO categorias_gasto (codigo, nombre, descripcion, orden) VALUES
    ('EPP',    'Implementos de seguridad (EPP)', 'Cascos, botas, guantes, respiradores, ropa de trabajo', 6),
    ('MANT',   'Mantenimiento y reparación',     'Reparaciones, mecánico, repuestos y llantas de equipos y vehículos', 7),
    ('PLANTA', 'Planta y ensayes metalúrgicos',  'Maquila, ensayes de laboratorio y traslado de muestras', 8)
ON CONFLICT (codigo) DO NOTHING;

UPDATE categorias_gasto c SET orden = v.orden
FROM (VALUES ('ALI', 1), ('GASO', 2), ('MAQ', 3), ('GAS', 4), ('ALQ', 5), ('EPP', 6), ('MANT', 7),
             ('PLANTA', 8), ('PLAN', 9), ('TRANS', 10), ('MED', 11), ('OPE', 12)) AS v(codigo, orden)
WHERE c.codigo = v.codigo;

-- ---------------------------------------------------------------------
-- 2. CATÁLOGO DE SUBCATEGORÍAS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS subcategorias_gasto (
    id_subcategoria SERIAL PRIMARY KEY,
    id_categoria    INTEGER NOT NULL REFERENCES categorias_gasto(id_categoria) ON DELETE CASCADE,
    nombre          VARCHAR(60) NOT NULL,
    clave           VARCHAR(60) NOT NULL,
    activo          BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (id_categoria, clave)
);

INSERT INTO subcategorias_gasto (id_categoria, nombre, clave)
SELECT c.id_categoria, v.nombre, fn_clave(v.nombre)
FROM (VALUES
    ('ALI', 'Víveres'), ('ALI', 'Carnes'), ('ALI', 'Verduras y frutas'), ('ALI', 'Abarrotes'), ('ALI', 'Pan y lácteos'), ('ALI', 'Bebidas'),
    ('GASO', 'Generador'), ('GASO', 'Camioneta'), ('GASO', 'Motobomba'), ('GASO', 'Otros motores'),
    ('MAQ', 'Petróleo / diésel'), ('MAQ', 'Scoop'), ('MAQ', 'Volquete'), ('MAQ', 'Compresora'), ('MAQ', 'Lubricantes'),
    ('GAS', 'Balón de gas'),
    ('ALQ', 'Camionetas'), ('ALQ', 'Camas'), ('ALQ', 'Volquetes'), ('ALQ', 'Equipos'), ('ALQ', 'Cochera'), ('ALQ', 'Otros alquileres'),
    ('EPP', 'Cascos'), ('EPP', 'Botas'), ('EPP', 'Guantes'), ('EPP', 'Respiradores'), ('EPP', 'Ropa de trabajo'),
    ('EPP', 'Lentes'), ('EPP', 'EPP varios'),
    ('MANT', 'Chancadora'), ('MANT', 'Scoop'), ('MANT', 'Generador'), ('MANT', 'Vehículos'), ('MANT', 'Llantas'),
    ('MANT', 'Mecánico'), ('MANT', 'Repuestos'),
    ('PLANTA', 'Maquila'), ('PLANTA', 'Ensayes de laboratorio'), ('PLANTA', 'Traslado de muestras'),
    ('PLANTA', 'Bolsas de muestra'), ('PLANTA', 'Reactivos'),
    ('PLAN', 'Sueldos'), ('PLAN', 'Jornales'), ('PLAN', 'Adelantos de sueldo'),
    ('TRANS', 'Flete de mineral'), ('TRANS', 'Plataforma'), ('TRANS', 'Peajes'),
    ('MED', 'Botiquín'), ('MED', 'Medicinas'),
    ('OPE', 'Explosivos'), ('OPE', 'Materiales'), ('OPE', 'Perforación'), ('OPE', 'Herramientas'), ('OPE', 'Servicios'),
    ('OPE', 'Capacitación'), ('OPE', 'Trámites'), ('OPE', 'Transporte de equipos'), ('OPE', 'Campamento'), ('OPE', 'Varios')
) AS v(codigo, nombre)
JOIN categorias_gasto c ON c.codigo = v.codigo
ON CONFLICT (id_categoria, clave) DO NOTHING;

ALTER TABLE gastos  ADD COLUMN IF NOT EXISTS id_subcategoria INTEGER REFERENCES subcategorias_gasto(id_subcategoria);
ALTER TABLE compras ADD COLUMN IF NOT EXISTS id_subcategoria INTEGER REFERENCES subcategorias_gasto(id_subcategoria);

-- Reubicar los gastos ya registrados en las categorías nuevas
UPDATE gastos SET id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'MAQ'), subcategoria = 'Petróleo / diésel'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'GASO')
  AND fn_clave(concepto) ~ '(petroleo|diesel)';
UPDATE gastos SET id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'GASO'),
       subcategoria = CASE WHEN fn_clave(concepto) LIKE '%generador%' THEN 'Generador' ELSE 'Otros motores' END
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'MAQ')
  AND fn_clave(concepto) LIKE '%gasolina%';
UPDATE gastos SET subcategoria = 'Camioneta'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'GASO')
  AND (fn_clave(subcategoria) IN ('viaje', 'camioneta') OR fn_clave(concepto) ~ '(camioneta|hzlima|huarazlima)');
UPDATE gastos SET subcategoria = 'Otros motores'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'GASO')
  AND (subcategoria IS NULL OR fn_clave(subcategoria) = 'gasolina');
UPDATE gastos SET subcategoria = 'Petróleo / diésel'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'MAQ') AND subcategoria IS NULL;
UPDATE gastos SET id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'MAQ'), subcategoria = 'Lubricantes'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'OPE') AND fn_clave(subcategoria) = 'lubricantes';
UPDATE gastos SET subcategoria = CASE
        WHEN fn_clave(concepto) LIKE '%cama%' OR fn_clave(concepto) LIKE '%colchon%' THEN 'Camas'
        WHEN fn_clave(concepto) LIKE '%volquete%' THEN 'Volquetes'
        WHEN fn_clave(concepto) LIKE '%cochera%' THEN 'Cochera'
        WHEN fn_clave(concepto) LIKE '%camioneta%' THEN 'Camionetas'
        ELSE 'Otros alquileres' END
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'ALQ') AND subcategoria IS NULL;
UPDATE gastos SET subcategoria = 'Balón de gas'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'GAS') AND subcategoria IS NULL;
UPDATE gastos SET id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'EPP'), subcategoria = 'EPP varios'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'OPE') AND fn_clave(subcategoria) = 'epp';
UPDATE gastos SET id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'MANT'),
       subcategoria = CASE
        WHEN fn_clave(concepto) LIKE '%chancadora%' THEN 'Chancadora'
        WHEN fn_clave(concepto) LIKE '%generador%' THEN 'Generador'
        WHEN fn_clave(concepto) LIKE '%llanta%' THEN 'Llantas'
        WHEN fn_clave(concepto) LIKE '%scoop%' THEN 'Scoop'
        WHEN fn_clave(concepto) LIKE '%mecanico%' THEN 'Mecánico'
        WHEN fn_clave(subcategoria) = 'vehiculos' THEN 'Vehículos'
        ELSE 'Repuestos' END
WHERE (id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'OPE')
       AND fn_clave(subcategoria) IN ('reparaciones', 'vehiculos', 'mantenimiento'))
   OR origen = 'mantenimiento';
UPDATE gastos SET id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'PLANTA'), subcategoria = 'Maquila'
WHERE origen = 'maquila';
UPDATE gastos SET subcategoria = 'Sueldos'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'PLAN') AND subcategoria IS NULL;
UPDATE gastos SET subcategoria = 'Medicinas'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'MED') AND subcategoria IS NULL;
UPDATE gastos SET subcategoria = 'Víveres'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'ALI') AND subcategoria IS NULL;
UPDATE gastos SET subcategoria = 'Varios'
WHERE id_categoria = (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'OPE') AND subcategoria IS NULL;

-- Compras antiguas: misma reubicación por su descripción
UPDATE compras c SET id_categoria = g.id_categoria, subcategoria = g.subcategoria
FROM gastos g WHERE g.id_compra = c.id_compra
  AND (c.id_categoria IS DISTINCT FROM g.id_categoria OR c.subcategoria IS DISTINCT FROM g.subcategoria);

-- Toda subcategoría escrita queda en el catálogo y enlazada
INSERT INTO subcategorias_gasto (id_categoria, nombre, clave)
SELECT DISTINCT ON (t.id_categoria, fn_clave(t.subcategoria)) t.id_categoria, INITCAP(TRIM(t.subcategoria)), fn_clave(t.subcategoria)
FROM (SELECT id_categoria, subcategoria FROM gastos UNION ALL SELECT id_categoria, subcategoria FROM compras) t
WHERE t.id_categoria IS NOT NULL AND fn_clave(t.subcategoria) IS NOT NULL
ON CONFLICT (id_categoria, clave) DO NOTHING;
UPDATE gastos g SET id_subcategoria = s.id_subcategoria, subcategoria = s.nombre
FROM subcategorias_gasto s
WHERE s.id_categoria = g.id_categoria AND s.clave = fn_clave(g.subcategoria)
  AND (g.id_subcategoria IS DISTINCT FROM s.id_subcategoria OR g.subcategoria IS DISTINCT FROM s.nombre);
UPDATE compras c SET id_subcategoria = s.id_subcategoria, subcategoria = s.nombre
FROM subcategorias_gasto s
WHERE s.id_categoria = c.id_categoria AND s.clave = fn_clave(c.subcategoria)
  AND (c.id_subcategoria IS DISTINCT FROM s.id_subcategoria OR c.subcategoria IS DISTINCT FROM s.nombre);
UPDATE compras c SET categoria = cg.nombre FROM categorias_gasto cg
WHERE cg.id_categoria = c.id_categoria AND c.categoria IS DISTINCT FROM cg.nombre;

-- ---------------------------------------------------------------------
-- 3. ESTANDARIZACIÓN (ETL) — claves para no duplicar
-- ---------------------------------------------------------------------
-- Proveedores: razón social en MAYÚSCULAS y sin espacios dobles; se unen los repetidos
ALTER TABLE catalogo_proveedores ADD COLUMN IF NOT EXISTS clave VARCHAR(150);
UPDATE catalogo_proveedores SET razon_social = UPPER(REGEXP_REPLACE(TRIM(razon_social), '\s+', ' ', 'g'));
UPDATE catalogo_proveedores SET clave = fn_clave(razon_social, TRUE);
WITH grupos AS (
    SELECT id_proveedor, clave,
           FIRST_VALUE(id_proveedor) OVER (PARTITION BY clave ORDER BY (ruc IS NULL), id_proveedor) AS queda
    FROM catalogo_proveedores WHERE clave IS NOT NULL
), repetidos AS (SELECT id_proveedor, queda FROM grupos WHERE id_proveedor <> queda)
, c1 AS (UPDATE compras c SET id_proveedor = r.queda FROM repetidos r WHERE c.id_proveedor = r.id_proveedor RETURNING 1)
, g1 AS (UPDATE gastos g SET id_proveedor = r.queda FROM repetidos r WHERE g.id_proveedor = r.id_proveedor RETURNING 1)
SELECT (SELECT COUNT(*) FROM c1), (SELECT COUNT(*) FROM g1);
DELETE FROM catalogo_proveedores p
WHERE p.clave IS NOT NULL AND EXISTS (SELECT 1 FROM catalogo_proveedores q
      WHERE q.clave = p.clave AND ((q.ruc IS NOT NULL AND p.ruc IS NULL) OR ((q.ruc IS NULL) = (p.ruc IS NULL) AND q.id_proveedor < p.id_proveedor)));
DROP INDEX IF EXISTS ux_proveedor_nombre;
CREATE UNIQUE INDEX IF NOT EXISTS ux_proveedor_clave ON catalogo_proveedores (clave);
UPDATE compras c SET proveedor = p.razon_social FROM catalogo_proveedores p
WHERE p.id_proveedor = c.id_proveedor AND c.proveedor IS DISTINCT FROM p.razon_social;
UPDATE gastos g SET proveedor = p.razon_social FROM catalogo_proveedores p
WHERE p.id_proveedor = g.id_proveedor AND g.proveedor IS DISTINCT FROM p.razon_social;

-- Clientes: misma forma de escribir
ALTER TABLE catalogo_clientes ADD COLUMN IF NOT EXISTS clave VARCHAR(150);
UPDATE catalogo_clientes SET razon_social = UPPER(REGEXP_REPLACE(TRIM(razon_social), '\s+', ' ', 'g')),
                             clave = fn_clave(razon_social, TRUE);

-- Insumos de inventario: clave para detectar repetidos ("Arroz saco" = "ARROZ  SACO")
ALTER TABLE inventario ADD COLUMN IF NOT EXISTS clave VARCHAR(150);
UPDATE inventario SET nombre_item = REGEXP_REPLACE(TRIM(nombre_item), '\s+', ' ', 'g'), clave = fn_clave(nombre_item);

-- Placas en mayúsculas, sin espacios
UPDATE ventas SET placa = UPPER(REPLACE(placa, ' ', '')) WHERE placa IS NOT NULL AND placa <> UPPER(REPLACE(placa, ' ', ''));
UPDATE guias_remision SET placa = UPPER(REPLACE(placa, ' ', '')) WHERE placa IS NOT NULL AND placa <> UPPER(REPLACE(placa, ' ', ''));

-- ---------------------------------------------------------------------
-- 4. COMPRAS CON VARIAS LÍNEAS: cada comprobante es un documento
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS compras_documentos (
    id_documento       SERIAL PRIMARY KEY,
    fecha              DATE NOT NULL,
    id_proveedor       INTEGER REFERENCES catalogo_proveedores(id_proveedor),
    proveedor          VARCHAR(150),
    ruc                VARCHAR(11),
    tipo_comprobante   VARCHAR(30),
    numero_comprobante VARCHAR(40),
    observacion        TEXT,
    id_usuario         INTEGER REFERENCES usuarios(id_usuario),
    creado_en          TIMESTAMP NOT NULL DEFAULT NOW()
);
ALTER TABLE compras ADD COLUMN IF NOT EXISTS id_documento INTEGER REFERENCES compras_documentos(id_documento) ON DELETE CASCADE;
-- Las compras antiguas (de una sola línea) reciben su propio comprobante
DO $$
DECLARE r RECORD; nuevo INTEGER;
BEGIN
    FOR r IN SELECT * FROM compras WHERE id_documento IS NULL ORDER BY id_compra LOOP
        INSERT INTO compras_documentos (fecha, id_proveedor, proveedor, ruc, tipo_comprobante, numero_comprobante, id_usuario)
        VALUES (r.fecha, r.id_proveedor, r.proveedor, LEFT(r.ruc, 11), r.tipo_comprobante, r.numero_comprobante, r.id_usuario)
        RETURNING id_documento INTO nuevo;
        UPDATE compras SET id_documento = nuevo WHERE id_compra = r.id_compra;
    END LOOP;
END $$;

-- ---------------------------------------------------------------------
-- 5. FOTOS LEÍDAS CON IA, REGISTROS SIN INTERNET, MÓDULOS NUEVOS
-- ---------------------------------------------------------------------
ALTER TABLE gastos ADD COLUMN IF NOT EXISTS id_respaldo_origen INTEGER REFERENCES respaldos(id_respaldo) ON DELETE SET NULL;

-- Cada registro enviado desde el celular lleva un código único: si llega dos veces, se guarda una sola
CREATE TABLE IF NOT EXISTS envios_offline (
    id_envio    VARCHAR(64) PRIMARY KEY,
    id_usuario  INTEGER REFERENCES usuarios(id_usuario) ON DELETE CASCADE,
    ruta        VARCHAR(200),
    ok          BOOLEAN NOT NULL,
    mensaje     TEXT,
    redirect    VARCHAR(300),
    creado_en   TIMESTAMP NOT NULL DEFAULT NOW()
);

INSERT INTO modulos (nombre_modulo, nombre_display, categoria, icono, ruta) VALUES
    ('tablero',  'Tablero de análisis', 'Finanzas', 'bi-bar-chart-line', '/tablero'),
    ('limpieza', 'Limpieza de datos',   'Sistema',  'bi-stars',          '/limpieza')
ON CONFLICT (nombre_modulo) DO NOTHING;

INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, TRUE, TRUE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol IN ('gerente_general', 'subgerente') AND m.nombre_modulo IN ('tablero', 'limpieza')
ON CONFLICT (id_rol, id_modulo) DO NOTHING;

INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, FALSE, FALSE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'contador' AND m.nombre_modulo = 'tablero'
ON CONFLICT (id_rol, id_modulo) DO NOTHING;

-- El encargado de campo registra las compras que hace en la zona
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, FALSE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'encargado_campo' AND m.nombre_modulo = 'compras'
ON CONFLICT (id_rol, id_modulo) DO UPDATE SET puede_ver = TRUE, puede_crear = TRUE;

COMMIT;
