-- =====================================================================
-- COMPAÑÍA MINERA CERRO BAYO S.R.L. — Esquema de Base de Datos
-- Reconciliado 1:1 contra las consultas SQL reales de app.py / auth.py / helpers.py
-- =====================================================================

-- ---------------------------------------------------------------------
-- SEGURIDAD: ROLES, MÓDULOS Y PERMISOS
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS roles (
    id_rol      SERIAL PRIMARY KEY,
    nombre_rol  VARCHAR(50) UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS modulos (
    id_modulo     SERIAL PRIMARY KEY,
    nombre_modulo VARCHAR(50) UNIQUE NOT NULL,  -- clave usada por @requerir_permiso(...), NO cambiar
    nombre_display VARCHAR(50),                 -- nombre "bonito" mostrado en el menú (opcional)
    categoria     VARCHAR(50) NOT NULL,
    icono         VARCHAR(50) DEFAULT 'bi-circle',
    ruta          VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS permisos_modulo (
    id_rol         INTEGER NOT NULL REFERENCES roles(id_rol) ON DELETE CASCADE,
    id_modulo      INTEGER NOT NULL REFERENCES modulos(id_modulo) ON DELETE CASCADE,
    puede_ver      BOOLEAN NOT NULL DEFAULT FALSE,
    puede_crear    BOOLEAN NOT NULL DEFAULT FALSE,
    puede_editar   BOOLEAN NOT NULL DEFAULT FALSE,
    puede_eliminar BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (id_rol, id_modulo)
);

-- ---------------------------------------------------------------------
-- RRHH: EMPLEADOS Y USUARIOS
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS empleados (
    id_empleado      SERIAL PRIMARY KEY,
    dni              VARCHAR(15) UNIQUE NOT NULL,
    nombres          VARCHAR(100) NOT NULL,
    apellidos        VARCHAR(100) NOT NULL,
    cargo            VARCHAR(100),
    salario_base     NUMERIC(12,2) NOT NULL DEFAULT 0,
    sistema_pension  VARCHAR(20) DEFAULT 'ninguno',  -- 'afp' | 'onp' | 'ninguno'
    afp_nombre       VARCHAR(50),
    id_rol           INTEGER REFERENCES roles(id_rol),
    estado           VARCHAR(20) NOT NULL DEFAULT 'activo'  -- 'activo' | 'inactivo'
);

CREATE TABLE IF NOT EXISTS usuarios (
    id_usuario     SERIAL PRIMARY KEY,
    id_empleado    INTEGER NOT NULL REFERENCES empleados(id_empleado) ON DELETE CASCADE,
    username       VARCHAR(50) UNIQUE NOT NULL,
    password_hash  VARCHAR(255) NOT NULL,
    activo         BOOLEAN NOT NULL DEFAULT TRUE
);

-- ---------------------------------------------------------------------
-- OPERACIONES: ZONAS, PRODUCCIÓN, ASISTENCIA, ALIMENTACIÓN
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS zonas (
    id_zona  SERIAL PRIMARY KEY,
    nombre   VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS produccion (
    id_produccion       SERIAL PRIMARY KEY,
    fecha               DATE NOT NULL,
    id_zona             INTEGER REFERENCES zonas(id_zona),
    turno               VARCHAR(20) NOT NULL,
    toneladas_extraidas NUMERIC(12,2) NOT NULL DEFAULT 0,
    id_registrado_por   INTEGER REFERENCES usuarios(id_usuario)
);

CREATE TABLE IF NOT EXISTS asistencia (
    id_asistencia    SERIAL PRIMARY KEY,
    id_empleado      INTEGER NOT NULL REFERENCES empleados(id_empleado) ON DELETE CASCADE,
    fecha            DATE NOT NULL,
    turno            VARCHAR(20) NOT NULL,
    hora_entrada     TIME,
    hora_salida      TIME,
    horas_trabajadas NUMERIC(6,2),
    UNIQUE (id_empleado, fecha, turno)
);

-- Calcula automáticamente las horas trabajadas cuando se registra la hora de salida
CREATE OR REPLACE FUNCTION fn_calcular_horas_trabajadas()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.hora_entrada IS NOT NULL AND NEW.hora_salida IS NOT NULL THEN
        NEW.horas_trabajadas := ROUND(
            EXTRACT(EPOCH FROM (NEW.hora_salida - NEW.hora_entrada)) / 3600.0, 2
        );
        IF NEW.horas_trabajadas < 0 THEN
            NEW.horas_trabajadas := NEW.horas_trabajadas + 24;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_calcular_horas ON asistencia;
CREATE TRIGGER trg_calcular_horas
    BEFORE INSERT OR UPDATE ON asistencia
    FOR EACH ROW EXECUTE FUNCTION fn_calcular_horas_trabajadas();

CREATE TABLE IF NOT EXISTS alimentacion (
    id_alimentacion   SERIAL PRIMARY KEY,
    fecha             DATE NOT NULL,
    tipo_comida       VARCHAR(30) NOT NULL,  -- desayuno / almuerzo / cena
    cantidad_personas INTEGER NOT NULL DEFAULT 0,
    costo             NUMERIC(10,2) NOT NULL DEFAULT 0,
    id_responsable    INTEGER REFERENCES empleados(id_empleado)
);

-- ---------------------------------------------------------------------
-- PLANILLA Y NÓMINA
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS planillas (
    id_planilla       SERIAL PRIMARY KEY,
    periodo           VARCHAR(7) UNIQUE NOT NULL,  -- formato 'YYYY-MM'
    estado            VARCHAR(20) NOT NULL DEFAULT 'generada',
    fecha_generacion  TIMESTAMP NOT NULL DEFAULT NOW(),
    id_generado_por   INTEGER REFERENCES usuarios(id_usuario)
);

CREATE TABLE IF NOT EXISTS detalle_planilla (
    id_detalle              SERIAL PRIMARY KEY,
    id_planilla             INTEGER NOT NULL REFERENCES planillas(id_planilla) ON DELETE CASCADE,
    id_empleado             INTEGER NOT NULL REFERENCES empleados(id_empleado) ON DELETE CASCADE,
    sueldo_base             NUMERIC(12,2) NOT NULL DEFAULT 0,
    horas_trabajadas_periodo NUMERIC(8,2) NOT NULL DEFAULT 0,
    bono_produccion         NUMERIC(12,2) NOT NULL DEFAULT 0,
    aporte_pensionario      NUMERIC(12,2) NOT NULL DEFAULT 0,
    essalud_empleador       NUMERIC(12,2) NOT NULL DEFAULT 0,
    sueldo_neto             NUMERIC(12,2) NOT NULL DEFAULT 0,
    UNIQUE (id_planilla, id_empleado)
);

-- Procedimiento que calcula la boleta de un empleado para un período dado.
-- Tasas referenciales Perú: AFP ~13% (comisión+seguro incl.), ONP 13%, EsSalud empleador 9%.
CREATE OR REPLACE FUNCTION sp_generar_detalle_planilla(p_id_planilla INTEGER, p_id_empleado INTEGER)
RETURNS VOID AS $$
DECLARE
    v_periodo        VARCHAR(7);
    v_sueldo_base    NUMERIC(12,2);
    v_sistema        VARCHAR(20);
    v_horas          NUMERIC(8,2);
    v_bono           NUMERIC(12,2);
    v_aporte         NUMERIC(12,2);
    v_essalud        NUMERIC(12,2);
    v_neto           NUMERIC(12,2);
BEGIN
    SELECT periodo INTO v_periodo FROM planillas WHERE id_planilla = p_id_planilla;
    SELECT salario_base, sistema_pension INTO v_sueldo_base, v_sistema
    FROM empleados WHERE id_empleado = p_id_empleado;

    -- Horas trabajadas registradas en el mes del período
    SELECT COALESCE(SUM(horas_trabajadas), 0) INTO v_horas
    FROM asistencia
    WHERE id_empleado = p_id_empleado
      AND TO_CHAR(fecha, 'YYYY-MM') = v_periodo;

    -- Bono de producción: participación proporcional simple (referencial)
    v_bono := 0;

    IF v_sistema = 'afp' THEN
        v_aporte := ROUND(v_sueldo_base * 0.13, 2);
    ELSIF v_sistema = 'onp' THEN
        v_aporte := ROUND(v_sueldo_base * 0.13, 2);
    ELSE
        v_aporte := 0;
    END IF;

    v_essalud := ROUND(v_sueldo_base * 0.09, 2);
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
-- PROCESAMIENTO / PLANTA (MULTI-MINERAL Cu, Au, Ag, Zn)
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS procesamiento (
    id_procesamiento     SERIAL PRIMARY KEY,
    planta_concentradora VARCHAR(100),
    lote_origen          VARCHAR(50),
    fecha                DATE NOT NULL,
    tm_procesadas        NUMERIC(12,2) NOT NULL DEFAULT 0,
    concentrado_kg       NUMERIC(12,2) NOT NULL DEFAULT 0,
    costo_maquila        NUMERIC(12,2) NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS planta_procesamiento (
    id_planta              SERIAL PRIMARY KEY,
    fecha                  DATE NOT NULL,
    toneladas_procesadas   NUMERIC(12,2) NOT NULL DEFAULT 0,
    ley_cobre              NUMERIC(8,4) DEFAULT 0,
    ley_oro                NUMERIC(8,4) DEFAULT 0,
    ley_plata              NUMERIC(8,4) DEFAULT 0,
    ley_zinc               NUMERIC(8,4) DEFAULT 0,
    concentrado_producido  NUMERIC(12,2) DEFAULT 0
);

-- ---------------------------------------------------------------------
-- COMERCIAL: VENTAS, COMPRAS, FACTURACIÓN, GUÍAS DE REMISIÓN
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS ventas (
    id_venta       SERIAL PRIMARY KEY,
    fecha          DATE NOT NULL,
    cliente        VARCHAR(150) NOT NULL,
    mineral        VARCHAR(80) NOT NULL,
    toneladas      NUMERIC(12,2) NOT NULL DEFAULT 0,
    precio_tm      NUMERIC(12,2) NOT NULL DEFAULT 0,
    total          NUMERIC(14,2) NOT NULL DEFAULT 0,
    guia_remision  VARCHAR(50),
    placa          VARCHAR(20),
    chofer         VARCHAR(100),
    id_usuario     INTEGER REFERENCES usuarios(id_usuario)
);

CREATE TABLE IF NOT EXISTS compras (
    id_compra        SERIAL PRIMARY KEY,
    fecha            DATE NOT NULL,
    proveedor        VARCHAR(150) NOT NULL,
    ruc              VARCHAR(20),
    categoria        VARCHAR(50),
    descripcion      TEXT,
    cantidad         NUMERIC(12,2) NOT NULL DEFAULT 0,
    precio_unitario  NUMERIC(12,2) NOT NULL DEFAULT 0,
    total            NUMERIC(14,2) NOT NULL DEFAULT 0,
    id_usuario       INTEGER REFERENCES usuarios(id_usuario)
);

CREATE TABLE IF NOT EXISTS facturacion (
    id_factura      SERIAL PRIMARY KEY,
    numero_factura  VARCHAR(30) NOT NULL,
    cliente         VARCHAR(150) NOT NULL,
    ruc             VARCHAR(20),
    fecha           DATE NOT NULL,
    monto_total     NUMERIC(14,2) NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS guias_remision (
    id_guia           SERIAL PRIMARY KEY,
    numero_guia       VARCHAR(30) NOT NULL,
    fecha_traslado    DATE NOT NULL,
    destinatario      VARCHAR(150) NOT NULL,
    ruc_destinatario  VARCHAR(20),
    punto_partida     VARCHAR(150),
    punto_llegada     VARCHAR(150),
    peso_total_kg     NUMERIC(12,2) NOT NULL DEFAULT 0
);

-- ---------------------------------------------------------------------
-- ACTIVOS: MAQUINARIA, MANTENIMIENTO, INVENTARIO
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS maquinaria (
    id_maquinaria               SERIAL PRIMARY KEY,
    codigo                      VARCHAR(30) UNIQUE NOT NULL,
    nombre                      VARCHAR(100) NOT NULL,
    tipo                        VARCHAR(50),
    horometro_actual            NUMERIC(12,2) DEFAULT 0,
    estado                      VARCHAR(30) DEFAULT 'operativo',
    fecha_ultimo_mantenimiento  DATE
);

CREATE TABLE IF NOT EXISTS mantenimiento (
    id_mantenimiento    SERIAL PRIMARY KEY,
    equipo               VARCHAR(100) NOT NULL,
    tipo_mantenimiento   VARCHAR(50),
    descripcion          TEXT,
    costo                NUMERIC(12,2) NOT NULL DEFAULT 0,
    fecha                DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS inventario (
    id_item        SERIAL PRIMARY KEY,
    codigo_item    VARCHAR(30) UNIQUE NOT NULL,
    nombre_item    VARCHAR(150) NOT NULL,
    categoria      VARCHAR(50),
    stock_actual   NUMERIC(12,2) NOT NULL DEFAULT 0,
    unidad_medida  VARCHAR(20)
);

-- ---------------------------------------------------------------------
-- VOLADURAS, SEGURIDAD Y AUDITORÍA
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS voladuras (
    id_voladura           SERIAL PRIMARY KEY,
    fecha                 DATE NOT NULL,
    labor_zona            VARCHAR(100),
    taladros_perforados   INTEGER DEFAULT 0,
    taladros_disparados   INTEGER DEFAULT 0,
    tonelaje_estimado     NUMERIC(12,2) DEFAULT 0,
    id_usuario            INTEGER REFERENCES usuarios(id_usuario)
);

CREATE TABLE IF NOT EXISTS seguridad_incidentes (
    id_incidente   SERIAL PRIMARY KEY,
    fecha          DATE NOT NULL,
    tipo           VARCHAR(80),
    descripcion    TEXT,
    nivel_riesgo   VARCHAR(20)  -- bajo / medio / alto / critico
);

CREATE TABLE IF NOT EXISTS auditoria_logs (
    id_log       SERIAL PRIMARY KEY,
    id_usuario   INTEGER REFERENCES usuarios(id_usuario),
    accion       VARCHAR(255) NOT NULL,
    fecha_hora   TIMESTAMP NOT NULL DEFAULT NOW()
);

-- =====================================================================
-- DATOS SEMILLA: ROLES, MÓDULOS, PERMISOS Y ZONAS
-- =====================================================================

INSERT INTO roles (nombre_rol) VALUES
    ('gerente_general'), ('subgerente'), ('contador'), ('supervisor'), ('obrero'), ('encargado_campo')
ON CONFLICT (nombre_rol) DO NOTHING;

INSERT INTO zonas (nombre) VALUES
    ('Zona Norte'), ('Zona Sur'), ('Tajo Principal'), ('Socavón 3')
ON CONFLICT DO NOTHING;

-- nombre_modulo debe calzar EXACTO con el primer argumento de @requerir_permiso(...) en app.py
INSERT INTO modulos (nombre_modulo, nombre_display, categoria, icono, ruta) VALUES
    ('produccion',            NULL,       'Operaciones',  'bi-graph-up-arrow',  '/produccion'),
    ('planilla',              NULL,       'RRHH',         'bi-cash-coin',       '/planilla'),
    ('procesamiento',         NULL,       'Operaciones',  'bi-gear-fill',       '/procesamiento'),
    ('asistencia',            NULL,       'RRHH',         'bi-clock-history',   '/asistencia'),
    ('alimentacion',          'Comedor',  'RRHH',         'bi-cup-hot-fill',    '/alimentacion'),
    ('ventas',                NULL,       'Comercial',    'bi-truck',           '/ventas'),
    ('empleados',             NULL,       'RRHH',         'bi-people-fill',     '/empleados'),
    ('compras',               NULL,       'Logística',    'bi-cart-fill',       '/compras'),
    ('maquinaria',            NULL,       'Activos',      'bi-truck-front-fill','/maquinaria'),
    ('voladuras',             NULL,       'Operaciones',  'bi-fire',            '/voladuras'),
    ('costos',                NULL,       'Finanzas',     'bi-calculator-fill', '/costos'),
    ('facturacion',           NULL,       'Comercial',    'bi-receipt',         '/facturacion'),
    ('mantenimiento',         NULL,       'Activos',      'bi-tools',           '/mantenimiento'),
    ('inventario',            NULL,       'Logística',    'bi-box-seam-fill',   '/inventario'),
    ('planta_procesamiento',  NULL,       'Operaciones',  'bi-diagram-3-fill',  '/planta_procesamiento'),
    ('auditoria',             NULL,       'Seguridad',    'bi-clipboard-data',  '/auditoria'),
    ('seguridad',             NULL,       'Seguridad',    'bi-shield-exclamation', '/seguridad'),
    ('guias_remision',        NULL,       'Comercial',    'bi-file-earmark-text-fill', '/guias_remision')
ON CONFLICT (nombre_modulo) DO NOTHING;

-- Gerente General y Subgerente: acceso total a todos los módulos
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, TRUE, TRUE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol IN ('gerente_general', 'subgerente')
ON CONFLICT (id_rol, id_modulo) DO UPDATE
SET puede_ver = TRUE, puede_crear = TRUE, puede_editar = TRUE, puede_eliminar = TRUE;

-- Contador: ve y registra movimientos financieros, sin editar/borrar,
-- sin acceso a maquinaria/mantenimiento/seguridad/auditoría
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, FALSE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'contador'
  AND m.nombre_modulo IN ('planilla', 'costos', 'facturacion', 'compras', 'ventas', 'guias_remision')
ON CONFLICT (id_rol, id_modulo) DO UPDATE
SET puede_ver = TRUE, puede_crear = TRUE, puede_editar = FALSE, puede_eliminar = FALSE;

-- Contador: también puede crear y editar empleados (a cargo de RRHH/planilla)
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, TRUE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'contador' AND m.nombre_modulo = 'empleados'
ON CONFLICT (id_rol, id_modulo) DO UPDATE
SET puede_ver = TRUE, puede_crear = TRUE, puede_editar = TRUE, puede_eliminar = FALSE;

-- Encargado de campo: asistencia y alimentación/comedor con edición (para corregir el día),
-- producción solo para agregar datos, sin editar ni borrar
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

-- Supervisor: módulos operativos de campo
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, TRUE, TRUE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'supervisor'
  AND m.nombre_modulo IN ('produccion', 'procesamiento', 'asistencia', 'alimentacion', 'maquinaria',
                            'voladuras', 'mantenimiento', 'inventario', 'planta_procesamiento', 'seguridad')
ON CONFLICT (id_rol, id_modulo) DO NOTHING;

-- Obrero: solo su propia asistencia
INSERT INTO permisos_modulo (id_rol, id_modulo, puede_ver, puede_crear, puede_editar, puede_eliminar)
SELECT r.id_rol, m.id_modulo, TRUE, FALSE, FALSE, FALSE
FROM roles r CROSS JOIN modulos m
WHERE r.nombre_rol = 'obrero' AND m.nombre_modulo = 'asistencia'
ON CONFLICT (id_rol, id_modulo) DO NOTHING;
