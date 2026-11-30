-- =====================================================================
-- DATOS DEL CUADERNO "GASTOS EN ECB - 2026" (transcritos de las fotos)
-- Ejecutar DESPUÉS de migracion_v2.sql. No duplica si se corre dos veces.
--
-- Los registros con por_verificar = TRUE tienen una cifra, un número de
-- comprobante o un nombre poco legible en el cuaderno, o no tienen monto.
-- Revísalos en el módulo Gastos (filtro "Por verificar") y corrígelos.
-- La línea tachada "Víveres, etc. 299.00 (17/11/26)" no se cargó.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- GASTOS (montos en soles)
-- ---------------------------------------------------------------------
INSERT INTO gastos (fecha, id_categoria, subcategoria, concepto, monto, proveedor,
                    tipo_comprobante, numero_comprobante, por_verificar, observacion, fuente)
SELECT v.fecha::date, c.id_categoria, v.subcat, v.concepto, v.monto, v.proveedor,
       v.tipo, v.numero, v.verificar, v.obs, 'Cuaderno ECB 2026'
FROM (VALUES
 ('2026-11-03','GAS', NULL,                    'Gas para cocina',                                260.00, NULL,        NULL,              NULL,       FALSE, NULL),
 ('2026-11-03','COMB','Camioneta',             'Combustible para camioneta',                     390.00, NULL,        'Factura',         '27294',    FALSE, NULL),
 ('2026-11-03','MAQ', 'Generador',             'Gasolina para generador',                        267.00, NULL,        'Factura',         '27293',    FALSE, NULL),
 ('2026-11-04','ALQ', NULL,                    'Alquiler de camioneta',                          455.50, NULL,        NULL,              NULL,       FALSE, NULL),
 ('2026-11-05','MED', NULL,                    'Pastilla para la mina',                           18.00, NULL,        NULL,              NULL,       TRUE,  'Confirmar si es medicina u otro insumo'),
 ('2026-11-04','ALI', 'Víveres',               'Víveres y verduras',                            1552.50, NULL,        'Nota de venta',   '01708579', TRUE,  'N° de nota de venta poco legible'),
 ('2026-11-05','OPE', 'EPP',                   'EPPs Sayexa',                                    737.00, 'Sayexa',    'Factura',         '146',      FALSE, NULL),
 ('2026-11-04','COMB','Petróleo',              'Petróleo',                                       133.01, NULL,        'Factura',         '69428',    FALSE, NULL),
 ('2026-11-10','OPE', 'Materiales',            'Materiales p.',                                 2000.00, NULL,        'N° operación',    '03464757', FALSE, NULL),
 ('2026-11-11','OPE', 'Materiales',            'Materiales p. (conectores)',                    2000.00, NULL,        'N° operación',    '04280537', FALSE, NULL),
 ('2026-11-11','OPE', 'Reparaciones',          'Reparación de chancadora',                      7000.00, NULL,        NULL,              NULL,       FALSE, NULL),
 ('2026-11-11','OPE', 'Materiales',            'Pago a OTS',                                   13000.00, 'OTS',       'N° operación',    '04987491', TRUE,  'Texto entre paréntesis ilegible; usa el mismo N° de operación que el pago final de OTS'),
 ('2026-11-10','OPE', 'Trámites',              'Pago del DIA - DREM',                           1270.00, 'DREM',      'Recibo',          '2634',     TRUE,  'Último dígito del recibo poco legible'),
 ('2026-11-12','MAQ', NULL,                    'Combustible (I. Kokis)',                        1772.91, 'I. Kokis',  'Factura',         NULL,       TRUE,  'Factura sin número en el cuaderno'),
 ('2026-11-12','OPE', 'Explosivos',            'Fulminantes x 10 cajas',                        8100.00, NULL,        'N° operación',    '04889062', FALSE, NULL),
 ('2026-11-12','OPE', 'Varios',                'Coca y taxi',                                    100.00, NULL,        NULL,              NULL,       FALSE, NULL),
 ('2026-11-12','OPE', 'EPP',                   'EPPs y bolsas de muestra',                         0.00, NULL,        'Factura',         NULL,       TRUE,  'Sin monto en el cuaderno'),
 ('2026-11-12','OPE', 'Servicios',             'Capacitador Sebastián López José',              9000.00, 'Sebastián López José', NULL,   NULL,       FALSE, NULL),
 ('2026-11-13','OPE', 'Explosivos',            'Compra de 3 sacos de nitrato',                   420.00, NULL,        'N° operación',    '02298094', FALSE, NULL),
 ('2026-11-14','OPE', 'Vehículos',             'Cambio de llantas',                             2506.00, NULL,        NULL,              NULL,       FALSE, NULL),
 ('2026-11-13','COMB','Viaje',                 'Combustible (Huaraz - Lima)',                    255.50, NULL,        NULL,              NULL,       FALSE, NULL),
 ('2026-11-12','MAQ', NULL,                    'Combustible para operaciones',                  1775.91, NULL,        NULL,              NULL,       FALSE, NULL),
 ('2026-11-11','OPE', 'Materiales',            'Pago final de OTS',                             4000.00, 'OTS',       'N° operación',    '04987491', TRUE,  'Mismo N° de operación que el primer pago a OTS'),
 ('2026-11-15','OPE', 'Servicios',             'Sebastián López José (capacitador)',            3995.00, 'Sebastián López José', NULL,   NULL,       TRUE,  'Cifra corregida a mano en el cuaderno; confirmar 3,995.00'),
 ('2026-11-15','ALQ', NULL,                    'Alquiler de camioneta x 3 días',                1346.50, NULL,        'N° operación',    '03942327', FALSE, NULL),
 ('2026-11-16','OPE', 'Transporte de equipos', 'Plataforma Huaraz - Mina (adelanto)',           1500.00, NULL,        'N° operación',    '04754588', FALSE, NULL),
 ('2026-11-17','ALI', 'Víveres',               'Víveres, verduras y carnes',                     400.50, NULL,        'Nota de venta',   '7666',     FALSE, NULL),
 ('2026-11-18','OPE', 'Explosivos',            'Sebastián López José (cables para voladura)',    480.00, 'Sebastián López José', 'N° operación', '00903153', FALSE, NULL),
 ('2026-11-18','COMB','Camioneta',             'C.C. Cátac - combustible para camioneta',        435.60, 'C.C. Cátac','N° operación',    '01358710', FALSE, NULL),
 ('2026-11-17','OPE', 'Transporte de equipos', 'Peaje y descargue del scoop',                    500.00, NULL,        'Efectivo',        NULL,       FALSE, NULL),
 ('2026-11-18','MAQ', 'Scoop',                 'C.C. Cátac - combustible para scoop',            388.22, 'C.C. Cátac','N° operación',    '01494350', FALSE, NULL),
 ('2026-11-19','OPE', 'Lubricantes',           'Hidrolina, grasa, trapos, guantes',              750.00, NULL,        'Factura',         '8739',     FALSE, NULL),
 ('2026-11-19','ALI', 'Abarrotes',             'Ron, vinos, caramelos',                            0.00, NULL,        NULL,              NULL,       TRUE,  'Sin monto en el cuaderno'),
 ('2026-11-19','ALI', 'Víveres',               'Carnes, verduras, víveres',                      699.50, NULL,        'N° operación',    '0622345',  FALSE, NULL),
 ('2026-11-20','OPE', 'Transporte de equipos', 'Cancelación de plataforma',                        0.00, NULL,        'N° operación',    '04859279', TRUE,  'Sin monto en el cuaderno'),
 ('2026-11-19','PLAN',NULL,                    'Sueldo de Gilberto Llecllish',                  3000.00, NULL,        'N° operación',    '04705512', TRUE,  'Confirmar la escritura del apellido'),
 ('2026-11-19','COMB','Gasolina',              'Gasolina',                                       100.00, NULL,        'N° operación',    '04876191', FALSE, NULL),
 ('2026-11-14','OPE', 'Explosivos',            'Nitrato x 6 sacos',                              660.00, NULL,        'N° operación',    '00982752', FALSE, NULL),
 ('2026-11-19','OPE', 'Herramientas',          'Engrasadora',                                     20.00, NULL,        'N° operación',    '00752468', FALSE, NULL),
 ('2026-11-19','ALQ', NULL,                    'Alquiler de camioneta (por pagar)',              468.50, NULL,        NULL,              NULL,       TRUE,  'Marcado con "F" en el margen; figura como por pagar'),
 ('2026-11-20','OPE', 'Transporte de equipos', 'Saldo por transporte de scoop',                 1000.00, NULL,        'N° operación',    '0439279',  FALSE, NULL),
 ('2026-11-21','OPE', 'Reparaciones',          'Mecánico de chancadora',                        2900.00, NULL,        'N° operación',    '05949818', FALSE, NULL),
 ('2026-11-21','OPE', 'Campamento',            'Frazadas y sábanas',                             371.00, NULL,        'Factura',         '7681',     FALSE, NULL),
 ('2026-11-23','OPE', 'Explosivos',            'Sebastián López José (mecha)',                  1300.00, 'Sebastián López José', 'N° operación', '00735825', FALSE, NULL),
 ('2026-11-23','OPE', 'EPP',                   'EPPs Sayexa',                                    743.00, 'Sayexa',    'Factura',         '155',      FALSE, NULL),
 ('2026-11-23','OPE', 'EPP',                   'EPPs Sayexa',                                    574.00, 'Sayexa',    'Factura',         '160',      FALSE, NULL),
 ('2026-11-23','OPE', 'EPP',                   'EPP Sayexa',                                     405.00, 'Sayexa',    'Factura',         '159',      FALSE, NULL),
 ('2026-11-23','COMB',NULL,                    'Combustible',                                   1813.00, NULL,        'Factura',         NULL,       TRUE,  'Factura sin número en el cuaderno'),
 ('2026-11-24','OPE', 'Reparaciones',          'Reparación de generador',                        360.00, NULL,        'N° operación',    '01473032', FALSE, NULL),
 ('2026-11-24','OPE', 'Explosivos',            'Materiales (mecha)',                            3500.00, NULL,        'N° operación',    '01668467', FALSE, NULL),
 ('2026-11-24','OPE', 'Materiales',            'Cable automotriz',                               632.00, NULL,        'Factura',         '999',      FALSE, NULL),
 ('2026-11-13','ALI', 'Víveres',               'Víveres, verduras y carnes',                     299.00, NULL,        'Guía de remisión','7603',     FALSE, NULL),
 ('2026-11-18','ALI', 'Víveres',               'Víveres, verduras y carnes',                     540.30, NULL,        'Guía de remisión','7604',     FALSE, NULL),
 ('2026-11-18','ALI', 'Víveres',               'Víveres, verduras y carnes',                     456.50, NULL,        'Guía de remisión','7623',     FALSE, NULL),
 ('2026-11-24','ALQ', NULL,                    'Alquiler de camioneta (cochera)',                459.50, NULL,        NULL,              NULL,       TRUE,  'Marcado con "F" en el margen; confirmar la palabra "cochera"'),
 ('2026-11-24','ALI', 'Víveres',               'Víveres para Eslabón (Nelly)',                   590.30, 'Nelly',     NULL,              NULL,       TRUE,  'Marcado con "F" en el margen'),
 ('2026-11-25','ALI', 'Abarrotes',             'Abarrotes, vino, pan (Norma)',                   167.50, 'Norma',     NULL,              NULL,       FALSE, NULL),
 ('2026-11-25','OPE', 'Materiales',            '1 paquete de cinta aislante',                     60.00, NULL,        NULL,              NULL,       FALSE, NULL),
 ('2026-11-26','OPE', 'Materiales',            '2 sprays rojos',                                  24.00, NULL,        NULL,              NULL,       FALSE, NULL),
 ('2026-11-25','OPE', 'Perforación',           '13 brocas (Sra. Carmen)',                        715.00, 'Sra. Carmen', NULL,            NULL,       FALSE, NULL),
 ('2026-11-26','ALQ', NULL,                    'Alquiler de camioneta',                            0.00, NULL,        NULL,              NULL,       TRUE,  'Sin monto en el cuaderno')
) AS v(fecha, cat, subcat, concepto, monto, proveedor, tipo, numero, verificar, obs)
JOIN categorias_gasto c ON c.codigo = v.cat
WHERE NOT EXISTS (SELECT 1 FROM gastos WHERE fuente = 'Cuaderno ECB 2026');

-- ---------------------------------------------------------------------
-- ADELANTOS DE EVER SOSA → ECB 2026 (anotados con símbolo $)
-- ---------------------------------------------------------------------
INSERT INTO adelantos (fecha, entregado_por, destino, monto, moneda, observacion, fuente)
SELECT v.fecha::date, 'Ever Sosa', 'ECB', v.monto, 'USD',
       'Anotado con el símbolo $ en el cuaderno; confirmar moneda y nombre (Ever / Erer)', 'Cuaderno ECB 2026'
FROM (VALUES ('2026-10-26', 1000.00), ('2026-10-29', 1000.00),
             ('2026-10-31', 5000.00), ('2026-11-12', 5000.00)) AS v(fecha, monto)
WHERE NOT EXISTS (SELECT 1 FROM adelantos WHERE fuente = 'Cuaderno ECB 2026');

-- ---------------------------------------------------------------------
-- VIAJES DE CÉSAR A ECB
-- ---------------------------------------------------------------------
INSERT INTO viajes (fecha, responsable, destino, detalle, por_verificar, fuente)
SELECT v.fecha::date, 'César', v.destino, v.detalle, v.verificar, 'Cuaderno ECB 2026'
FROM (VALUES
 ('2026-11-03','ECB',  'Llevó víveres y combustible', FALSE),
 ('2026-11-04','ECB',  NULL, FALSE),
 ('2026-11-06','ECB',  'Llevó materiales p., EPPs y pastillas', FALSE),
 ('2026-11-10','ECB',  NULL, FALSE),
 ('2026-11-12','ECB',  'Visita con Ever: petróleo, víveres y m.p.', FALSE),
 ('2026-11-13','ECB',  'Nitrato', FALSE),
 ('2026-11-13','Lima', 'Viajó a Lima para traer el scoop', FALSE),
 ('2026-11-15','ECB',  'Materiales para operaciones', FALSE),
 ('2026-11-16','ECB',  'Llevó el scoop', FALSE),
 ('2026-11-17','ECB',  'Combustible y materiales para operaciones', FALSE),
 ('2026-11-18','ECB',  'Combustible para el scoop', FALSE),
 ('2026-11-19','ECB',  'Llevó aceite, grasa y más para el scoop', FALSE),
 ('2026-11-20','ECB',  NULL, FALSE),
 ('2026-11-21','ECB',  'Mecánico, chancadora', FALSE),
 ('2026-11-23','ECB',  'Combustible, EPPs', FALSE),
 ('2026-11-24','ECB',  'Materiales para operaciones', FALSE),
 ('2026-11-25','ECB',  'Llevó alimentos y materiales para operación', FALSE),
 ('2026-11-26','ECB',  'Sr. de Aija (texto poco legible)', TRUE)
) AS v(fecha, destino, detalle, verificar)
WHERE NOT EXISTS (SELECT 1 FROM viajes WHERE fuente = 'Cuaderno ECB 2026');

-- ---------------------------------------------------------------------
-- FOTOS DEL CUADERNO (los archivos están en static/uploads/respaldos/)
-- ---------------------------------------------------------------------
INSERT INTO respaldos (titulo, descripcion, archivo, modulo)
SELECT v.titulo, v.descr, v.archivo, v.modulo
FROM (VALUES
 ('Cuaderno: Gastos en ECB 2026 (hoja 1)', 'Del 03/11/26 al 20/11/26', 'cuaderno_gastos_ecb_p1.jpg',        'gastos'),
 ('Cuaderno: Gastos en ECB 2026 (hoja 2)', 'Del 19/11/26 al 26/11/26', 'cuaderno_gastos_ecb_p2.jpg',        'gastos'),
 ('Cuaderno: Adelantos de Ever Sosa',      'Octubre y noviembre 2026', 'cuaderno_adelantos_ever_sosa.jpg',  'gastos'),
 ('Cuaderno: Viajes de César a ECB',       'Noviembre 2026',           'cuaderno_viajes_cesar.jpg',         'viajes')
) AS v(titulo, descr, archivo, modulo)
WHERE NOT EXISTS (SELECT 1 FROM respaldos r WHERE r.archivo = v.archivo);

-- ---------------------------------------------------------------------
-- RELACIONES: proveedores del cuaderno al catálogo, viajes y fotos
-- ---------------------------------------------------------------------
INSERT INTO catalogo_proveedores (razon_social)
SELECT DISTINCT TRIM(proveedor) FROM gastos
WHERE fuente = 'Cuaderno ECB 2026' AND COALESCE(TRIM(proveedor), '') <> ''
ON CONFLICT DO NOTHING;
UPDATE gastos g SET id_proveedor = p.id_proveedor FROM catalogo_proveedores p
WHERE g.id_proveedor IS NULL AND UPPER(TRIM(g.proveedor)) = UPPER(TRIM(p.razon_social));

-- "César" se enlaza al empleado César (Gerente General) si existe uno solo con ese nombre
UPDATE viajes v SET id_empleado = e.id_empleado FROM empleados e
WHERE v.fuente = 'Cuaderno ECB 2026' AND v.id_empleado IS NULL AND LOWER(e.nombres) = 'césar'
  AND (SELECT COUNT(*) FROM empleados WHERE LOWER(nombres) = 'césar') = 1;

-- La foto de viajes queda enlazada al primer viaje del cuaderno
UPDATE respaldos r SET id_viaje = (SELECT MIN(id_viaje) FROM viajes WHERE fuente = 'Cuaderno ECB 2026')
WHERE r.archivo = 'cuaderno_viajes_cesar.jpg' AND r.id_viaje IS NULL;

COMMIT;
