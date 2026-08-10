# Documentación de Requisitos — Saavedra Colors POS

Sistema de Punto de Venta (POS) y gestión empresarial para una tienda de pinturas multi-sucursal.

---

## Requisitos Funcionales (RF)

### RF01 — Autenticación y Autorización

| Código | Descripción |
|--------|-------------|
| RF01.01 | El sistema debe permitir el inicio de sesión mediante nombre de usuario y contraseña. |
| RF01.02 | El sistema debe autenticar a los usuarios mediante tokens JWT con expiración de 8 horas. |
| RF01.03 | El sistema debe limitar los intentos fallidos de inicio de sesión (5 intentos por usuario+IP en 15 minutos, 20 por IP). |
| RF01.04 | El sistema debe forzar el cambio de contraseña en el primer inicio de sesión de un usuario nuevo. |
| RF01.05 | El sistema debe permitir a los administradores restablecer la contraseña de cualquier usuario. |
| RF01.06 | El sistema debe permitir a cada usuario cambiar su propia contraseña. |
| RF01.07 | El sistema debe gestionar permisos basados en roles: cada rol tiene múltiples permisos y cada usuario tiene un rol asignado. |
| RF01.08 | El sistema debe reconocer al rol "admin" con acceso total a todas las funcionalidades sin restricción de permisos. |
| RF01.09 | El sistema debe restringir el acceso de usuarios no administradores únicamente a los datos de su sucursal asignada. |
| RF01.10 | El sistema debe tener dos layouts de navegación diferenciados: administrador y vendedor. |

### RF02 — Punto de Venta (POS)

| Código | Descripción |
|--------|-------------|
| RF02.01 | El sistema debe permitir crear una venta rápida con búsqueda de productos por código, código de barras o nombre. |
| RF02.02 | El sistema debe soportar escaneo de código de barras mediante cámara (librería zxing). |
| RF02.03 | El sistema debe mostrar imágenes de los productos en la grilla de selección. |
| RF02.04 | El sistema debe calcular automáticamente totales, subtotales y descuentos del carrito de venta. |
| RF02.05 | El sistema debe permitir aplicar descuentos por monto fijo o porcentaje. |
| RF02.06 | El sistema debe permitir seleccionar el método de pago (efectivo, transferencia, etc.). |
| RF02.07 | El sistema debe asociar un cliente a la venta de forma opcional. |
| RF02.08 | El sistema debe consumir stock por lotes (FIFO — primero en entrar, primero en salir). |
| RF02.09 | El sistema debe soportar cantidades en "litros libres" para productos preparados. |
| RF02.10 | El sistema debe permitir poner órdenes en espera y recuperarlas posteriormente. |
| RF02.11 | El sistema debe sincronizar el carrito de venta en tiempo real entre múltiples dispositivos mediante WebSockets. |
| RF02.12 | El sistema debe persistir el estado del carrito POS en base de datos para recuperación ante cierre de navegador. |
| RF02.13 | El sistema debe permitir "corregir" una venta (anular + recargar carrito con los mismos items). |
| RF02.14 | El sistema debe permitir anular una venta con reversión automática del stock. |

### RF03 — Gestión de Caja

| Código | Descripción |
|--------|-------------|
| RF03.01 | El sistema debe permitir abrir una sesión de caja con un monto inicial de apertura. |
| RF03.02 | El sistema debe permitir cerrar una sesión de caja con conciliación del monto real. |
| RF03.03 | El sistema debe registrar movimientos de caja (ingresos y egresos) con concepto, monto y comprobante. |
| RF03.04 | El sistema debe asociar automáticamente cada venta a la sesión de caja activa. |
| RF03.05 | El sistema debe impedir más de una sesión de caja activa por usuario y sucursal. |
| RF03.06 | El sistema debe generar reportes Z (detallado por producto, bitácora de movimientos y resumen). |

### RF04 — Gestión de Inventario

| Código | Descripción |
|--------|-------------|
| RF04.01 | El sistema debe permitir el registro de productos con código, código de barras, nombre, color, precios de compra/venta y unidad de medida. |
| RF04.02 | El sistema debe soportar imágenes por producto. |
| RF04.03 | El sistema debe manejar doble unidad: unidad de stock (ej. botella) y unidad de venta con factor de conversión. |
| RF04.04 | El sistema debe manejar equivalencia en litros por unidad de stock. |
| RF04.05 | El sistema debe permitir activar/desactivar el control de stock por producto. |
| RF04.06 | El sistema debe permitir la importación y exportación masiva de productos mediante Excel. |
| RF04.07 | El sistema debe gestionar categorías de productos con jerarquía (categoría padre/hija) y color identificativo. |
| RF04.08 | El sistema debe registrar el historial de cambios de precios de cada producto. |
| RF04.09 | El sistema debe permitir el ajuste manual de stock. |
| RF04.10 | El sistema debe mostrar reportes de stock actual por almacén. |

### RF05 — Gestión de Compras

| Código | Descripción |
|--------|-------------|
| RF05.01 | El sistema debe permitir registrar compras a proveedores con detalle de productos, cantidades y costos. |
| RF05.02 | El sistema debe incrementar automáticamente el stock al registrar una compra. |
| RF05.03 | El sistema debe soportar gestión de lotes con número de lote, costo unitario, cantidad original/remanente y fecha de vencimiento. |
| RF05.04 | El sistema debe permitir anular una compra con reversión del stock. |
| RF05.05 | El sistema debe permitir consultar el historial de compras. |

### RF06 — Transferencias entre Almacenes

| Código | Descripción |
|--------|-------------|
| RF06.01 | El sistema debe permitir crear transferencias de stock entre almacenes (misma o distinta sucursal). |
| RF06.02 | El sistema debe manejar el ciclo de vida de transferencias: pendiente → confirmado → completado. |
| RF06.03 | El sistema debe permitir cancelar o anular una transferencia en estados intermedios. |
| RF06.04 | El sistema debe registrar todos los movimientos de stock con valores anterior y posterior. |

### RF07 — Órdenes Preparadas (Preparados)

| Código | Descripción |
|--------|-------------|
| RF07.01 | El sistema debe permitir crear órdenes de preparación de pintura personalizada con datos del cliente, color, descripción y urgencia. |
| RF07.02 | El sistema debe manejar el ciclo de vida: pendiente → en proceso → listo → recogido (o anulado). |
| RF07.03 | El sistema debe permitir registrar anticipos (pagos a cuenta) sobre órdenes preparadas. |
| RF07.04 | El sistema debe permitir aplicar anticipos como parte de pago al convertir una orden preparada en venta. |
| RF07.05 | El sistema debe calcular y mostrar el saldo pendiente de cada orden. |
| RF07.06 | El sistema debe generar notificación WhatsApp cuando una orden está lista (WhatsApp Business Cloud API). |
| RF07.07 | El sistema debe generar numeración de ticket por sucursal. |

### RF08 — Control de Bases (Calculadora de Consumo de Máquina)

| Código | Descripción |
|--------|-------------|
| RF08.01 | El sistema debe permitir registrar consumos de tintura de máquina (galón, cuarto, botella). |
| RF08.02 | El sistema debe convertir automáticamente las unidades a litros para cuadre. |
| RF08.03 | El sistema debe generar reporte de cuadre: litros vendidos vs litros consumidos vs stock en almacén. |
| RF08.04 | El sistema debe mostrar gráfico de evolución diaria de consumo. |
| RF08.05 | El sistema debe permitir anular registros de consumo. |
| RF08.06 | El sistema debe exportar el cuadre a Excel. |

### RF09 — Reportes y Dashboard

| Código | Descripción |
|--------|-------------|
| RF09.01 | El sistema debe mostrar un dashboard administrativo con KPIs: ventas del día, productos vendidos, compras y transferencias. |
| RF09.02 | El sistema debe mostrar dashboard de vendedor con métricas relevantes a su rol. |
| RF09.03 | El sistema debe generar gráficos: ventas por sucursal, top productos, comparativa vendido vs preparados. |
| RF09.04 | El sistema debe comparar métricas contra el período anterior (datos reales). |
| RF09.05 | El sistema debe permitir filtrar reportes por rango de fechas, sucursal, almacén y categoría. |
| RF09.06 | El sistema debe agrupar datos automáticamente (diario/semanal/mensual) según la duración del rango seleccionado. |
| RF09.07 | El sistema debe generar reporte de inventario, reporte de ventas y reporte de KG/peso. |
| RF09.08 | El sistema debe exportar todos los reportes a Excel. |
| RF09.09 | El sistema debe manejar todas las fechas de reportes en zona horaria de Bolivia (UTC-4). |

### RF10 — Gestión de Usuarios, Roles y Permisos

| Código | Descripción |
|--------|-------------|
| RF10.01 | El sistema debe permitir crear, editar, listar y desactivar usuarios. |
| RF10.02 | El sistema debe permitir crear, editar y eliminar roles con conjuntos de permisos personalizables. |
| RF10.03 | El sistema debe contar con un catálogo de 22 permisos (14 de página, 8 de acción). |
| RF10.04 | El sistema debe proteger el rol "admin" contra modificación o eliminación. |
| RF10.05 | El sistema debe impedir que un usuario se desactive o elimine a sí mismo. |
| RF10.06 | El sistema debe contar con tres roles predefinidos: admin, vendedor y almacenista. |

### RF11 — Gestión de Clientes

| Código | Descripción |
|--------|-------------|
| RF11.01 | El sistema debe permitir registrar clientes con nombre completo, NIT, teléfono. |
| RF11.02 | El sistema debe permitir activar/desactivar clientes. |
| RF11.03 | El sistema debe permitir buscar clientes al momento de crear una venta. |

### RF12 — Solicitudes

| Código | Descripción |
|--------|-------------|
| RF12.01 | El sistema debe permitir crear solicitudes de acciones sensibles para aprobación (ej. anular venta). |
| RF12.02 | El sistema debe manejar el flujo: pendiente → aprobada → ejecutada (o rechazada). |
| RF12.03 | El sistema debe notificar a los usuarios sobre solicitudes pendientes. |

### RF13 — Notificaciones

| Código | Descripción |
|--------|-------------|
| RF13.01 | El sistema debe enviar notificaciones en tiempo real vía WebSocket. |
| RF13.02 | El sistema debe mantener un buzón de notificaciones con estado leído/no leído. |
| RF13.03 | El sistema debe notificar cambios en el carrito POS entre dispositivos. |

### RF14 — Configuración del Sistema

| Código | Descripción |
|--------|-------------|
| RF14.01 | El sistema debe almacenar configuraciones globales como clave-valor (WhatsApp API key, meta de ganancia, penalización de preparados, etc.). |
| RF14.02 | El sistema debe permitir la edición de estas configuraciones desde la interfaz administrativa. |

### RF15 — Sucursales y Almacenes

| Código | Descripción |
|--------|-------------|
| RF15.01 | El sistema debe permitir gestionar sucursales con nombre, dirección, teléfono. |
| RF15.02 | El sistema debe permitir gestionar almacenes asociados a cada sucursal. |
| RF15.03 | El sistema debe permitir definir el almacén principal de cada sucursal. |

### RF16 — Auditoría

| Código | Descripción |
|--------|-------------|
| RF16.01 | El sistema debe registrar automáticamente todas las operaciones de creación, modificación y eliminación en tablas principales. |
| RF16.02 | El sistema debe almacenar valores anteriores y nuevos en formato JSON. |
| RF16.03 | El sistema debe asociar cada registro de auditoría al usuario que realizó la operación. |

### RF17 — Borradores de Operaciones

| Código | Descripción |
|--------|-------------|
| RF17.01 | El sistema debe permitir guardar borradores de operaciones (compras, transferencias) en formato JSON. |
| RF17.02 | El sistema debe permitir recuperar y continuar un borrador guardado. |

---

## Requisitos No Funcionales (RNF)

### RNF01 — Seguridad

| Código | Descripción |
|--------|-------------|
| RNF01.01 | Las contraseñas deben almacenarse con hash bcrypt. |
| RNF01.02 | Todas las peticiones a la API deben autenticarse mediante token JWT en cabecera `Authorization: Bearer`. |
| RNF01.03 | El sistema debe implementar control de acceso basado en roles (RBAC) con verificación en cada endpoint sensible. |
| RNF01.04 | El sistema debe aplicar limitación de tasa (rate limiting) en el inicio de sesión. |
| RNF01.05 | El sistema debe validar el alcance de sucursal para usuarios no administradores en cada operación. |
| RNF01.06 | El frontend debe usar interceptores HTTP para adjuntar automáticamente el token JWT y redirigir al login ante respuestas 401. |
| RNF01.07 | Las credenciales de base de datos y secretos JWT deben configurarse mediante variables de entorno, nunca hardcodeadas. |

### RNF02 — Rendimiento

| Código | Descripción |
|--------|-------------|
| RNF02.01 | Las consultas de reportes deben usar `selectinload` de SQLAlchemy para evitar el problema N+1. |
| RNF02.02 | El frontend debe implementar caché con `shareReplay(1)` en servicios Angular para evitar peticiones repetidas. |
| RNF02.03 | Las listas de entidades deben limitarse a un máximo de 100 registros por petición. |
| RNF02.04 | La búsqueda de productos en el POS debe ser rápida (respuesta < 500ms). |

### RNF03 — Disponibilidad

| Código | Descripción |
|--------|-------------|
| RNF03.01 | El sistema debe ejecutarse como contenedores Docker para facilitar el despliegue y la recuperación. |
| RNF03.02 | Los datos de la base de datos deben persistir en volúmenes Docker. |
| RNF03.03 | Las imágenes de productos deben persistir en un volumen Docker independiente. |
| RNF03.04 | El cliente debe contar con scripts de respaldo automático programables (diario). |
| RNF03.05 | El sistema debe poder iniciarse automáticamente al arrancar el servidor (WSL2 + Task Scheduler). |

### RNF04 — Usabilidad

| Código | Descripción |
|--------|-------------|
| RNF04.01 | La interfaz debe construirse con Angular Material para una experiencia de usuario consistente. |
| RNF04.02 | El estado de filtros, ordenamiento y paginación debe persistir en `sessionStorage` durante la sesión del navegador. |
| RNF04.03 | El carrito POS debe restaurarse automáticamente al volver a la página de venta. |
| RNF04.04 | La interfaz debe ser responsive y funcionar en resoluciones de escritorio estándar (≥1366px). |
| RNF04.05 | Los layouts deben diferenciarse claramente entre rol administrador y rol vendedor. |
| RNF04.06 | El sistema debe mostrar indicadores de estado de sincronización y conectividad WebSocket. |

### RNF05 — Mantenibilidad

| Código | Descripción |
|--------|-------------|
| RNF05.01 | El backend debe seguir una arquitectura modular (módulos independientes: auth, sales, inventory, reports, etc.). |
| RNF05.02 | El frontend debe seguir una estructura modular con servicios, páginas y componentes compartidos. |
| RNF05.03 | Las migraciones de base de datos deben gestionarse con Alembic. |
| RNF05.04 | El código debe incluir seeds de datos de demostración para desarrollo y pruebas. |
| RNF05.05 | Debe existir documentación técnica de referencia (`angets.md`) para desarrolladores. |

### RNF06 — Portabilidad y Despliegue

| Código | Descripción |
|--------|-------------|
| RNF06.01 | El sistema debe desplegarse en Windows 10 Pro + WSL2 + Ubuntu + Docker. |
| RNF06.02 | Debe proporcionarse un paquete de entrega al cliente con scripts de instalación (.sh y .bat). |
| RNF06.03 | Las imágenes Docker deben exportarse/importarse como archivo `.tar` para entornos sin acceso a Internet. |
| RNF06.04 | El sistema debe exponerse en el puerto 80 del host para acceso desde la red local (LAN). |
| RNF06.05 | Debe incluirse pgAdmin como herramienta opcional de administración de base de datos. |

### RNF07 — Integridad de Datos

| Código | Descripción |
|--------|-------------|
| RNF07.01 | Todas las operaciones que afectan el stock deben ser transaccionales (compras, ventas, transferencias, anulaciones). |
| RNF07.02 | Las anulaciones de venta deben revertir automáticamente el stock al almacén correspondiente. |
| RNF07.03 | Las anulaciones de compra deben revertir automáticamente el stock. |
| RNF07.04 | El consumo de lotes debe seguir el algoritmo FIFO. |
| RNF07.05 | Debe mantenerse integridad referencial mediante claves foráneas en la base de datos. |

### RNF08 — Manejo de Zona Horaria

| Código | Descripción |
|--------|-------------|
| RNF08.01 | El sistema debe operar en zona horaria America/La_Paz (UTC-4, Bolivia). |
| RNF08.02 | La base de datos debe almacenar fechas en UTC naive (sin timezone). |
| RNF08.03 | Todas las consultas de reportes y filtros por fecha deben convertir automáticamente a hora Bolivia. |
| RNF08.04 | Los timestamps de creación y modificación deben registrarse para todas las entidades principales. |

### RNF09 — Tecnología

| Código | Descripción |
|--------|-------------|
| RNF09.01 | Backend: Python 3.13, FastAPI, SQLAlchemy, PostgreSQL 17. |
| RNF09.02 | Frontend: TypeScript, Angular 21, Angular Material, SCSS. |
| RNF09.03 | Comunicación en tiempo real: WebSockets. |
| RNF09.04 | Contenedores: Docker con docker-compose. |
| RNF09.05 | Servidor web del frontend en producción: Nginx. |
| RNF09.06 | Las dependencias deben estar explícitamente declaradas en `requirements.txt` (backend) y `package.json` (frontend). |

### RNF10 — Escalabilidad y Multi-tenencia

| Código | Descripción |
|--------|-------------|
| RNF10.01 | El sistema debe soportar múltiples sucursales con datos aislados por alcance de usuario. |
| RNF10.02 | El sistema debe soportar múltiples almacenes por sucursal. |
| RNF10.03 | El sistema debe ser multi-usuario con sesiones POS concurrentes en diferentes dispositivos. |

---

## Módulos del Sistema

| Módulo | Descripción |
|--------|-------------|
| **Autenticación** | Login, JWT, gestión de usuarios, roles y permisos. |
| **POS (Venta Rápida)** | Carrito de venta, escáner de códigos, sincronización WebSocket, órdenes en espera. |
| **Caja** | Sesiones de caja, arqueo, movimientos de ingreso/egreso, reportes Z. |
| **Inventario** | Productos, categorías, stock, lotes, proveedores, imágenes, importación/exportación Excel. |
| **Operaciones** | Compras, transferencias entre almacenes, movimientos de stock, borradores. |
| **Preparados** | Órdenes de preparación, anticipos, notificaciones WhatsApp. |
| **Calculadora** | Control de consumo de bases de tintura, cuadre de litros. |
| **Reportes** | Dashboard KPIs, gráficos, reportes exportables. |
| **Solicitudes** | Flujo de aprobación para acciones sensibles. |
| **Clientes** | Registro y gestión de clientes. |
| **Sucursales** | Gestión de sucursales y almacenes. |
| **Configuración** | Parámetros globales del sistema. |
| **Auditoría** | Registro automático de cambios en entidades. |
| **Notificaciones** | WebSocket, buzón de notificaciones. |

---

## Diagrama de Módulos

```
┌─────────────────────────────────────────────────────────────┐
│                     Saavedra Colors POS                      │
├─────────────┬─────────────┬──────────────┬──────────────────┤
│  Frontend   │   Backend   │   Database   │  Infraestructura │
│  Angular 21 │  FastAPI    │  PostgreSQL  │  Docker + Nginx  │
│  TypeScript │  Python 3.13│  17 Alpine   │  WSL2 + Windows  │
└─────────────┴─────────────┴──────────────┴──────────────────┘
```

---

## Diagrama de Clases (Mermaid)

```mermaid
classDiagram
    direction TB

    %% ================================================================
    %% MÓDULO AUTENTICACIÓN
    %% ================================================================
    class Permiso {
        +UUID id
        +String codigo
        +String nombre
        +String descripcion
        +DateTime created_at
        +DateTime updated_at
    }

    class Rol {
        +UUID id
        +String nombre
        +String descripcion
        +DateTime created_at
        +DateTime updated_at
    }

    class RolPermiso {
        +UUID rol_id FK
        +UUID permiso_id FK
    }

    class Usuario {
        +UUID id
        +String nombre_usuario UK
        +String correo
        +String password_hash
        +UUID rol_id FK
        +UUID sucursal_id FK
        +Boolean esta_activo
        +Boolean debe_cambiar_password
        +DateTime created_at
        +DateTime updated_at
    }

    %% ================================================================
    %% MÓDULO INVENTARIO
    %% ================================================================
    class Sucursal {
        +UUID id
        +String nombre
        +String direccion
        +String telefono
        +UUID almacen_principal_id FK
        +Decimal meta_ganancia
        +Decimal penalizacion_preparados_pct
        +DateTime created_at
        +DateTime updated_at
    }

    class Almacen {
        +UUID id
        +UUID sucursal_id FK
        +String nombre
        +DateTime created_at
        +DateTime updated_at
    }

    class Categoria {
        +UUID id
        +String nombre
        +UUID padre_id FK
        +Boolean controlar_stock_default
        +String color_pastel
        +DateTime created_at
        +DateTime updated_at
    }

    class Proveedor {
        +UUID id
        +String nombre
        +String nit
        +String telefono
        +Boolean esta_activo
        +DateTime created_at
        +DateTime updated_at
    }

    class Producto {
        +UUID id
        +String codigo
        +String codigo_barras
        +String nombre
        +String color
        +Decimal precio_compra
        +Decimal precio_venta
        +String unidad
        +UUID categoria_id FK
        +Boolean controlar_stock
        +Boolean usa_conversion
        +Decimal factor_conversion
        +Decimal equivalencia_litros
        +String imagen_url
        +Boolean esta_activo
        +DateTime created_at
        +DateTime updated_at
    }

    class Stock {
        +UUID id
        +UUID producto_id FK
        +UUID almacen_id FK
        +Decimal cantidad
        +DateTime created_at
        +DateTime updated_at
    }

    class Lote {
        +UUID id
        +String numero_lote
        +DateTime fecha_vencimiento
        +DateTime created_at
    }

    class LoteItem {
        +UUID id
        +UUID lote_id FK
        +UUID producto_id FK
        +UUID almacen_id FK
        +Decimal costo_unitario
        +Decimal cantidad_original
        +Decimal cantidad_restante
        +DateTime created_at
    }

    class HistorialPrecio {
        +UUID id
        +UUID producto_id FK
        +UUID usuario_id FK
        +Decimal precio_compra_anterior
        +Decimal precio_compra_nuevo
        +Decimal precio_venta_anterior
        +Decimal precio_venta_nuevo
        +DateTime created_at
    }

    class Compra {
        +UUID id
        +String numero
        +UUID proveedor_id FK
        +UUID almacen_id FK
        +UUID usuario_id FK
        +Decimal total
        +Boolean anulada
        +String motivo_anulacion
        +DateTime fecha
        +DateTime created_at
        +DateTime updated_at
    }

    class DetalleCompra {
        +UUID id
        +UUID compra_id FK
        +UUID producto_id FK
        +UUID lote_item_id FK
        +Decimal cantidad
        +Decimal costo_unitario
        +Decimal subtotal
    }

    class Transferencia {
        +UUID id
        +String numero
        +UUID almacen_origen_id FK
        +UUID almacen_destino_id FK
        +UUID usuario_id FK
        +String estado
        +String motivo_cancelacion
        +DateTime fecha
        +DateTime created_at
        +DateTime updated_at
    }

    class DetalleTransferencia {
        +UUID id
        +UUID transferencia_id FK
        +UUID producto_id FK
        +UUID lote_item_id FK
        +Decimal cantidad
    }

    class MovimientoStock {
        +UUID id
        +UUID producto_id FK
        +UUID almacen_id FK
        +String tipo
        +Decimal cantidad
        +Decimal stock_antes
        +Decimal stock_despues
        +String referencia_tipo
        +UUID referencia_id
        +Boolean anulado
        +DateTime created_at
    }

    class OperacionSecuencia {
        +UUID id
        +UUID sucursal_id FK
        +String tipo
        +Integer anio
        +Integer secuencia
    }

    class OperacionBorrador {
        +UUID id
        +UUID usuario_id FK
        +UUID sucursal_id FK
        +String tipo
        +JSONB payload
        +DateTime created_at
        +DateTime updated_at
    }

    class ConsumoBase {
        +UUID id
        +UUID producto_id FK
        +UUID almacen_id FK
        +UUID usuario_id FK
        +Decimal galones
        +Decimal cuartos
        +Decimal botellas
        +Decimal litros_equivalentes
        +Boolean anulado
        +DateTime fecha
        +DateTime created_at
    }

    %% ================================================================
    %% MÓDULO VENTAS
    %% ================================================================
    class Cliente {
        +UUID id
        +String nombre_completo
        +String nit
        +String telefono
        +Boolean esta_activo
        +DateTime created_at
        +DateTime updated_at
    }

    class SesionCaja {
        +UUID id
        +UUID usuario_id FK
        +UUID sucursal_id FK
        +Decimal monto_apertura
        +Decimal monto_real
        +String estado
        +DateTime fecha_apertura
        +DateTime fecha_cierre
        +DateTime created_at
        +DateTime updated_at
    }

    class MovimientoCaja {
        +UUID id
        +UUID sesion_caja_id FK
        +UUID usuario_id FK
        +String tipo
        +Decimal monto
        +String concepto
        +String comprobante
        +DateTime created_at
    }

    class Venta {
        +UUID id
        +String numero_nota
        +UUID cliente_id FK
        +UUID usuario_id FK
        +UUID sesion_caja_id FK
        +UUID sucursal_id FK
        +UUID orden_preparado_id FK
        +Decimal total
        +Decimal descuento
        +String metodo_pago
        +Boolean anulada
        +String motivo_anulacion
        +DateTime fecha
        +DateTime created_at
        +DateTime updated_at
    }

    class DetalleVenta {
        +UUID id
        +UUID venta_id FK
        +UUID producto_id FK
        +Decimal cantidad
        +Decimal costo_unitario
        +Decimal precio_unitario
        +Decimal subtotal
        +Decimal descuento
        +Decimal cantidad_devuelta
    }

    class DetalleVentaLote {
        +UUID id
        +UUID detalle_venta_id FK
        +UUID lote_item_id FK
        +Decimal cantidad
    }

    class Devolucion {
        +UUID id
        +String numero
        +UUID venta_id FK
        +UUID usuario_id FK
        +UUID almacen_id FK
        +Decimal total
        +String motivo
        +Boolean anulada
        +DateTime fecha
        +DateTime created_at
    }

    class DetalleDevolucion {
        +UUID id
        +UUID devolucion_id FK
        +UUID detalle_venta_id FK
        +Decimal cantidad
        +Decimal precio_unitario
        +Decimal subtotal
    }

    class OrdenEnEspera {
        +UUID id
        +UUID usuario_id FK
        +UUID sucursal_id FK
        +JSONB items
        +DateTime created_at
    }

    class PosSession {
        +UUID id
        +UUID usuario_id FK
        +UUID sucursal_id FK
        +String estado
        +DateTime created_at
        +DateTime updated_at
    }

    class PosSessionItem {
        +UUID id
        +UUID pos_session_id FK
        +UUID producto_id FK
        +Decimal cantidad
        +Decimal precio_unitario
        +Decimal descuento
        +DateTime created_at
    }

    %% ================================================================
    %% MÓDULO PREPARADOS
    %% ================================================================
    class OrdenPreparado {
        +UUID id
        +String numero_ticket
        +UUID sucursal_id FK
        +UUID usuario_id FK
        +UUID cliente_id FK
        +String nombre_cliente
        +String telefono_cliente
        +String codigo_color
        +String descripcion_preparado
        +String urgencia
        +DateTime fecha_entrega_estimada
        +String estado
        +Decimal total
        +Decimal monto_a_cuenta
        +Decimal saldo
        +String motivo_anulacion
        +Boolean notificacion_whatsapp_enviada
        +DateTime created_at
        +DateTime updated_at
    }

    class AnticipoPreparado {
        +UUID id
        +UUID orden_preparado_id FK
        +UUID usuario_id FK
        +Decimal monto
        +String metodo_pago
        +DateTime fecha
        +DateTime created_at
    }

    class AplicacionAnticipo {
        +UUID id
        +UUID venta_id FK
        +UUID anticipo_id FK
        +Decimal monto_aplicado
        +DateTime created_at
    }

    %% ================================================================
    %% MÓDULO SOLICITUDES
    %% ================================================================
    class Solicitud {
        +UUID id
        +UUID usuario_solicitante_id FK
        +UUID usuario_aprobador_id FK
        +String tipo
        +String modulo
        +String estado
        +JSONB payload
        +String motivo_rechazo
        +DateTime created_at
        +DateTime updated_at
    }

    %% ================================================================
    %% MÓDULO NOTIFICACIONES / WHATSAPP / CONFIG / AUDITORÍA
    %% ================================================================
    class Notificacion {
        +UUID id
        +UUID usuario_id FK
        +String titulo
        +String mensaje
        +Boolean leida
        +String tipo
        +String referencia_tipo
        +UUID referencia_id
        +DateTime created_at
    }

    class MensajeWhatsapp {
        +UUID id
        +UUID orden_preparado_id FK
        +String telefono_destino
        +String mensaje
        +String estado_envio
        +String respuesta_api
        +DateTime created_at
    }

    class ConfiguracionSistema {
        +UUID id
        +String clave UK
        +String valor
        +String descripcion
        +DateTime created_at
        +DateTime updated_at
    }

    class LogAuditoria {
        +UUID id
        +UUID usuario_id FK
        +String tabla
        +UUID registro_id
        +String operacion
        +JSONB valores_anteriores
        +JSONB valores_nuevos
        +String direccion_ip
        +DateTime created_at
    }

    %% ================================================================
    %% RELACIONES — MÓDULO AUTENTICACIÓN
    %% ================================================================
    RolPermiso ..|> Rol : "rol_id"
    RolPermiso ..|> Permiso : "permiso_id"
    Rol "1" -- "1..*" RolPermiso : "tiene"
    Permiso "1" -- "1..*" RolPermiso : "asignado a"
    Usuario "1..*" -- "1" Rol : "rol_id"
    Usuario "1..*" -- "1" Sucursal : "sucursal_id"

    %% ================================================================
    %% RELACIONES — MÓDULO INVENTARIO
    %% ================================================================
    Sucursal "1" -- "1..*" Almacen : "almacenes"
    Sucursal "1" --o "1" Almacen : "almacen_principal"
    Categoria "1" --o "1..*" Categoria : "subcategorías"
    Producto "1..*" -- "1" Categoria : "categoria_id"
    Producto "1" -- "1..*" Stock : "stock por almacén"
    Stock "1..*" -- "1" Almacen : "almacen_id"
    Producto "1" -- "1..*" HistorialPrecio : "historial"
    HistorialPrecio "1..*" -- "1" Usuario : "usuario_id"

    Compra "1..*" -- "1" Proveedor : "proveedor_id"
    Compra "1..*" -- "1" Almacen : "almacen_id"
    Compra "1..*" -- "1" Usuario : "usuario_id"
    Compra "1" -- "1..*" DetalleCompra : "detalle"
    DetalleCompra "1..*" -- "1" Producto : "producto_id"
    DetalleCompra "1..*" --o "1" LoteItem : "lote_item_id"

    Transferencia "1..*" -- "1" Almacen : "almacen_origen"
    Transferencia "1..*" -- "1" Almacen : "almacen_destino"
    Transferencia "1..*" -- "1" Usuario : "usuario_id"
    Transferencia "1" -- "1..*" DetalleTransferencia : "detalle"
    DetalleTransferencia "1..*" -- "1" Producto : "producto_id"
    DetalleTransferencia "1..*" --o "1" LoteItem : "lote_item_id"

    Lote "1" -- "1..*" LoteItem : "items"
    LoteItem "1..*" -- "1" Producto : "producto_id"
    LoteItem "1..*" -- "1" Almacen : "almacen_id"

    MovimientoStock "1..*" -- "1" Producto : "producto_id"
    MovimientoStock "1..*" -- "1" Almacen : "almacen_id"

    ConsumoBase "1..*" -- "1" Producto : "producto_id"
    ConsumoBase "1..*" -- "1" Almacen : "almacen_id"
    ConsumoBase "1..*" -- "1" Usuario : "usuario_id"

    OperacionSecuencia "1..*" -- "1" Sucursal : "sucursal_id"
    OperacionBorrador "1..*" -- "1" Usuario : "usuario_id"
    OperacionBorrador "1..*" -- "1" Sucursal : "sucursal_id"

    %% ================================================================
    %% RELACIONES — MÓDULO VENTAS
    %% ================================================================
    Venta "1..*" --o "1" Cliente : "cliente_id"
    Venta "1..*" -- "1" Usuario : "usuario_id"
    Venta "1..*" -- "1" SesionCaja : "sesion_caja_id"
    Venta "1..*" -- "1" Sucursal : "sucursal_id"
    Venta "1" -- "1..*" DetalleVenta : "detalle"
    DetalleVenta "1..*" -- "1" Producto : "producto_id"
    DetalleVenta "1" -- "1..*" DetalleVentaLote : "lotes_consumidos"
    DetalleVentaLote "1..*" -- "1" LoteItem : "lote_item_id"

    Devolucion "1..*" -- "1" Venta : "venta_id"
    Devolucion "1..*" -- "1" Usuario : "usuario_id"
    Devolucion "1..*" -- "1" Almacen : "almacen_id"
    Devolucion "1" -- "1..*" DetalleDevolucion : "detalle"
    DetalleDevolucion "1..*" -- "1" DetalleVenta : "detalle_venta_id"

    SesionCaja "1..*" -- "1" Usuario : "usuario_id"
    SesionCaja "1..*" -- "1" Sucursal : "sucursal_id"
    SesionCaja "1" -- "1..*" MovimientoCaja : "movimientos"
    MovimientoCaja "1..*" -- "1" Usuario : "usuario_id"

    OrdenEnEspera "1..*" -- "1" Usuario : "usuario_id"
    OrdenEnEspera "1..*" -- "1" Sucursal : "sucursal_id"

    PosSession "1..*" -- "1" Usuario : "usuario_id"
    PosSession "1..*" -- "1" Sucursal : "sucursal_id"
    PosSession "1" -- "1..*" PosSessionItem : "items"
    PosSessionItem "1..*" -- "1" Producto : "producto_id"

    %% ================================================================
    %% RELACIONES — MÓDULO PREPARADOS
    %% ================================================================
    OrdenPreparado "1..*" -- "1" Sucursal : "sucursal_id"
    OrdenPreparado "1..*" -- "1" Usuario : "usuario_id"
    OrdenPreparado "1..*" --o "1" Cliente : "cliente_id"
    OrdenPreparado "1" -- "1..*" AnticipoPreparado : "anticipos"
    AnticipoPreparado "1..*" -- "1" Usuario : "usuario_id"
    Venta "1..*" --o "1" OrdenPreparado : "orden_preparado_id"
    AplicacionAnticipo "1..*" -- "1" Venta : "venta_id"
    AplicacionAnticipo "1..*" -- "1" AnticipoPreparado : "anticipo_id"

    %% ================================================================
    %% RELACIONES — SOLICITUDES / NOTIFICACIONES / WHATSAPP / AUDITORÍA
    %% ================================================================
    Solicitud "1..*" -- "1" Usuario : "solicitante"
    Solicitud "1..*" --o "1" Usuario : "aprobador"

    Notificacion "1..*" -- "1" Usuario : "usuario_id"

    MensajeWhatsapp "1..*" -- "1" OrdenPreparado : "orden_preparado_id"

    LogAuditoria "1..*" --o "1" Usuario : "usuario_id"
```

---

## Diagrama de Módulos (Arquitectura del Sistema)

```mermaid
graph TB
    subgraph Frontend["Frontend — Angular 21"]
        direction LR
        A[Login]
        B[POS - Venta Rápida]
        C[Caja]
        D[Inventario]
        E[Operaciones]
        F[Preparados]
        G[Calculadora]
        H[Reportes y Dashboard]
        I[Solicitudes]
        J[Admin: Usuarios / Roles / Sucursales / Config]
    end

    subgraph Backend["Backend — FastAPI + Python 3.13"]
        direction LR
        K["/auth"]
        L["/sales"]
        M["/inventory"]
        N["/reports"]
        O["/dashboard"]
        P["/calculator"]
        Q["/prepared-orders"]
        R["/requests"]
        S["/config"]
        T["/notifications"]
        U["/ws (WebSocket)"]
    end

    subgraph Infra["Infraestructura"]
        V[(PostgreSQL 17)]
        W[Docker + Nginx]
        X[WSL2 + Windows 10 Pro]
    end

    Frontend --> Backend
    Backend --> V
    W --> Frontend
    W --> Backend
    W --> V
    X --> W
```

---

## Diagramas de Secuencia (Mermaid)

### 1. Flujo de Venta Rápida (POS)

```mermaid
sequenceDiagram
    actor C as Cajero/Vendedor
    participant FE as Frontend (Angular)
    participant API as Backend (FastAPI)
    participant DB as PostgreSQL
    participant WS as WebSocket Server

    C->>FE: Inicia sesión POS
    FE->>API: POST /sales/pos-session
    API->>DB: INSERT INTO pos_sessions
    DB-->>API: sesión creada
    API-->>FE: session_id, estado="activa"

    loop Por cada producto
        C->>FE: Escanea/Busca producto
        FE->>API: GET /inventory/productos?search=xxx
        API->>DB: SELECT productos + stock + imágenes
        DB-->>API: datos del producto
        API-->>FE: producto (código, nombre, precio, stock, imagen)

        C->>FE: Agrega cantidad al carrito
        FE->>API: POST /sales/pos-session/{id}/items
        API->>DB: INSERT INTO pos_session_items
        DB-->>API: item agregado
        API-->>FE: carrito actualizado
        API-->>WS: broadcast "cart_updated" a otros dispositivos
        WS-->>FE: notificación de sincronización
    end

    alt Con cliente
        C->>FE: Selecciona cliente
        FE->>API: GET /sales/clientes?search=xxx
        API->>DB: SELECT clientes
        DB-->>API: datos del cliente
        API-->>FE: cliente seleccionado
    end

    C->>FE: Aplica descuento (% o monto)
    FE->>FE: Recalcula totales (subtotal - descuento)

    C->>FE: Confirma venta
    FE->>API: POST /sales/ventas
    Note over API: Valida stock disponible<br/>Verifica sesión de caja activa<br/>Calcula consumo FIFO de lotes

    API->>DB: BEGIN TRANSACTION
    API->>DB: INSERT INTO ventas + detalle_ventas
    API->>DB: INSERT INTO detalle_venta_lotes (FIFO)
    API->>DB: UPDATE stock SET cantidad = cantidad - vendida
    API->>DB: UPDATE lote_items SET cantidad_restante -=
    API->>DB: INSERT INTO movimientos_stock (tipo=salida)
    API->>DB: COMMIT TRANSACTION

    DB-->>API: venta registrada

    API-->>FE: venta confirmada (id, número_nota, total)
    API-->>WS: broadcast "sale_completed"
    WS-->>FE: notificación a otros dispositivos

    FE->>FE: Genera comprobante (PDF/impresión)
    FE-->>C: Venta completada ✓
```

### 2. Flujo de Apertura y Cierre de Caja

```mermaid
sequenceDiagram
    actor C as Cajero
    participant FE as Frontend
    participant API as Backend
    participant DB as PostgreSQL

    %% APERTURA
    C->>FE: Ingresa monto de apertura
    FE->>API: POST /sales/caja/apertura
    Note over API: Verifica que no exista<br/>sesión activa del usuario<br/>en esta sucursal

    API->>DB: INSERT INTO sesiones_caja<br/>(usuario_id, sucursal_id,<br/>monto_apertura, estado="abierta")
    DB-->>API: sesión creada
    API-->>FE: sesión_caja (id, fecha_apertura)
    FE-->>C: Caja abierta ✓

    Note over C,DB: ─── Durante el día: ventas y movimientos ───

    loop Ventas del día
        FE->>API: POST /sales/ventas
        API->>DB: INSERT venta (sesion_caja_id=activa)
    end

    loop Movimientos de caja
        C->>FE: Registra ingreso/egreso
        FE->>API: POST /sales/caja/movimiento
        API->>DB: INSERT INTO movimientos_caja<br/>(sesion_caja_id, tipo, monto, concepto)
        DB-->>API: movimiento registrado
        API-->>FE: movimiento confirmado
    end

    %% CIERRE
    C->>FE: Solicita cierre con monto real
    FE->>API: POST /sales/caja/cerrar
    Note over API: Calcula:<br/>total_ventas + ingresos - egresos<br/>vs monto_real

    API->>DB: SELECT SUM(ventas)<br/>SELECT movimientos_caja
    DB-->>API: datos de conciliación

    API->>DB: UPDATE sesiones_caja<br/>SET monto_real, estado="cerrada",<br/>fecha_cierre=NOW()
    DB-->>API: cierre registrado

    API-->>FE: Reporte Z (resumen + detalle + diferencia)
    FE->>FE: Muestra reporte Z en pantalla
    FE-->>C: Caja cerrada ✓ + Conciliación
```

### 3. Flujo de Transferencia entre Almacenes

```mermaid
sequenceDiagram
    actor A as Almacenista
    participant FE as Frontend
    participant API as Backend
    participant DB as PostgreSQL

    A->>FE: Crea transferencia
    FE->>API: POST /inventory/transferencias
    Note over API: Valida permisos<br/>almacén origen pertenece<br/>a sucursal del usuario

    loop Por cada producto
        A->>FE: Selecciona producto y cantidad
        FE->>FE: Agrega item al borrador
    end

    A->>FE: Envía transferencia
    FE->>API: POST /inventory/transferencias (payload completo)
    Note over API: Valida stock disponible<br/>en almacén origen<br/>Genera número de operación

    API->>DB: BEGIN TRANSACTION
    API->>DB: INSERT INTO transferencias (estado="pendiente")
    API->>DB: INSERT INTO detalle_transferencias
    API->>DB: INSERT INTO movimientos_stock<br/>(tipo="transferencia_out",<br/>en almacén origen)
    API->>DB: COMMIT TRANSACTION

    DB-->>API: transferencia creada
    API-->>FE: transferencia (id, número, estado="pendiente")
    FE-->>A: Transferencia creada ✓

    Note over A,DB: ─── El almacenista destino confirma recepción ───

    A->>FE: Confirma recepción
    FE->>API: POST /inventory/transferencias/{id}/confirmar

    API->>DB: BEGIN TRANSACTION
    API->>DB: UPDATE transferencias SET estado="completado"
    API->>DB: INSERT INTO movimientos_stock<br/>(tipo="transferencia_in",<br/>en almacén destino)
    API->>DB: UPDATE stock en almacén destino (+)
    API->>DB: COMMIT TRANSACTION

    DB-->>API: transferencia completada
    API-->>FE: transferencia actualizada
    FE-->>A: Recepción confirmada ✓

    alt Cancelar transferencia
        A->>FE: Cancela transferencia
        FE->>API: POST /inventory/transferencias/{id}/anular
        API->>DB: UPDATE movimientos_stock (anulado=true)
        API->>DB: UPDATE transferencias (estado="cancelado")
        API->>DB: UPDATE stock en almacén origen (+ reversión)
        DB-->>API: cancelación registrada
        API-->>FE: transferencia cancelada
    end
```

### 4. Flujo de Orden Preparada + WhatsApp

```mermaid
sequenceDiagram
    actor V as Vendedor
    actor P as Preparador (Tintorero)
    actor Cl as Cliente
    participant FE as Frontend
    participant API as Backend
    participant DB as PostgreSQL
    participant WA as WhatsApp Cloud API

    %% REGISTRO DE ORDEN
    V->>FE: Registra pedido de preparado
    FE->>API: POST /prepared-orders
    Note over API: Datos: cliente, teléfono,<br/>código de color, descripción,<br/>urgencia, fecha estimada

    API->>DB: INSERT INTO ordenes_preparados<br/>(estado="pendiente",<br/>numero_ticket autogenerado)
    DB-->>API: orden creada
    API-->>FE: orden (id, ticket, estado)
    FE-->>V: Orden registrada ✓

    Note over V,Cl: ─── Cliente puede dejar anticipo ───

    opt Cliente deja anticipo
        V->>FE: Registra anticipo
        FE->>API: POST /prepared-orders/{id}/anticipos
        API->>DB: INSERT INTO anticipos_preparados<br/>UPDATE saldo = total - monto_a_cuenta
        DB-->>API: anticipo registrado
        API-->>FE: anticipo confirmado
    end

    Note over V,WA: ─── Preparador inicia trabajo ───

    P->>FE: Cambia estado a "en proceso"
    FE->>API: PUT /prepared-orders/{id}/estado
    API->>DB: UPDATE ordenes_preparados<br/>SET estado="en_proceso"
    API-->>FE: estado actualizado

    Note over P: ─── Preparador termina la mezcla ───

    P->>FE: Marca como "listo"
    FE->>API: PUT /prepared-orders/{id}/estado
    API->>DB: UPDATE ordenes_preparados<br/>SET estado="listo"

    API->>WA: POST mensaje WhatsApp<br/>"Su pedido #TICKET está listo<br/>para recoger en Saavedra Colors"
    WA-->>API: mensaje enviado ✓
    API->>DB: UPDATE notificacion_whatsapp_enviada=true<br/>INSERT INTO mensajes_whatsapp
    API-->>FE: Pedido listo + WhatsApp enviado
    FE-->>P: Estado actualizado ✓
    WA-->>Cl: 📱 "Su pedido #TICKET está listo..."

    Note over V,DB: ─── Cliente llega a recoger ───

    V->>FE: Convierte orden en venta
    FE->>API: POST /sales/ventas (con orden_preparado_id)

    API->>DB: BEGIN TRANSACTION
    API->>DB: INSERT INTO ventas + detalle
    API->>DB: UPDATE ordenes_preparados<br/>SET estado="recogido"
    API->>DB: INSERT INTO aplicaciones_anticipos<br/>(si hay anticipos previos)
    API->>DB: COMMIT TRANSACTION

    DB-->>API: venta registrada
    API-->>FE: venta confirmada
    FE-->>V: Pedido entregado ✓

    alt Cliente no recoge (anular)
        V->>FE: Anula orden
        FE->>API: PUT /prepared-orders/{id}/anular
        API->>DB: UPDATE ordenes_preparados<br/>SET estado="anulado", motivo
        API-->>FE: orden anulada
    end
```

### 5. Flujo de Autenticación y Autorización

```mermaid
sequenceDiagram
    actor U as Usuario
    participant FE as Frontend (Angular)
    participant API as Backend (FastAPI)
    participant DB as PostgreSQL
    participant Cache as Rate Limiter (CacheTools)

    U->>FE: Ingresa usuario y contraseña
    FE->>API: POST /auth/login

    API->>Cache: Verifica límite de intentos (usuario+IP)
    alt Límite excedido
        Cache-->>API: rate limit alcanzado
        API-->>FE: 429 Too Many Requests
        FE-->>U: Demasiados intentos. Espere 15 min.
    else Intento permitido
        Cache-->>API: ok

        API->>DB: SELECT usuario WHERE nombre_usuario
        DB-->>API: usuario + password_hash + rol + permisos

        alt Credenciales inválidas
            API-->>FE: 401 Unauthorized
            FE-->>U: Usuario o contraseña incorrectos
        else Usuario inactivo
            API-->>FE: 403 Forbidden
            FE-->>U: Usuario desactivado
        else Credenciales válidas
            API->>API: bcrypt.verify(password, hash)
            API->>API: Genera JWT (exp 8h, sub=user_id)
            API-->>FE: 200 OK { access_token, user, role, permissions, sucursal }

            FE->>FE: Almacena token en localStorage
            FE->>FE: Carga layout según rol (admin/vendedor)
            FE->>FE: Inicia conexión WebSocket con token

            alt Primer inicio de sesión (debe_cambiar_password)
                FE->>U: Redirige a pantalla de cambio de contraseña
                U->>FE: Ingresa nueva contraseña
                FE->>API: POST /auth/usuarios/{id}/cambiar-password
                API->>DB: UPDATE password_hash, debe_cambiar_password=false
                API-->>FE: contraseña actualizada
                FE-->>U: Contraseña cambiada ✓ → Dashboard
            else Inicio normal
                FE->>API: GET /auth/me/context
                API-->>FE: contexto completo del usuario
                FE-->>U: Bienvenido al Dashboard ✓
            end
        end
    end

    Note over FE,API: ─── Peticiones subsecuentes ───

    loop Cada petición autenticada
        FE->>API: GET/POST/PUT/DELETE /modulo/endpoint<br/>(Header: Authorization Bearer JWT)

        API->>API: Decodifica y valida JWT
        alt Token expirado o inválido
            API-->>FE: 401 Unauthorized
            FE->>FE: AuthInterceptor redirige a /login
        else Token válido
            API->>DB: SELECT usuario + rol + permisos
            API->>API: Verifica permiso requerido por endpoint
            alt Sin permiso
                API-->>FE: 403 Forbidden
                FE-->>U: No tiene permisos para esta acción
            else Con permiso
                API->>API: Verifica alcance de sucursal (no-admin)
                API->>DB: Ejecuta operación solicitada
                DB-->>API: resultado
                API-->>FE: respuesta exitosa
            end
        end
    end
```

### 6. Flujo de Solicitud de Aprobación (Anular Venta)

```mermaid
sequenceDiagram
    actor V as Vendedor
    actor Admin as Administrador
    participant FE as Frontend
    participant API as Backend
    participant DB as PostgreSQL
    participant WS as WebSocket

    V->>FE: Intenta anular una venta
    FE->>API: POST /sales/solicitudes
    Note over API: Vendedor no tiene<br/>permiso "ventas_anular"

    API->>DB: INSERT INTO solicitudes<br/>(tipo="anular_venta",<br/>estado="pendiente",<br/>payload={venta_id, motivo})
    DB-->>API: solicitud creada
    API-->>WS: broadcast "new_request" a admins
    WS-->>FE: notificación al admin
    API-->>FE: solicitud enviada para aprobación
    FE-->>V: Solicitud enviada ✓. Esperando aprobación.

    Note over Admin,DB: ─── Admin revisa solicitudes ───

    Admin->>FE: Abre bandeja de solicitudes
    FE->>API: GET /requests (estado="pendiente")
    API->>DB: SELECT solicitudes pendientes
    DB-->>API: lista de solicitudes
    API-->>FE: solicitudes pendientes

    Admin->>FE: Revisa detalle de solicitud

    alt Admin APRUEBA
        Admin->>FE: Aprueba solicitud
        FE->>API: PUT /requests/{id}/aprobar

        API->>DB: BEGIN TRANSACTION
        API->>DB: UPDATE solicitudes<br/>SET estado="aprobada",<br/>usuario_aprobador_id=admin
        API->>DB: UPDATE ventas SET anulada=true,<br/>motivo_anulacion
        API->>DB: UPDATE stock (+ reversión)
        API->>DB: INSERT INTO movimientos_stock<br/>(tipo="entrada", por anulación)
        API->>DB: UPDATE solicitudes SET estado="ejecutada"
        API->>DB: COMMIT TRANSACTION
        DB-->>API: ejecutada

        API-->>WS: broadcast "request_executed"
        WS-->>FE: notificación al vendedor
        API-->>FE: solicitud ejecutada
        FE-->>Admin: Venta anulada ✓
        FE-->>V: Tu solicitud fue aprobada ✓

    else Admin RECHAZA
        Admin->>FE: Rechaza con motivo
        FE->>API: PUT /requests/{id}/rechazar
        API->>DB: UPDATE solicitudes<br/>SET estado="rechazada",<br/>motivo_rechazo,<br/>usuario_aprobador_id=admin
        DB-->>API: rechazada

        API-->>WS: broadcast "request_rejected"
        WS-->>FE: notificación al vendedor
        API-->>FE: solicitud rechazada
        FE-->>Admin: Solicitud rechazada ✓
        FE-->>V: Tu solicitud fue rechazada. Motivo: xxx
    end
```

### 7. Flujo de Sincronización POS Multi-dispositivo (WebSocket)

```mermaid
sequenceDiagram
    actor V1 as Vendedor (PC 1)
    actor V2 as Vendedor (PC 2)
    participant FE1 as Frontend PC1
    participant FE2 as Frontend PC2
    participant WS as WebSocket Server
    participant API as Backend
    participant DB as PostgreSQL

    Note over V1,V2: Ambos comparten la misma sesión POS

    V1->>FE1: Inicia sesión POS
    FE1->>API: POST /sales/pos-session
    API->>DB: INSERT pos_sessions
    API-->>FE1: session_id
    FE1->>WS: Conecta WebSocket (token JWT)
    WS-->>FE1: conectado ✓

    V2->>FE2: Abre POS en otra PC
    FE2->>API: GET /sales/pos-session/active
    API->>DB: SELECT pos_session activa
    API-->>FE2: session_id (misma sesión)
    FE2->>WS: Conecta WebSocket (token JWT)
    WS-->>FE2: conectado ✓
    FE2->>API: GET /sales/pos-session/{id}/items
    API-->>FE2: items actuales del carrito

    Note over V1,DB: ─── PC1 agrega producto ───

    V1->>FE1: Agrega "Esmalte Blanco" x2
    FE1->>API: POST /sales/pos-session/{id}/items
    API->>DB: INSERT pos_session_items
    API-->>FE1: carrito actualizado
    API-->>WS: event: "cart_updated"<br/>data: {items, totales}

    WS-->>FE2: event: "cart_updated"
    FE2->>FE2: Actualiza carrito en pantalla
    FE2-->>V2: 🔄 Carrito sincronizado

    Note over V1,DB: ─── PC2 modifica cantidad ───

    V2->>FE2: Cambia cantidad a x3
    FE2->>API: PUT /sales/pos-session/{id}/items/{item_id}
    API->>DB: UPDATE pos_session_items
    API-->>FE2: item actualizado
    API-->>WS: event: "cart_updated"

    WS-->>FE1: event: "cart_updated"
    FE1->>FE1: Actualiza carrito en PC1
    FE1-->>V1: 🔄 Cantidad actualizada por PC2

    Note over V1,DB: ─── PC1 completa la venta ───

    V1->>FE1: Confirma venta
    FE1->>API: POST /sales/ventas
    API->>DB: INSERT venta + detalle + actualiza stock
    API->>API: Cierra pos_session (estado="completed")
    API-->>FE1: venta completada ✓
    API-->>WS: event: "sale_completed"<br/>data: {venta_id, numero_nota, total}

    WS-->>FE2: event: "sale_completed"
    FE2->>FE2: Limpia carrito, muestra confirmación
    FE2-->>V2: ✅ Venta completada desde PC1. Carrito limpiado.
```

---

*Documento generado a partir del análisis del código fuente, modelos de datos, endpoints API y documentación técnica existente.*
