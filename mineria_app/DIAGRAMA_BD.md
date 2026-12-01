# Diagrama de relaciones de la base de datos

35 tablas y 58 relaciones (claves foráneas). Generado desde la base real después de `schema.sql` + `migracion_v2.sql` + `migracion_v3.sql`. Se ve como diagrama en GitHub o en https://mermaid.live

Línea continua (||--o{): la relación es obligatoria. Línea punteada (|o--o{): es opcional.

```mermaid
erDiagram
    adelantos {
        int id_adelanto PK
        int id_usuario FK
    }
    alimentacion {
        int id_alimentacion PK
        int id_responsable FK
    }
    asistencia {
        int id_asistencia PK
        int id_empleado FK
    }
    auditoria_logs {
        int id_log PK
        int id_usuario FK
    }
    catalogo_clientes {
        int id_cliente PK
    }
    catalogo_proveedores {
        int id_proveedor PK
    }
    categorias_gasto {
        int id_categoria PK
    }
    compras {
        int id_compra PK
        int id_categoria FK
        int id_documento FK
        int id_item FK
        int id_proveedor FK
        int id_subcategoria FK
        int id_usuario FK
    }
    compras_documentos {
        int id_documento PK
        int id_proveedor FK
        int id_usuario FK
    }
    consumo_diario {
        int id_consumo PK
        int id_alimentacion FK
        int id_item FK
        int id_maquinaria FK
        int id_responsable FK
        int id_usuario FK
        int id_voladura FK
    }
    detalle_planilla {
        int id_detalle PK
        int id_empleado FK
        int id_planilla FK
    }
    empleados {
        int id_empleado PK
        int id_rol FK
    }
    envios_offline {
        int id_envio PK
        int id_usuario FK
    }
    facturacion {
        int id_factura PK
        int id_venta FK
    }
    gastos {
        int id_gasto PK
        int id_categoria FK
        int id_compra FK
        int id_empleado FK
        int id_mantenimiento FK
        int id_procesamiento FK
        int id_proveedor FK
        int id_respaldo_origen FK
        int id_subcategoria FK
        int id_usuario FK
    }
    guias_remision {
        int id_guia PK
        int id_venta FK
    }
    inventario {
        int id_item PK
    }
    mantenimiento {
        int id_mantenimiento PK
        int id_maquinaria FK
    }
    maquinaria {
        int id_maquinaria PK
    }
    modulos {
        int id_modulo PK
    }
    permisos_modulo {
        int id_rol PK
        int id_modulo FK
        int id_rol FK
    }
    planillas {
        int id_planilla PK
        int id_generado_por FK
    }
    planta_procesamiento {
        int id_planta PK
        int id_procesamiento FK
    }
    presupuestos {
        int id_presupuesto PK
        int id_categoria FK
    }
    procesamiento {
        int id_procesamiento PK
        int id_produccion FK
    }
    produccion {
        int id_produccion PK
        int id_registrado_por FK
        int id_zona FK
    }
    respaldos {
        int id_respaldo PK
        int id_gasto FK
        int id_usuario FK
        int id_viaje FK
    }
    roles {
        int id_rol PK
    }
    seguridad_incidentes {
        int id_incidente PK
        int id_empleado FK
        int id_maquinaria FK
        int id_usuario FK
        int id_zona FK
    }
    subcategorias_gasto {
        int id_subcategoria PK
        int id_categoria FK
    }
    usuarios {
        int id_usuario PK
        int id_empleado FK
    }
    ventas {
        int id_venta PK
        int id_cliente FK
        int id_procesamiento FK
        int id_usuario FK
    }
    viajes {
        int id_viaje PK
        int id_empleado FK
        int id_usuario FK
    }
    voladuras {
        int id_voladura PK
        int id_usuario FK
        int id_zona FK
    }
    zonas {
        int id_zona PK
    }
    usuarios |o--o{ adelantos : "id_usuario"
    empleados |o--o{ alimentacion : "id_responsable"
    empleados ||--o{ asistencia : "id_empleado"
    usuarios |o--o{ auditoria_logs : "id_usuario"
    categorias_gasto |o--o{ compras : "id_categoria"
    compras_documentos |o--o{ compras : "id_documento"
    inventario |o--o{ compras : "id_item"
    catalogo_proveedores |o--o{ compras : "id_proveedor"
    subcategorias_gasto |o--o{ compras : "id_subcategoria"
    usuarios |o--o{ compras : "id_usuario"
    catalogo_proveedores |o--o{ compras_documentos : "id_proveedor"
    usuarios |o--o{ compras_documentos : "id_usuario"
    alimentacion |o--o{ consumo_diario : "id_alimentacion"
    inventario ||--o{ consumo_diario : "id_item"
    maquinaria |o--o{ consumo_diario : "id_maquinaria"
    empleados |o--o{ consumo_diario : "id_responsable"
    usuarios |o--o{ consumo_diario : "id_usuario"
    voladuras |o--o{ consumo_diario : "id_voladura"
    empleados ||--o{ detalle_planilla : "id_empleado"
    planillas ||--o{ detalle_planilla : "id_planilla"
    roles |o--o{ empleados : "id_rol"
    usuarios |o--o{ envios_offline : "id_usuario"
    ventas |o--o{ facturacion : "id_venta"
    categorias_gasto ||--o{ gastos : "id_categoria"
    compras |o--o{ gastos : "id_compra"
    empleados |o--o{ gastos : "id_empleado"
    mantenimiento |o--o{ gastos : "id_mantenimiento"
    procesamiento |o--o{ gastos : "id_procesamiento"
    catalogo_proveedores |o--o{ gastos : "id_proveedor"
    respaldos |o--o{ gastos : "id_respaldo_origen"
    subcategorias_gasto |o--o{ gastos : "id_subcategoria"
    usuarios |o--o{ gastos : "id_usuario"
    ventas |o--o{ guias_remision : "id_venta"
    maquinaria |o--o{ mantenimiento : "id_maquinaria"
    modulos ||--o{ permisos_modulo : "id_modulo"
    roles ||--o{ permisos_modulo : "id_rol"
    usuarios |o--o{ planillas : "id_generado_por"
    procesamiento |o--o{ planta_procesamiento : "id_procesamiento"
    categorias_gasto ||--o{ presupuestos : "id_categoria"
    produccion |o--o{ procesamiento : "id_produccion"
    usuarios |o--o{ produccion : "id_registrado_por"
    zonas |o--o{ produccion : "id_zona"
    gastos |o--o{ respaldos : "id_gasto"
    usuarios |o--o{ respaldos : "id_usuario"
    viajes |o--o{ respaldos : "id_viaje"
    empleados |o--o{ seguridad_incidentes : "id_empleado"
    maquinaria |o--o{ seguridad_incidentes : "id_maquinaria"
    usuarios |o--o{ seguridad_incidentes : "id_usuario"
    zonas |o--o{ seguridad_incidentes : "id_zona"
    categorias_gasto ||--o{ subcategorias_gasto : "id_categoria"
    empleados ||--o{ usuarios : "id_empleado"
    catalogo_clientes |o--o{ ventas : "id_cliente"
    procesamiento |o--o{ ventas : "id_procesamiento"
    usuarios |o--o{ ventas : "id_usuario"
    empleados |o--o{ viajes : "id_empleado"
    usuarios |o--o{ viajes : "id_usuario"
    usuarios |o--o{ voladuras : "id_usuario"
    zonas |o--o{ voladuras : "id_zona"
```
