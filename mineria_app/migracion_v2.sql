-- =====================================================================
-- MIGRACIÓN V2 — COMPAÑÍA MINERA CERRO BAYO S.R.L.
-- Ejecutar UNA VEZ sobre la base de datos actual (después de schema.sql).
-- Es idempotente: se puede volver a correr sin duplicar nada.
--
-- Agrega:
--   * Gastos por categoría, presupuestos, adelantos de dinero, viajes,
--     consumo diario y fotos de respaldo.
--   * Enlaces: producción → procesamiento → planta → venta → guía / factura,
--     compras → inventario → consumo, maquinaria → mantenimiento.
--   * Empleados con / sin seguro, rol de Recursos Humanos y bitácora ampliada.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 1. CATEGORÍAS DE GASTO Y LIBRO DE GASTOS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS categorias_gasto (
    id_categoria SERIAL PRIMARY KEY,
    codigo       VARCHAR(10) UNIQUE NOT NULL,
    nombre       VARCHAR(80) UNIQUE NOT NULL,
    descripcion  TEXT,
    orden        INTEGER NOT NULL DEFAULT 0,
    activo       BOOLEAN NOT NULL DEFAULT TRUE
);

-- (Si ya se corrió migracion_v3.sql, "COMB" se llama ahora "GASO" y no se vuelve a crear)
INSERT INTO categorias_gasto (codigo, nombre, descripcion, orden)
SELECT v.codigo, v.nombre, v.descripcion, v.orden FROM (VALUES
    ('ALI',   'Alimentos',                         'Víveres, verduras, carnes y abarrotes para el comedor', 1),
    ('COMB',  'Combustible (gasolina y petróleo)', 'Combustible de camionetas y viajes', 2),
    ('ALQ',   'Alquiler de camioneta',             'Alquiler de vehículos y cochera', 3),
    ('GAS',   'Gas',                               'Gas para cocina', 4),
    ('MAQ',   'Combustible para máquinas',         'Combustible de scoop, generador, compresora y equipos', 5),
    ('PLAN',  'Planilla sin seguro',               'Pagos a personal sin seguro (sueldos, jornales)', 6),
    ('TRANS', 'Transporte de mineral',             'Fletes de mineral a planta o al cliente', 7),
    ('MED',   'Medicinas',                         'Botiquín y medicinas para el personal', 8),
    ('OPE',   'Operaciones',                       'Materiales, explosivos, EPP, reparaciones, servicios y trámites', 9)
) AS v(codigo, nombre, descripcion, orden)
WHERE NOT (v.codigo = 'COMB' AND EXISTS (SELECT 1 FROM categorias_gasto WHERE codigo = 'GASO'))
ON CONFLICT (codigo) DO NOTHING;

CREATE TABLE IF NOT EXISTS gastos (
    id_gasto            SERIAL PRIMARY KEY,
    fecha               DATE NOT NULL,
    id_categoria        INTEGER NOT NULL REFERENCES categorias_gasto(id_categoria),
    subcategoria        VARCHAR(60),
    concepto            VARCHAR(200) NOT NULL,
    monto               NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (monto >= 0),
    moneda              VARCHAR(3) NOT NULL DEFAULT 'PEN',
    proveedor           VARCHAR(150),
    tipo_comprobante    VARCHAR(30),   -- Factura, Boleta, Nota de venta, N° operación, Recibo, Guía, Efectivo
    numero_comprobante  VARCHAR(40),
    lugar               VARCHAR(60) DEFAULT 'ECB',
    por_verificar       BOOLEAN NOT NULL DEFAULT FALSE,
    observacion         TEXT,
    origen              VARCHAR(20) NOT NULL DEFAULT 'manual',  -- manual | compra | mantenimiento | maquila
    fuente              VARCHAR(60),   -- de dónde salió el dato (ej. 'Cuaderno ECB 2026')
    id_compra           INTEGER,       -- FK agregada más abajo (compras ya existe)
    id_mantenimiento    INTEGER,
    id_procesamiento    INTEGER,
    id_usuario          INTEGER REFERENCES usuarios(id_usuario),
    creado_en           TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_gastos_fecha ON gastos(fecha);
CREATE INDEX IF NOT EXISTS ix_gastos_categoria ON gastos(id_categoria);

-- Presupuesto mensual por categoría ("presupuesto para operaciones")
CREATE TABLE IF NOT EXISTS presupuestos (
    id_presupuesto SERIAL PRIMARY KEY,
    periodo        VARCHAR(7) NOT NULL,   -- 'YYYY-MM'
    id_categoria   INTEGER NOT NULL REFERENCES categorias_gasto(id_categoria),
    monto          NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (monto >= 0),
    UNIQUE (periodo, id_categoria)
);

-- Dinero entregado para la operación (ej. adelantos de Ever Sosa)
CREATE TABLE IF NOT EXISTS adelantos (
    id_adelanto    SERIAL PRIMARY KEY,
    fecha          DATE NOT NULL,
    entregado_por  VARCHAR(120) NOT NULL,
    destino        VARCHAR(60) NOT NULL DEFAULT 'ECB',
    monto          NUMERIC(12,2) NOT NULL CHECK (monto > 0),
    moneda         VARCHAR(3) NOT NULL DEFAULT 'PEN',   -- PEN | USD
    medio          VARCHAR(40),
    observacion    TEXT,
    fuente         VARCHAR(60),
    id_usuario     INTEGER REFERENCES usuarios(id_usuario),
    creado_en      TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Bitácora de viajes de abastecimiento a la mina
CREATE TABLE IF NOT EXISTS viajes (
    id_viaje     SERIAL PRIMARY KEY,
    fecha        DATE NOT NULL,
    responsable  VARCHAR(120) NOT NULL,
    destino      VARCHAR(100) NOT NULL DEFAULT 'ECB',
    detalle      TEXT,          -- qué llevó / motivo
    vehiculo     VARCHAR(60),
    por_verificar BOOLEAN NOT NULL DEFAULT FALSE,
    fuente       VARCHAR(60),
    id_usuario   INTEGER REFERENCES usuarios(id_usuario),
    creado_en    TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Fotos y documentos de respaldo (cuaderno, comprobantes)
CREATE TABLE IF NOT EXISTS respaldos (
    id_respaldo   SERIAL PRIMARY KEY,
    titulo        VARCHAR(150) NOT NULL,
    descripcion   TEXT,
    archivo       VARCHAR(255) NOT NULL,     -- nombre del archivo dentro de static/uploads/respaldos
    modulo        VARCHAR(50) NOT NULL DEFAULT 'gastos',
    id_gasto      INTEGER REFERENCES gastos(id_gasto) ON DELETE SET NULL,
    id_usuario    INTEGER REFERENCES usuarios(id_usuario),
    fecha_subida  TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Las fotos se guardan dentro de la base (en Render el disco se borra al reiniciar)
ALTER TABLE respaldos ADD COLUMN IF NOT EXISTS contenido BYTEA;
ALTER TABLE respaldos ADD COLUMN IF NOT EXISTS tipo_mime VARCHAR(60);

-- ---------------------------------------------------------------------
-- 2. INVENTARIO, COMPRAS Y CONSUMO DIARIO
-- ---------------------------------------------------------------------
ALTER TABLE inventario ADD COLUMN IF NOT EXISTS costo_unitario NUMERIC(12,2) NOT NULL DEFAULT 0;
ALTER TABLE inventario ADD COLUMN IF NOT EXISTS stock_minimo   NUMERIC(12,2) NOT NULL DEFAULT 0;

ALTER TABLE compras ADD COLUMN IF NOT EXISTS id_item            INTEGER REFERENCES inventario(id_item);
ALTER TABLE compras ADD COLUMN IF NOT EXISTS id_categoria       INTEGER REFERENCES categorias_gasto(id_categoria);
ALTER TABLE compras ADD COLUMN IF NOT EXISTS subcategoria       VARCHAR(60);
ALTER TABLE compras ADD COLUMN IF NOT EXISTS unidad_medida      VARCHAR(20);
ALTER TABLE compras ADD COLUMN IF NOT EXISTS tipo_comprobante   VARCHAR(30);
ALTER TABLE compras ADD COLUMN IF NOT EXISTS numero_comprobante VARCHAR(40);

ALTER TABLE alimentacion ADD COLUMN IF NOT EXISTS menu TEXT;   -- lo que se cocinó

CREATE TABLE IF NOT EXISTS consumo_diario (
    id_consumo       SERIAL PRIMARY KEY,
    fecha            DATE NOT NULL,
    area             VARCHAR(30) NOT NULL,   -- comedor | mina | planta | maquinaria | campamento
    id_item          INTEGER NOT NULL REFERENCES inventario(id_item),
    cantidad         NUMERIC(12,2) NOT NULL CHECK (cantidad > 0),
    costo_unitario   NUMERIC(12,2) NOT NULL DEFAULT 0,
    id_alimentacion  INTEGER REFERENCES alimentacion(id_alimentacion) ON DELETE CASCADE,
    id_maquinaria    INTEGER REFERENCES maquinaria(id_maquinaria),
    id_responsable   INTEGER REFERENCES empleados(id_empleado),
    observacion      TEXT,
    id_usuario       INTEGER REFERENCES usuarios(id_usuario),
    creado_en        TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_consumo_fecha ON consumo_diario(fecha);

-- ---------------------------------------------------------------------
-- 3. CADENA OPERATIVA Y COMERCIAL
--    producción → procesamiento (lote) → planta (leyes) → venta → guía / factura
-- ---------------------------------------------------------------------
ALTER TABLE procesamiento        ADD COLUMN IF NOT EXISTS id_produccion    INTEGER REFERENCES produccion(id_produccion);
ALTER TABLE planta_procesamiento ADD COLUMN IF NOT EXISTS id_procesamiento INTEGER REFERENCES procesamiento(id_procesamiento);

ALTER TABLE ventas ADD COLUMN IF NOT EXISTS ruc_cliente      VARCHAR(11);
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS id_procesamiento INTEGER REFERENCES procesamiento(id_procesamiento);
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS fecha_transporte DATE;
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS punto_partida    VARCHAR(150);
ALTER TABLE ventas ADD COLUMN IF NOT EXISTS punto_llegada    VARCHAR(150);

ALTER TABLE facturacion ADD COLUMN IF NOT EXISTS id_venta INTEGER REFERENCES ventas(id_venta);
CREATE UNIQUE INDEX IF NOT EXISTS ux_facturacion_venta ON facturacion(id_venta) WHERE id_venta IS NOT NULL;

ALTER TABLE guias_remision ADD COLUMN IF NOT EXISTS id_venta        INTEGER REFERENCES ventas(id_venta);
ALTER TABLE guias_remision ADD COLUMN IF NOT EXISTS peso_toneladas  NUMERIC(12,2);
ALTER TABLE guias_remision ADD COLUMN IF NOT EXISTS mineral         VARCHAR(80);
ALTER TABLE guias_remision ADD COLUMN IF NOT EXISTS motivo_traslado VARCHAR(60);
ALTER TABLE guias_remision ADD COLUMN IF NOT EXISTS placa           VARCHAR(20);
ALTER TABLE guias_remision ADD COLUMN IF NOT EXISTS chofer          VARCHAR(100);
CREATE UNIQUE INDEX IF NOT EXISTS ux_guias_venta ON guias_remision(id_venta) WHERE id_venta IS NOT NULL;
UPDATE guias_remision SET peso_toneladas = ROUND(peso_total_kg / 1000.0, 2) WHERE peso_toneladas IS NULL;

-- ---------------------------------------------------------------------
-- 4. MAQUINARIA → MANTENIMIENTO
-- ---------------------------------------------------------------------
ALTER TABLE mantenimiento ADD COLUMN IF NOT EXISTS id_maquinaria INTEGER REFERENCES maquinaria(id_maquinaria);
ALTER TABLE mantenimiento ADD COLUMN IF NOT EXISTS horometro     NUMERIC(12,2);
-- Enlaza los mantenimientos antiguos cuyo texto de equipo coincide con un código o nombre
UPDATE mantenimiento mt SET id_maquinaria = mq.id_maquinaria
FROM maquinaria mq
WHERE mt.id_maquinaria IS NULL
  AND (LOWER(TRIM(mt.equipo)) = LOWER(mq.codigo) OR LOWER(TRIM(mt.equipo)) = LOWER(mq.nombre));

-- La fecha de último mantenimiento de cada equipo se pone al día con su historial
UPDATE maquinaria mq SET fecha_ultimo_mantenimiento = h.ultima
FROM (SELECT id_maquinaria, MAX(fecha) AS ultima FROM mantenimiento WHERE id_maquinaria IS NOT NULL GROUP BY id_maquinaria) h
WHERE h.id_maquinaria = mq.id_maquinaria
  AND h.ultima > COALESCE(mq.fecha_ultimo_mantenimiento, DATE '1900-01-01');

-- Claves foráneas de gastos hacia su origen
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_gastos_compra') THEN
        ALTER TABLE gastos ADD CONSTRAINT fk_gastos_compra
            FOREIGN KEY (id_compra) REFERENCES compras(id_compra) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_gastos_mantenimiento') THEN
        ALTER TABLE gastos ADD CONSTRAINT fk_gastos_mantenimiento
            FOREIGN KEY (id_mantenimiento) REFERENCES mantenimiento(id_mantenimiento) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_gastos_procesamiento') THEN
        ALTER TABLE gastos ADD CONSTRAINT fk_gastos_procesamiento
            FOREIGN KEY (id_procesamiento) REFERENCES procesamiento(id_procesamiento) ON DELETE CASCADE;
    END IF;
END $$;

-- ---------------------------------------------------------------------
-- 5. RRHH: EMPLEADOS CON / SIN SEGURO
-- ---------------------------------------------------------------------
ALTER TABLE empleados ADD COLUMN IF NOT EXISTS con_seguro BOOLEAN NOT NULL DEFAULT TRUE;

-- La boleta ya no calcula aporte pensionario ni EsSalud a quien no tiene seguro
CREATE OR REPLACE FUNCTION sp_generar_detalle_planilla(p_id_planilla INTEGER, p_id_empleado INTEGER)
RETURNS VOID AS $$
DECLARE
    v_periodo        VARCHAR(7);
    v_sueldo_base    NUMERIC(12,2);
    v_sistema        VARCHAR(20);
    v_con_seguro     BOOLEAN;
    v_horas          NUMERIC(8,2);
    v_bono           NUMERIC(12,2);
    v_aporte         NUMERIC(12,2);
    v_essalud        NUMERIC(12,2);
    v_neto           NUMERIC(12,2);
BEGIN
    SELECT periodo INTO v_periodo FROM planillas WHERE id_planilla = p_id_planilla;
    SELECT salario_base, sistema_pension, con_seguro INTO v_sueldo_base, v_sistema, v_con_seguro
    FROM empleados WHERE id_empleado = p_id_empleado AND estado = 'activo';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'El empleado % no existe o no está activo; no puede ir en planilla', p_id_empleado;
    END IF;

    SELECT COALESCE(SUM(horas_trabajadas), 0) INTO v_horas
    FROM asistencia
    WHERE id_empleado = p_id_empleado
      AND TO_CHAR(fecha, 'YYYY-MM') = v_periodo;

    v_bono := 0;

    IF v_con_seguro AND v_sistema IN ('afp', 'onp') THEN
        v_aporte := ROUND(v_sueldo_base * 0.13, 2);
    ELSE
        v_aporte := 0;
    END IF;

    IF v_con_seguro THEN
        v_essalud := ROUND(v_sueldo_base * 0.09, 2);
    ELSE
        v_essalud := 0;
    END IF;

    v_neto := (v_sueldo_base + v_bono) - v_aporte;

    INSERT INTO detalle_planilla
        (id_planilla, id_empleado, sueldo_base, horas_trabajadas_periodo, bono_produccion,
         aporte_pensionario, essalud_empleador, sueldo_neto)
    VALUES
        (p_id_planilla, p_id_empleado, v_sueldo_base, v_horas, v_bono, v_aporte, v_essalud, v_neto)
    ON CONFLICT (id_planilla, id_empleado) DO UPDATE
    SET sueldo_base = EXCLUDED.sueldo_base,
        horas_trabajadas_periodo = EXCLUDED.horas_trabajadas_periodo,
        bono_produccion = EXCLUDED.bono_produccion,
        aporte_pensionario = EXCLUDED.aporte_pensionario,
        essalud_empleador = EXCLUDED.essalud_empleador,
        sueldo_neto = EXCLUDED.sueldo_neto;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------
-- 6. AUDITORÍA AMPLIADA
-- ---------------------------------------------------------------------
ALTER TABLE auditoria_logs ADD COLUMN IF NOT EXISTS modulo    VARCHAR(50);
ALTER TABLE auditoria_logs ADD COLUMN IF NOT EXISTS resultado VARCHAR(20);   -- ok | error | info
ALTER TABLE auditoria_logs ADD COLUMN IF NOT EXISTS ip        VARCHAR(45);
CREATE INDEX IF NOT EXISTS ix_auditoria_fecha ON auditoria_logs(fecha_hora);

-- ---------------------------------------------------------------------
-- 7. PASAR LO YA REGISTRADO AL LIBRO DE GASTOS (para que Costos no lo pierda)
-- ---------------------------------------------------------------------
INSERT INTO gastos (fecha, id_categoria, subcategoria, concepto, monto, proveedor, origen, id_compra)
SELECT c.fecha,
       (SELECT id_categoria FROM categorias_gasto WHERE codigo =
            CASE LOWER(COALESCE(c.categoria, ''))
                 WHEN 'combustible' THEN 'MAQ'
                 WHEN 'alimentos'   THEN 'ALI'
                 ELSE 'OPE' END),
       INITCAP(COALESCE(c.categoria, 'Compras')),
       COALESCE(c.descripcion, 'Compra'), c.total, c.proveedor, 'compra', c.id_compra
FROM compras c
WHERE NOT EXISTS (SELECT 1 FROM gastos g WHERE g.id_compra = c.id_compra);

INSERT INTO gastos (fecha, id_categoria, subcategoria, concepto, monto, origen, id_mantenimiento)
SELECT m.fecha, (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'OPE'),
       'Mantenimiento', 'Mantenimiento ' || COALESCE(m.tipo_mantenimiento, '') || ': ' || m.equipo,
       m.costo, 'mantenimiento', m.id_mantenimiento
FROM mantenimiento m
WHERE m.costo > 0 AND NOT EXISTS (SELECT 1 FROM gastos g WHERE g.id_mantenimiento = m.id_mantenimiento);

INSERT INTO gastos (fecha, id_categoria, subcategoria, concepto, monto, proveedor, origen, id_procesamiento)
SELECT p.fecha, (SELECT id_categoria FROM categorias_gasto WHERE codigo = 'OPE'),
       'Maquila', 'Maquila lote ' || COALESCE(p.lote_origen, p.id_procesamiento::text),
       p.costo_maquila, p.planta_concentradora, 'maquila', p.id_procesamiento
FROM procesamiento p
WHERE p.costo_maquila > 0 AND NOT EXISTS (SELECT 1 FROM gastos g WHERE g.id_procesamiento = p.id_procesamiento);

-- ---------------------------------------------------------------------
-- 8. NUEVOS MÓDULOS, ROL DE RECURSOS HUMANOS Y PERMISOS
-- ---------------------------------------------------------------------
INSERT INTO modulos (nombre_modulo, nombre_display, categoria, icono, ruta) VALUES
    ('gastos',         'Gastos y presupuesto',  'Finanzas',  'bi-wallet2',        '/gastos'),
    ('consumo_diario', 'Consumo diario',        'Logística', 'bi-journal-check',  '/consumo_diario'),
    ('viajes',         'Viajes a la mina',      'Logística', 'bi-signpost-split', '/viajes')
ON CONFLICT (nombre_modulo) DO NOTHING;

-- Nombres con tildes para el menú (no cambia la clave interna nombre_modulo)
UPDATE modulos m SET nombre_display = v.nombre
FROM (VALUES ('produccion', 'Producción'), ('planilla', 'Planilla'), ('procesamiento', 'Procesamiento'),
             ('asistencia', 'Asistencia'), ('ventas', 'Ventas y despacho'), ('empleados', 'Empleados'),
             ('compras', 'Compras'), ('maquinaria', 'Maquinaria'), ('voladuras', 'Voladuras'), ('costos', 'Costos'),
             ('facturacion', 'Facturación'), ('mantenimiento', 'Mantenimiento'), ('inventario', 'Inventario'),
             ('planta_procesamiento', 'Planta (leyes)'), ('auditoria', 'Auditoría y logs'),
             ('seguridad', 'Seguridad'), ('guias_remision', 'Guías de remisión')) AS v(clave, nombre)
WHERE m.nombre_modulo = v.clave AND m.nombre_display IS NULL;

INSERT INTO roles (nombre_rol) VALUES ('recursos_humanos') ON CONFLICT (nombre_rol) DO NOTHING;

-- Gerente General y Subgerente: todo, incluidos los módulos nuevos
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, TRUE, TRUE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol IN ('gerente_general', 'subgerente')
ON CONFLICT (id_rol, id_modulo) DO UPDATE
SET puede_ver = TRUE, puede_crear = TRUE, puede_editar = TRUE, puede_eliminar = TRUE;

-- Contador: gastos (ver, crear, editar) y viajes (ver)
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, TRUE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'contador' AND m.nombre_modulo = 'gastos'
ON CONFLICT (id_rol, id_modulo) DO NOTHING;

INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, FALSE, FALSE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'contador' AND m.nombre_modulo IN ('viajes', 'inventario')
ON CONFLICT (id_rol, id_modulo) DO NOTHING;

-- Encargado de campo: registra gastos del día, consumo diario y viajes
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, FALSE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'encargado_campo' AND m.nombre_modulo IN ('gastos', 'consumo_diario', 'viajes')
ON CONFLICT (id_rol, id_modulo) DO NOTHING;

-- Supervisor: consumo diario y viajes
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, TRUE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'supervisor' AND m.nombre_modulo IN ('consumo_diario', 'viajes')
ON CONFLICT (id_rol, id_modulo) DO NOTHING;

-- Recursos Humanos: personal, asistencia, planilla y comedor
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, TRUE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'recursos_humanos'
  AND m.nombre_modulo IN ('empleados', 'asistencia', 'planilla', 'alimentacion')
ON CONFLICT (id_rol, id_modulo) DO NOTHING;

-- ---------------------------------------------------------------------
-- 9. RELACIONES COMPLETAS: catálogos de clientes y proveedores, zonas,
--    responsables y equipos. Ninguna tabla queda aislada.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS catalogo_clientes (
    id_cliente    SERIAL PRIMARY KEY,
    razon_social  VARCHAR(150) NOT NULL,
    ruc           VARCHAR(11) UNIQUE NOT NULL CHECK (ruc ~ '^(10|15|16|17|20)[0-9]{9}$'),
    direccion     VARCHAR(200),
    creado_en     TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS catalogo_proveedores (
    id_proveedor  SERIAL PRIMARY KEY,
    razon_social  VARCHAR(150) NOT NULL,
    ruc           VARCHAR(11) UNIQUE CHECK (ruc IS NULL OR ruc ~ '^(10|15|16|17|20)[0-9]{9}$'),
    telefono      VARCHAR(20),
    creado_en     TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_proveedor_nombre ON catalogo_proveedores (UPPER(TRIM(razon_social)));

ALTER TABLE ventas               ADD COLUMN IF NOT EXISTS id_cliente    INTEGER REFERENCES catalogo_clientes(id_cliente);
ALTER TABLE compras              ADD COLUMN IF NOT EXISTS id_proveedor  INTEGER REFERENCES catalogo_proveedores(id_proveedor);
ALTER TABLE gastos               ADD COLUMN IF NOT EXISTS id_proveedor  INTEGER REFERENCES catalogo_proveedores(id_proveedor);
ALTER TABLE gastos               ADD COLUMN IF NOT EXISTS id_empleado   INTEGER REFERENCES empleados(id_empleado);
ALTER TABLE voladuras            ADD COLUMN IF NOT EXISTS id_zona       INTEGER REFERENCES zonas(id_zona);
ALTER TABLE consumo_diario       ADD COLUMN IF NOT EXISTS id_voladura   INTEGER REFERENCES voladuras(id_voladura) ON DELETE CASCADE;
ALTER TABLE viajes               ADD COLUMN IF NOT EXISTS id_empleado   INTEGER REFERENCES empleados(id_empleado);
ALTER TABLE respaldos            ADD COLUMN IF NOT EXISTS id_viaje      INTEGER REFERENCES viajes(id_viaje) ON DELETE SET NULL;
ALTER TABLE seguridad_incidentes ADD COLUMN IF NOT EXISTS id_zona       INTEGER REFERENCES zonas(id_zona);
ALTER TABLE seguridad_incidentes ADD COLUMN IF NOT EXISTS id_empleado   INTEGER REFERENCES empleados(id_empleado);
ALTER TABLE seguridad_incidentes ADD COLUMN IF NOT EXISTS id_maquinaria INTEGER REFERENCES maquinaria(id_maquinaria);
ALTER TABLE seguridad_incidentes ADD COLUMN IF NOT EXISTS id_usuario    INTEGER REFERENCES usuarios(id_usuario);

-- Clientes a partir de las ventas que ya tienen RUC válido
INSERT INTO catalogo_clientes (razon_social, ruc)
SELECT DISTINCT ON (v.ruc_cliente) TRIM(v.cliente), v.ruc_cliente
FROM ventas v
WHERE v.ruc_cliente ~ '^(10|15|16|17|20)[0-9]{9}$'
ORDER BY v.ruc_cliente, v.fecha DESC
ON CONFLICT (ruc) DO NOTHING;
UPDATE ventas v SET id_cliente = c.id_cliente
FROM catalogo_clientes c WHERE v.id_cliente IS NULL AND c.ruc = v.ruc_cliente;

-- Proveedores a partir de compras y gastos ya registrados
INSERT INTO catalogo_proveedores (razon_social, ruc)
SELECT DISTINCT ON (UPPER(TRIM(c.proveedor))) TRIM(c.proveedor),
       CASE WHEN c.ruc ~ '^(10|15|16|17|20)[0-9]{9}$' THEN c.ruc END
FROM compras c
WHERE COALESCE(TRIM(c.proveedor), '') <> ''
ORDER BY UPPER(TRIM(c.proveedor)), (c.ruc ~ '^(10|15|16|17|20)[0-9]{9}$') DESC NULLS LAST
ON CONFLICT DO NOTHING;
INSERT INTO catalogo_proveedores (razon_social)
SELECT DISTINCT TRIM(c.proveedor) FROM compras c
WHERE COALESCE(TRIM(c.proveedor), '') <> ''
ON CONFLICT DO NOTHING;
INSERT INTO catalogo_proveedores (razon_social)
SELECT DISTINCT TRIM(g.proveedor) FROM gastos g
WHERE COALESCE(TRIM(g.proveedor), '') <> ''
ON CONFLICT DO NOTHING;
UPDATE compras c SET id_proveedor = p.id_proveedor FROM catalogo_proveedores p
WHERE c.id_proveedor IS NULL AND UPPER(TRIM(c.proveedor)) = UPPER(TRIM(p.razon_social));
UPDATE gastos g SET id_proveedor = p.id_proveedor FROM catalogo_proveedores p
WHERE g.id_proveedor IS NULL AND UPPER(TRIM(g.proveedor)) = UPPER(TRIM(p.razon_social));

-- Voladuras antiguas: enlaza la zona si el texto coincide con su nombre
UPDATE voladuras v SET id_zona = z.id_zona FROM zonas z
WHERE v.id_zona IS NULL AND LOWER(TRIM(v.labor_zona)) = LOWER(TRIM(z.nombre));

-- Viajes: enlaza al empleado cuando el nombre coincide con un único empleado
UPDATE viajes v SET id_empleado = e.id_empleado FROM empleados e
WHERE v.id_empleado IS NULL
  AND (LOWER(TRIM(v.responsable)) = LOWER(TRIM(e.nombres))
       OR LOWER(TRIM(v.responsable)) = LOWER(TRIM(e.nombres || ' ' || e.apellidos)))
  AND (SELECT COUNT(*) FROM empleados e2
       WHERE LOWER(TRIM(v.responsable)) IN (LOWER(TRIM(e2.nombres)), LOWER(TRIM(e2.nombres || ' ' || e2.apellidos)))) = 1;

COMMIT;
