# Versión 2: cambios y cómo instalarlos

## Cómo instalar (la app está en Render + GitHub + Neon)

1. **Neon:** cambia la contraseña de la base (Roles → Reset password) y copia la cadena de conexión nueva (botón Connect).
2. **Render:** en el servicio CerroBayoSRL → Environment, agrega dos variables:
   `DATABASE_URL` = la cadena del paso 1, y `SECRET_KEY` = una frase larga cualquiera. Guarda.
3. **Neon → SQL Editor:** pega y ejecuta, en orden, `migracion_v2.sql` y `datos_cuaderno_ecb_2026.sql`.
4. **GitHub:** entra a la carpeta `mineria_app` del repositorio → Add file → Upload files → arrastra TODO el contenido
   de la carpeta `mineria_app` nueva (no la carpeta, su contenido) → Commit changes. No subas ningún archivo `.env`.
5. **Render:** si no se despliega solo, pulsa Manual Deploy → Deploy latest commit. Espera a que diga Live.
6. **Comprueba:** en Neon ejecuta `verificacion_bd.sql` (todo OK o PENDIENTE) y en la app entra a
   Auditoría → "Verificar integridad de datos" (Errores: 0).

Las fotos que subas desde la app se guardan dentro de la base de datos (en Render gratis el disco se borra al reiniciar).
`nginx_mineria_app.conf` y `mineria_app.service` solo sirven si algún día la instalas en un servidor propio.

## Qué hay de nuevo

**Gastos y presupuesto (Finanzas)**: las 9 categorías pedidas (Alimentos; Combustible: gasolina y petróleo; Alquiler de camioneta; Gas; Combustible para máquinas; Planilla sin seguro; Transporte de mineral; Medicinas; Operaciones), presupuesto mensual por categoría, adelantos de dinero recibidos (soles o dólares), fotos de respaldo y marca "por verificar".

**Consumo diario (Logística)**: historial día por día de lo que se cocinó (menú del comedor) y de lo que se usó (víveres, combustible, explosivos, lubricantes), descontado del inventario.

**Viajes a la mina (Logística)**: bitácora de viajes de abastecimiento, con lo gastado ese día.

**Enlaces entre módulos**
- Producción → Procesamiento (lote) → Planta (leyes por tonelada) → Venta. Sin producción y procesamiento no se puede vender.
- Venta (con RUC, fecha de transporte y ruta) → Guía de remisión (jala destinatario, RUC, peso en TM y ruta) y Factura (jala cliente, RUC y monto).
- Compra → suma al Inventario (con costo promedio) y se anota en Gastos. Incluye insumos para el comedor.
- Maquinaria → Gestión de mantenimiento: los equipos registrados (y los que están "en mantenimiento") aparecen allí; el mantenimiento actualiza estado, horómetro y fecha.
- Empleados → Asistencia y Planilla: solo marcan asistencia y entran en planilla los empleados activos; la planilla muestra errores y advertencias. Empleados "sin seguro" no llevan AFP/ONP ni EsSalud.
- Costos y panel principal: gastos, planilla, costo del inventario, consumo, costo por tonelada y alertas.

**Relaciones completas de la base de datos** (32 tablas, 50 claves foráneas; ninguna tabla aislada). Ver `DIAGRAMA_BD.md` y `diagrama_bd.png`.
- Catálogos nuevos: `catalogo_clientes` (por RUC) y `catalogo_proveedores`. Las ventas se enlazan al cliente; las compras y los gastos, al proveedor. Se llenan solos al registrar.
- Voladuras → zona y explosivos usados (se descuentan del inventario). Seguridad → zona, persona, equipo y quién reportó. Viajes → empleado. Pagos de "Planilla sin seguro" → empleado.

**Verificación de integridad**: Auditoría → "Verificar integridad de datos" corre 34 controles (relaciones, toneladas, stock, planilla, ventas, guías y facturas) y muestra con qué tablas se relaciona cada tabla. Es lo mismo que `verificacion_bd.sql`.

**Editar y eliminar en todos los módulos** (botón plata = editar, botón cobre = eliminar):
- Solo el **Gerente General** y la **Subgerente** pueden eliminar. Editar lo pueden hacer los roles con permiso de edición en ese módulo.
- Las correcciones mantienen todo cuadrado: si editas o borras una compra, un consumo, una comida o una voladura, el inventario se ajusta;
  la maquila y el mantenimiento actualizan su gasto; una venta con guía o factura no cambia de cliente, RUC ni toneladas
  hasta que elimines esos documentos; un empleado con historial no se borra (se pone "inactivo").

**Permisos**: el panel principal y los botones de crear/editar solo aparecen si el rol tiene ese permiso.

**Auditoría y logs**: se registra cada inicio de sesión y cada registro o error, con usuario, módulo, resultado e IP; con filtros.

**Colores**: cobre, blanco, dorado y plata. Botones: crear = dorado, editar = plata, eliminar = cobre.

**Rol nuevo**: Recursos Humanos (empleados, asistencia, planilla y comedor).

## Datos del cuaderno marcados "por verificar"
Son 16 gastos con alguna cifra, número de comprobante o nombre poco legible, o sin monto. Revísalos en Gastos → tarjeta "Por verificar".
La línea tachada "Víveres 299.00 (17/11/26)" no se cargó. Los adelantos de Ever Sosa se cargaron en dólares (el cuaderno usa el símbolo $).
