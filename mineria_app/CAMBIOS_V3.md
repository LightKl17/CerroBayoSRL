# Cerro Bayo — Versión 3 (1 de diciembre de 2026)

## Qué cambió

**Categorías nuevas**
- Gasolina (para motores), separada de Combustible para máquinas (petróleo/diésel).
- Alquileres con subcategorías: camas, camionetas, volquetes, equipos, cochera.
- Gas para cocina · Implementos de seguridad (EPP) · Mantenimiento y reparación.
- Planta y ensayes metalúrgicos (maquila, ensayes de laboratorio, traslado de muestras, reactivos).
- Cada gasto tiene subcategoría. Si no se escribe, el sistema la deduce del concepto o usa "Otros".

**Compras generales**: un comprobante con varias líneas (botón "Agregar línea") y el botón **Guardar compra** siempre visible.

**Listas para elegir o escribir** en casi todos los campos (proveedores, clientes, conceptos, placas, choferes, labores…).

**Limpieza de datos (ETL)** — menú Sistema → Limpieza de datos
- Al guardar, todo se escribe igual: proveedores en MAYÚSCULAS, placas F3X-892, RUC/DNI solo números, conceptos con mayúscula inicial.
- Proveedores e insumos escritos distinto ("Mercado Huaraz", "mercado huaraz sac") se reconocen como el mismo y no se duplican.
- Pantalla para unir los parecidos y botón "Estandarizar todo".

**Tablero de análisis (tipo Power BI)** — menú Finanzas → Tablero, y acceso directo desde el Panel principal. Diseño oscuro con tarjetas rojo/verde/naranja; KPI "% de gastos con comprobante" con medidor y meta de 80 %; dona por categoría, gastos y ventas por mes, con/sin comprobante por categoría, proveedores, subcategorías y evolución. Los gráficos se filtran al tocarlos y se puede exportar a Excel / Power BI.

**Leer foto con IA** — en Gastos: se sube la foto de una hoja del cuaderno o de una boleta, la IA propone cada gasto con categoría, y una persona revisa antes de guardar.

**Alerta de repetidos** (con foto o a mano)
- *Repetido seguro*: mismo N° de comprobante, o mismo día + mismo monto + concepto parecido aunque esté escrito distinto → la fila viene sin marcar.
- *Posible repetido*: mismo monto en días cercanos, o mismo concepto el mismo día con otro monto → queda "por verificar".
- También avisa si la misma línea aparece dos veces en la foto.
- En Verificación aparece "Posibles gastos repetidos".

**Sin internet en la mina**
- La app se instala en el celular (Chrome → menú ⋮ → "Instalar app" / iPhone: Safari → Compartir → "Agregar a inicio").
- Las pantallas que ya se abrieron con señal funcionan sin internet.
- Lo que se registra sin señal queda guardado en el celular (botón amarillo "N por enviar") y se envía solo cuando vuelve la señal. Nunca se guarda dos veces.
- La sesión dura 30 días.
- Límites: hay que iniciar sesión con internet; las listas y números de la pantalla pueden estar desactualizados hasta que vuelva la señal; si un registro tenía un error (por ejemplo, un monto negativo), sale en rojo para descartarlo y registrarlo de nuevo; leer fotos con IA necesita internet.

## Pasos para publicarlo

1. **Neon** → SQL Editor → pegar y ejecutar todo `migracion_v3.sql` (se puede correr más de una vez sin problema). Luego `verificacion_bd.sql` para revisar.
2. **GitHub** → subir los archivos de esta carpeta al repositorio (reemplazar los anteriores).
3. **Render** → Environment → agregar `ANTHROPIC_API_KEY` (clave de console.anthropic.com; la cuenta debe tener saldo). Opcional: `ANTHROPIC_MODEL`. Sin esta clave todo funciona menos "Leer foto con IA".
4. Render vuelve a desplegar solo. Si no puede clonar el repositorio privado, ponerlo público un momento, desplegar y volverlo privado.

## Archivos nuevos
`migracion_v3.sql`, `lectura_ia.py`, `offline.py`, `limpieza.py`, `tablero.py`, `sugerencias.py`, `gunicorn.conf.py`,
`templates/leer_foto.html`, `templates/limpieza.html`, `templates/tablero.html`, `static/sw.js`, `static/manifest.webmanifest`,
`static/offline.html`, `static/js/offline.js`, `static/js/categorias.js`, `static/js/sugerencias.js`, `static/img/`.

## Pruebas
647 comprobaciones automáticas sin fallos (instalación nueva y base con datos antiguos, permisos por rol, flujo completo,
editar/eliminar, compras con varias líneas, listas, limpieza, tablero, IA simulada, repetidos y envíos sin internet),
más una prueba en navegador de celular: registrar sin señal, abrir pantallas sin señal, envío automático al volver la señal sin duplicar.
