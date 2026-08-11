# Memoria Técnica Para IA

Este archivo es la memoria de trabajo del proyecto. Debe leerse antes de hacer cambios para evitar soluciones tipo "frankenstein", duplicaciones, inconsistencias de fechas, seguridad parcial o lógica repartida entre frontend y backend.

## Objetivo Del Sistema

Sistema POS fullstack para tienda de pinturas con ventas, caja, inventario, compras, transferencias, reportes y dashboard BI.

El sistema trabaja con múltiples sucursales y almacenes. La seguridad real debe estar en backend. El frontend solo mejora experiencia de usuario.

## Stack Principal

- Backend: FastAPI, SQLAlchemy, PostgreSQL, Alembic.
- Frontend: Angular, Angular Material, SCSS.
- Base de datos: PostgreSQL en UTC.
- Contenedores: Docker Compose.
- Zona horaria negocio: `America/La_Paz`.
- Python local del host: usar `python3`, no `python`.
- Migraciones en Docker: usar `docker compose run --rm backend alembic upgrade head` desde `backend_pos`.

## Estructura General

- `backend_pos/app/core/`: configuración, dependencias, seguridad, helpers centrales.
- `backend_pos/app/core/scope.py`: reglas centrales de sucursal, almacén, venta, caja y transferencia.
- `backend_pos/app/core/timezone.py`: reglas centrales de fechas Bolivia/UTC.
- `backend_pos/app/modules/sales/`: ventas, caja, sesiones, movimientos de caja.
- `backend_pos/app/modules/inventory/`: productos, stock, compras, operaciones, transferencias, modelo `ConsumoBase` para tracking de consumo de máquina.
- `backend_pos/app/modules/calculator/`: calculadora de control de bases (consumo a máquina, cuadre/reconciliación). Schemas y router.
- `backend_pos/app/modules/delivery/`: proformas delivery, asignaciones, entregas, ubicaciones, visitas y conversión a venta.
- `backend_pos/app/core/websocket_manager.py`: manager central WebSocket, eventos globales y helper `broadcast_delivery_update()`.
- `backend_pos/app/modules/reports/`: reportes y dashboard.
- `backend_pos/app/modules/config/`: configuración WhatsApp, política de precios y backups.
- `backend_pos/alembic/versions/`: migraciones. Recientes importantes: `a2b3c4d5e6f7_add_producto_componentes_venta.py`, `a3b4c5d6e7f8_add_categoria_tipo_uso.py`, `a4b5c6d7e8f9_remove_categoria_padre_id.py`, `e2f3a4b5c6d8_add_delivery_proformas.py`, `f4a5b6c7d8e9_add_delivery_ubicaciones.py`, `f5a6b7c8d9e0_add_politica_precios.py`, `f6a7b8c9d0e1_add_delivery_visit_fields.py`, `f7a8b9c0d1e2_add_delivery_assignment_fields.py`, `f8a9b0c1d2e3_add_delivery_cliente_fields.py`.
- `frontend_pos/src/app/services/`: servicios Angular, cache, y `filter-persistence.service.ts` (persistencia de filtros).
- `frontend_pos/src/app/services/live-refresh.service.ts`: helper central para suscribirse a eventos WebSocket, invalidar cache y refrescar pantallas con debounce.
- `frontend_pos/src/app/services/delivery.service.ts`: API delivery online para proformas, entregas, ubicaciones y visitas. No existe flujo offline vigente para crear proformas.
- `frontend_pos/src/app/pages/`: pantallas principales. Incluye `calculadora/` (control de bases), `delivery-*`, `actualizar-precios/`, POS vendedor/admin y dashboards.
- `frontend_pos/src/app/components/layout/delivery-layout/`: layout del rol delivery con conexión WebSocket.
- `frontend_pos/src/styles.scss`: estilos globales y tipografía.

## Reglas Críticas De Fechas

- La base de datos guarda fechas en UTC naive.
- El negocio opera en Bolivia: `America/La_Paz`, UTC-4.
- No crear helpers de fecha duplicados en routers.
- Usar siempre `backend_pos/app/core/timezone.py`.
- Para convertir un día local a rango UTC usar `local_day_to_utc_range(...)`.
- El rango correcto para filtros de día es `[inicio_utc, siguiente_dia_utc)`.
- No usar `23:59:59` para fin de día en filtros normales porque puede perder registros con microsegundos.
- Para mostrar fechas al frontend usar `utc_to_local_iso(...)`.
- Para agrupar por fecha local desde un datetime UTC usar `utc_to_local_date(...)`.
- Dashboard debe calcular `today/week/month/year` desde fecha local Bolivia, no desde medianoche UTC.

Ejemplo correcto:

```python
start, end = local_day_to_utc_range(fecha)
query = query.filter(Model.creado_en >= start)
query = query.filter(Model.creado_en < end)
```

Ejemplo incorrecto:

```python
end = fecha.replace(hour=23, minute=59, second=59)
query = query.filter(Model.creado_en <= end)
```

## Reglas Críticas De Sucursal Y Seguridad

- Nunca confiar en el frontend para limitar sucursal.
- Todo endpoint sensible debe validar scope en backend.
- Admin debe tener bypass total en frontend y backend.
- En frontend usar `AuthService.canPage(...)`, `canAction(...)` o `canModuleAction(...)`; no usar `hasPermission(...)` directo en componentes.
- Las rutas/layouts frontend no deben depender de nombres fijos de rol como `vendedor`, `cajero` o `almacenista`; deben permitir usuario autenticado y dejar que `permissionGuard`/menús filtren por permisos.
- La ruta inicial después de login debe salir de `AuthService.getDefaultRoute()`, no de una comparación hardcodeada del rol.
- En frontend y backend, admin es exactamente rol `admin`; no usar `includes('admin')` porque roles como `subadmin` no deben heredar bypass accidentalmente.
- Los permisos de página/módulo controlan visibilidad (`inventario`, `ventas`, `caja`, `operaciones`, `reportes`, etc.).
- Los permisos de acción controlan operaciones (`editar`, `eliminar`, `stock_ajustar`, `caja_abrir`, `caja_cerrar`, `ventas_anular`).
- Para acciones críticas usar módulo + acción: por ejemplo `canModuleAction('inventario', 'editar')` y backend `_require_module_action(current_user, ['inventario'], 'editar', ...)`.
- No validar acciones críticas solo con permisos globales como `editar`, `eliminar`, `caja_abrir` o `ventas_anular`; siempre asociarlas al módulo correspondiente.
- El modal de roles debe recibir datos como `{ rol, permisos }`; `RolDialog` también tolera usos legacy, pero nuevas integraciones deben pasar el catálogo completo de permisos para que el checklist muestre todas las opciones.
- El rol `admin` tiene bypass por nombre exacto y no debe permitir modificación de sus permisos desde UI ni backend.
- El frontend debe refrescar permisos del usuario autenticado con `/auth/me/context`; no usar `/auth/usuarios/{id}` para contexto de sesión porque ese endpoint es administrativo y puede no devolver `rol.permisos`, dejando `user_permissions` en `[]`.
- No-admin sin `sucursal_id` debe recibir `403`, no datos globales.
- Admin puede operar globalmente.
- No-admin solo puede operar su sucursal asignada.
- Almacén usado en venta, stock, compra o transferencia debe estar permitido para el usuario.
- Venta, sesión de caja y transferencia deben validarse por helper central antes de operar.

Usar helpers de `app.core.scope`:

- `is_admin(user)`
- `require_user_sucursal(user)`
- `assert_sucursal_access(user, sucursal_id)`
- `get_allowed_almacen_ids(db, user)`
- `assert_almacen_access(db, user, almacen_id)`
- `assert_venta_access(db, user, venta_id)`
- `assert_sesion_caja_access(db, user, sesion_id)`
- `assert_transferencia_origin_access(db, user, transferencia_id)`

## Arquitectura Backend Esperada

- Routers deben validar permisos, scope y transformar respuesta.
- CRUD debe contener lógica de persistencia y reglas de negocio específicas.
- Helpers centrales deben vivir en `app/core`, no duplicarse por módulo.
- Relaciones ORM deben usarse para evitar N+1 con `selectinload` cuando se consultan listas o detalles.
- No agregar compatibilidad hacia atrás si no hay necesidad real.
- Preferir cambios pequeños y claros.

## Ventas Y Caja

- Crear venta debe validar sucursal y almacén.
- Listar ventas debe limitar por sucursal para no-admin.
- Ver detalle de venta debe validar acceso a la venta.
- Anular venta debe validar acceso y revertir stock correctamente.
- Caja activa, cierre, movimientos y reporte Z deben validar sesión de caja por sucursal.
- Reporte Z debe cargar detalles/productos y movimientos/usuario con `selectinload` para evitar N+1.
- Proformas guardadas en POS (`ordenes_en_espera`) son la fuente principal para cargar, enviar o eliminar proformas.
- `Cargar proforma` en POS debe permitir cargar al carrito, enviar a otro usuario o delivery y eliminar.
- Enviar proforma a vendedor debe mover la orden al usuario destino y emitir `orden_espera_enviada`.
- Enviar proforma a delivery debe crear `delivery_proformas`, asignar delivery si corresponde, eliminar la orden original y emitir eventos de orden/delivery.
- En el modal `Enviar proforma`, destino `Vendedor` incluye vendedores, admins o usuarios con permiso `ventas`; destino `Delivery` solo usuarios con rol `delivery` y permisos delivery.
- No agregar integración WhatsApp para este flujo; mantener acción simple de llamada con `tel:` cuando haya teléfono.

## Delivery

- Delivery tiene rutas/páginas propias y no debe depender del permiso `inventario` para operar su flujo diario.
- Módulo backend principal: `backend_pos/app/modules/delivery/`.
- Layout frontend: `frontend_pos/src/app/components/layout/delivery-layout/`.
- Páginas principales:
  - `/delivery/pos`: POS delivery online para crear proformas de entrega (reutiliza `VentaRapida`).
  - `/delivery/mis-entregas`: entregas asignadas al repartidor actual.
  - `/delivery/mapa`: vista mapa/admin de ubicaciones y visitas.
  - `/admin/delivery`: contenedor admin con tabs `Asignar entregas` y `Mapa delivery`.
  - `/admin/delivery-proformas` y `/admin/delivery-mapa`: rutas legacy que cargan el contenedor `/admin/delivery`.
- `DeliveryProforma` contiene datos de asignación, cliente, fecha, prioridad, monto a cobrar/cobrado, resultado, notas y estados delivery.
- Campos importantes agregados por migraciones recientes: `delivery_asignado_id`, `fecha_entrega`, `prioridad`, `direccion_referencia`, `lugar_nombre`, `estado_delivery`, `monto_a_cobrar`, `monto_cobrado`, `resultado_visita`, `nota_delivery`, `entregado_en`, `cobrado_en`, `cliente_id`, `cliente_nombre`, `cliente_telefono`.
- `delivery_ubicaciones` registra visitas manuales y ubicación: `lugar_nombre`, `tipo_visita`, `resultado`, precisión, nota y usuario.
- Endpoints importantes:
  - `POST /delivery/proformas/{proforma_id}/asignar`.
  - `GET /delivery/entregas/mias`.
  - `POST /delivery/proformas/{proforma_id}/estado-delivery`.
  - `GET /delivery/repartidores`.
- El delivery cambia estados por clicks en la UI; backend debe validar que la entrega corresponda al usuario o que sea admin según endpoint.
- Al convertir delivery a venta debe emitirse `delivery_proforma_convertida` y `stock_actualizado`.
- `proxy.conf.json` debe usar proxies específicos para `/delivery/proformas`, `/delivery/repartidores`, `/delivery/entregas` y `/delivery/ubicaciones`; no usar proxy global `/delivery` porque rompe rutas Angular como `/delivery/pos`.

## Inventario Y Transferencias

- **Lotes/trazabilidad FIFO**: las **entradas siempre crean lote** (mismo almacén/operación → UN lote agrupado `LOTE-xxxxx` con un `LoteItem` por producto; `cantidad_original=restante=cantidad`, costo de `item.precio_compra` o `producto.precio_compra`). El backend ignora el flag `crear_lote` del cliente en `POST /inventory/movimientos/entradas-bulk` (ya no es opcional: `router.py`, sin guard `if item.crear_lote`), y en la página Operaciones se quitó el checkbox "Crear lote" (frontend envía `crear_lote: true`; el checkbox del modal Entrada de Inventario queda inerte al usar el mismo endpoint). Vía `POST /inventory/lotes` (manual) y en devoluciones también se crean lotes. **No se crean "lotes fantasma" en ventas**: `_consumir_lotes_fifo` (sales/crud.py) NO fabrica un `Lote` sintético cuando falta cobertura — la venta usa el costo `producto.precio_compra` y no genera `DetalleVentaLote` en ese caso (antes creaba ~1 lote por producto por venta con nota "Ajuste automático…" y `cantidad_restante=0`). Las **devoluciones reabren el LoteItem consumido** (incrementan `cantidad_restante` de los `DetalleVentaLote` de ese detalle) en vez de crear un lote por línea; solo crean lote nuevo si no existe trazabilidad. En la tab Lotes se muestra el **origen** (`numero_lote`, o badge Auto-ajuste/Devolución/Manual) y hay un checkbox **"Ocultar vacíos"** que filtra `GET /inventory/lotes?solo_con_stock=true` (solo lotes con `cantidad_restante>0`).
- **Alertas de stock** (tab `alertas` en inventario): solo cuentan filas de `stock` con `stock_minimo > 0` y `cantidad <= stock_minimo`; productores sin umbral (`stock_minimo=0`, no nunca alertan), productos sin histórico no generan alerta (no existen como fila de stock hasta el primer movimiento; el alta/importación masiva NO crea filas de stock). Cada fila de stock puede **silenciarse**: `POST /inventory/stock/{id}/ignorar-alerta` (set `Stock.alerta_ignorada=true` + `alerta_ignorada_en`) y `POST /inventory/stock/{id}/restaurar-alerta` / `POST /inventory/stock/alertas/restaurar-todas`. Auto-restauración: `GET /inventory/stock/detallado` devuelve `alerta_oculta_efectiva` = `alerta_ignorada AND (alerta_ignorada_en >= último_movimiento_anulado=false)`; cualquier movimiento posterior de ese producto la "desactiva" en la próxima lectura (la alerta reaparece sola). El flag vive en `Stock` (per `producto+almacén`), columnas `alerta_ignorada` + `alerta_ignorada_en` (migración `g2a3b4c5d6e7f`).
- **Reportes/impresión del tab Stock**: la toolbar tiene filtros por almacén (dropdown), por estado (`Todos | Agotados | Bajo mín. | Con stock`, basados en `estadoItem`) y select de categoría (persistido), más el checkbox "Incluir sin stock (0)" que agrega (solo con almacén = Todos) los productos del catálogo sin fila de stock como fila sintética con cantidad `0` y almacén `—`. Los botones Imprimir/PDF/Excel (`imprimirStockPdf`/`exportarStockPdf`/`exportarStockExcel`) operan sobre `stockFiltrado()`. El PDF/impresión de stock es **orientación vertical (portrait)** y se **agrupa por categoría** con banda de sección (el `ReportingService` soporta `DocHeader.sectionKey`: dibuja la banda y repite el encabezado al cambiar de sección y en salto de página; el render de celdas usa `columns.map(c => row[c.header])`, así la clave `sectionKey` queda oculta). Columnas: Producto, Cantidad, Mínimo, P. Venta y **Valor al costo** (`cantidad × precio_compra`, con total en la cabecera). No se imprimen columnas Almacén ni Categoría por redundantes (el encabezado ya muestra "Almacén/Categoría/Estado" en la línea de filtros; la categoría va en la banda de sección); los pocos productos con stock en >1 almacén se desambiguan con el sufijo `(Almacén)` en el nombre. El Excel de stock se genera en cliente vía `generarExcel`. `/stock/detallado` expone `precio_compra` y `categoria_id` para esto.
- Stock debe limitarse a almacenes permitidos para no-admin.
- Productos pueden tener conversión de unidades: `unidad` es la unidad de stock/compra, `unidad_venta` es la unidad del POS, `factor_conversion` es cuántas unidades de venta contiene 1 unidad de stock.
- Para productos como lija comprada por rollo/unidad y vendida por metro: `unidad='unidad'`, `usa_conversion=true`, `unidad_venta='metro'`, `factor_conversion=<metros_por_rollo>`. Backend descuenta stock como `cantidad_vendida / factor_conversion`.
- Para vender por unidad y reportar en litros (ej: botella de 2 L): `unidad='unidad'`, `usa_conversion=false`, `equivalencia_litros=<litros_por_envase>`. El POS vende por unidad a precio completo; los reportes calculan litros como `cantidad × equivalencia_litros`. NO usar `usa_conversion` con `unidad_venta='litro'` para este caso, porque el POS vendería por litro (precio dividido entre el factor). `equivalencia_litros` es **opcional y viene escondido por defecto**: se activa con el checkbox "Se mide/controla en litros" en el form (visible para productos `unidad='unidad'`, no preparados y sin `usa_conversion`). Si no se activa, el campo se guarda `NULL` (`Producto.equivalencia_litros = NULL`) y el producto NO reporta litros en reportes/SQL (los sumatorios usan `coalesce(equivalencia_litros, 0)`). Para `base` es obligatorio (≥0.001) y siempre se muestra; para `preparado` el backend fuerza `1`.
- Unidades funcionales actuales: `unidad`, `metro`, `litro`, `kilogramo`. Mantener compatibilidad de lectura con valores legacy `u`, `L`, `kg`, `m`, pero normalizar al guardar.
- Categorías son planas; no existe jerarquía padre/subcategoría ni `padre_id`.
- Categorías usan `tipo_uso`: `preparado`, `base`, `catalizador` o `null` normal. La lógica funcional debe depender de `tipo_uso`, no del nombre de la categoría.
- Catalizadores se registran como productos independientes, visibles en POS, y pueden emparejarse como componentes automáticos de otro producto.
- **Dedupe de componentes en venta** (`sales/crud.py` `_expandir_componentes_venta`): si el frontend ya envió el componente (aunque venga sin `es_componente_auto`, p.ej. carrito guardado/restaurado desde `localStorage('pos_carrito')`), el backend NO lo regenera → evita que el catalizador aparezca duplicado en la venta/recibo. Además `venta-rapida.ts restaurarEstadoCarrito` marca `esComponenteAuto=true` para todo item con `productoPrincipalId` salvo que el guardado diga explícitamente false.
- Compras, movimientos, operaciones bulk, exportaciones y anulaciones deben validar scope.
- Transferencia:
  - No-admin puede iniciar desde almacén permitido.
  - Destino puede ser otra sucursal si el almacén destino existe y está activo.
  - Confirmar, cancelar y anular deben validar el origen con `assert_transferencia_origin_access`.
- No crear endpoint duplicado para la misma ruta.

## Precios Y Política Comercial

- La política de precios vive en `backend_pos/app/modules/config/router.py` y se consume desde el modal de configuración.
- Respaldos: la descarga manual sigue usando el navegador, pero la ruta configurable del modal corresponde al **backend/servidor** donde corre FastAPI/Docker. Un navegador no puede forzar la carpeta local de descargas del cliente por seguridad. Para respaldos automáticos usar `/app/backups` por defecto, montado con volumen Docker persistente `backups_pos`.
- Eventos emitidos al cambiar configuración/precios: `config_actualizada`, `politica_precios_actualizada`, `precios_actualizados`.
- La actualización masiva de precios vive como tab "Precios" dentro de `inventario` (`frontend_pos/src/app/pages/actualizar-precios/`, componente standalone incrustado con `@Input() embedded`). Se activa por `?tab=precios` (alias de `actualizar-precios`) o por el tab persistido en `filter-persistence`. La ruta `/admin/actualizar-precios` se conserva solo como `redirectTo: 'inventario?tab=precios'`. Debe refrescarse en vivo con cambios de productos/categorías/precios.
- POS y vistas de catálogo deben recargar ante `precios_actualizados`; no esperar a una venta o movimiento de stock.
- Si una edición de producto cambia `precio_compra`, `precio_venta`, `precio_venta_minimo` o `margen_minimo_porcentaje`, backend debe registrar historial de precio cuando aplique y emitir evento de precios.
- El formulario de producto (inventario) expone `precio_venta_minimo` y `margen_minimo_porcentaje` con preview del piso efectivo (`max(precio_compra × (1+margen%/100), precio_venta_minimo)`), la misma lógica de `getPrecioMinimoProducto` del POS. La política global (`margen_minimo_global_porcentaje`, `descuento_maximo_porcentaje`) se configura desde el modal de configuración y actúa como respaldo cuando el producto no define piso propio.
- Importación/exportación Excel de productos incluyen las columnas `precio_venta_minimo` y `margen_minimo_porcentaje` (al final). En importación solo se actualizan si la columna existe en el archivo, para no borrar pisos con plantillas antiguas.

## Reportes Y Dashboard

- Reportes deben aplicar scoping en backend.
- Dashboard para no-admin debe usar su sucursal asignada.
- No-admin sin sucursal no debe ver datos globales.
- Dashboard no debe usar datos aleatorios.
- Dashboard debe mostrar métricas reales y compararlas contra período anterior real.
- Rango personalizado del dashboard debe agrupar por `day`, `week` o `month` según duración.
- Etiquetas esperadas: `dd/mm` para día/semana y `mm/YYYY` para mes.

## Cache Frontend

- Los servicios Angular usan observables fríos por defecto; si se llaman varias veces, disparan varias requests.
- Para datos compartidos usar `shareReplay(1)` con invalidación explícita.
- Invalidar cache al mutar productos, stock, ventas, clientes, categorías, proveedores, almacenes, sucursales, usuarios, roles, configuración, precios, preparados o solicitudes.
- Servicio central: `frontend_pos/src/app/services/cache-invalidation.service.ts`.
- Scopes actuales: `productos`, `categorias`, `proveedores`, `almacenes`, `sucursales`, `stock`, `clientes`, `ventas`, `usuarios`, `roles`, `configuracion`, `precios`, `preparados`, `solicitudes`.
- No cachear datos que deban reflejar cambios inmediatos sin invalidación clara.

## WebSocket Y Sincronización En Vivo

- El objetivo actual es que admin, vendedor y delivery vean cambios relevantes sin recargar manualmente.
- Backend debe emitir eventos después de `commit`, preferentemente con `BackgroundTasks` para no bloquear la respuesta HTTP.
- Usar `manager.broadcast(evento, payload)` para eventos globales y `manager.broadcast_delivery_update(...)` para eventos delivery segmentados.
- El frontend debe suscribirse con `LiveRefreshService` cuando la pantalla solo necesita invalidar cache y recargar datos con debounce.
- Si la pantalla ya tiene manejo manual de `WebSocketService` por lógica especial, mantenerlo simple y agregar listeners al arreglo `wsSubs` existente.
- Toda suscripción WebSocket debe limpiarse en `ngOnDestroy`; si hay timer de debounce, limpiarlo también.
- No hacer polling si ya existe evento WebSocket confiable para esa mutación.
- Eventos globales activos importantes:
  - Ventas/caja: `venta_creada`, `venta_anulada`, `devolucion_creada`, `devolucion_anulada`, `caja_abierta`, `caja_cerrada`, `caja_movimiento_creado`, `stock_actualizado`.
  - Ordenes/proformas POS: `orden_espera_creada`, `orden_espera_enviada`, `orden_espera_eliminada`.
  - Solicitudes: `solicitud_creada`, `solicitud_actualizada`.
  - Preparados: `preparado_creado`, `preparado_actualizado`, `preparado_estado_actualizado`, `preparado_pago_actualizado`, `preparado_anulado`.
  - Clientes/personas: `cliente_creado`, `cliente_actualizado`, `cliente_estado_actualizado`, `cliente_eliminado`.
  - Usuarios/roles: `usuario_creado`, `usuario_actualizado`, `usuario_eliminado`, `rol_creado`, `rol_actualizado`, `rol_eliminado`.
  - Maestros inventario: `sucursal_creada`, `sucursal_actualizada`, `sucursal_eliminada`, `almacen_creado`, `almacen_actualizado`, `almacen_eliminado`, `categoria_creada`, `categoria_actualizada`, `categoria_eliminada`, `proveedor_creado`, `proveedor_actualizado`, `proveedor_eliminado`, `producto_creado`, `producto_actualizado`, `producto_eliminado`, `productos_importados`.
  - Config/precios: `config_actualizada`, `politica_precios_actualizada`, `precios_actualizados`.
  - Delivery: `delivery_proforma_creada`, `delivery_proforma_asignada`, `delivery_estado_actualizado`, `delivery_ubicacion_actualizada`, `delivery_ubicacion_live`, `delivery_proforma_convertida`.
- Pantallas ya conectadas a sincronización en vivo: `venta-rapida`, `historial-ventas`, `caja`, `solicitudes`, `preparados`, `operaciones`, `inventario`, `vendedor-stock`, `dashboard-vendedor`, `dashboard`, layouts admin/vendedor/delivery, `delivery-pos`, `delivery-mis-entregas`, asignación delivery, `delivery-mapa`, `sucursales`, `personas`, `clientes`, `usuarios`, `actualizar-precios` y `configuracion-modal`.
- POS admin/vendedor y POS delivery deben refrescar catálogo ante cambios de productos, categorías, precios y stock. No depender solo de `stock_actualizado`, porque un cambio de precio/nombre/categoría no necesariamente mueve stock.

## UX Frontend

- Respetar patrones existentes de Angular Material.
- Botones táctiles importantes deben tener tamaño cómodo en móvil, idealmente `42x42` o superior.
- Para eventos táctiles preferir `pointerdown` sobre `mousedown` cuando aplique.
- Botones dentro de formularios deben tener `type="button"` si no deben enviar el formulario.
- Navbar no debe incluir buscador si genera ruido visual o funcional.
- Tipografía global se controla desde `frontend_pos/src/styles.scss`.
- En frontend no usar `toISOString().split('T')[0]` para fechas de negocio ni nombres de archivo; puede cambiar el día por UTC. Usar formato local `YYYY-MM-DD` con `getFullYear/getMonth/getDate`.
- **Directiva `AutoSelectDirective`** (`frontend_pos/src/app/directives/auto-select.directive.ts`, selector `input[type="number"]`, standalone): al recibir `focus` selecciona todo el contenido del input (primer clic=focus selecciona, segundo clic=posiciona cursor). Registrada en: `venta-rapida`, `inventario`, `operaciones`, `actualizar-precios`, `preparados`, `caja`, `dashboard`, `calculadora`, `configuracion-modal`, `reportes`, `historial-ventas` y `delivery-proformas`. No interfiere con `openNumericPad` del POS móvil (respeta `readOnly`/`disabled`).

## Docker Y Entorno

- Backend dentro de Docker debe usar host de DB `db:5432`.
- Desde host local, la base expuesta puede estar en `localhost:5433`.
- `backend_pos/.env` real puede contener `DATABASE_URL` para host; no modificarlo sin necesidad.
- `backend_pos/docker-compose.yml` debe construir `DATABASE_URL` para contenedor con `db:5432`.
- El compose activo del proyecto está en `backend_pos/docker-compose.yml`. Para reconstruir backend/frontend usar `docker compose up -d --build backend frontend` desde `backend_pos`.
- `backend_pos/.env.example` debe documentar diferencia host vs Docker.
- Para migraciones usar Docker Compose desde `backend_pos`.
- Las imágenes de productos se guardan en `/app/app/static/productos` dentro del backend; Compose debe montar volumen persistente `product_images_pos` para no perderlas al actualizar contenedores.
- El paquete de cliente vive en `entrega-cliente/`; `build-images.sh` construye imágenes, `export-images.sh` genera `saavedra-pos-images.tar` y `docker-compose.prod.yml` consume esas imágenes importadas.
- Scripts Linux de entrega deben calcular `BASE_DIR` desde su ubicación, no depender de `/opt/saavedra-pos` salvo en los `.bat` de Windows.
- En `.bat` de entrega editar solo variables iniciales `WSL_DISTRO`, `WSL_USER` y `POS_DIR` si el cliente usa valores distintos.
- Producción para pocos usuarios internos debe preferir Tailscale/MagicDNS: `FRONTEND_HTTP_BIND=127.0.0.1:8080`, `ALLOWED_ORIGINS=https://NOMBRE-MAQUINA.TAILNET.ts.net` y `tailscale serve --https=443 http://127.0.0.1:8080`.
- En producción el backend debe quedar interno (`expose: 8000`), no publicado con `ports`.
- Restore de BD debe quedar apagado por defecto con `ENABLE_DB_RESTORE=false`; activarlo solo durante una restauración controlada y volver a apagarlo.
- Backups automáticos/manuales deben permanecer dentro de raíces permitidas por `BACKUP_ALLOWED_ROOTS`. Modo simple USB Windows/WSL: `BACKUP_ALLOWED_ROOTS=/app/backups,/mnt`, `BACKUP_HOST_MOUNT_PATH=/mnt`, y en la app pegar rutas como `/mnt/e/RespaldosPOS`.
- Alternativa USB más cerrada: montar `BACKUP_USB_HOST_PATH=/mnt/e/RespaldosPOS` y usar `/app/backups/usb` en la app.
- La checklist operativa final vive en `DEPLOYMENT_CHECKLIST.md`; usarla antes de entregar una instalación.

## Migraciones E Índices

- Índices útiles ya agregados en migración `d92c1a6b8e4f_add_performance_indexes.py`.
- No agregar índice redundante sobre columnas con `unique=True`.
- No indexar booleanos de baja selectividad como `anulado` sin un caso muy claro.
- Índices existentes relevantes cubren ventas, detalle ventas, stock, compras, transferencias, movimientos y productos.

## Validaciones Mínimas Antes De Entregar Cambios

- Frontend: ejecutar `yarn build` en `frontend_pos`.
- Backend: ejecutar `python3 -m py_compile ...` sobre archivos modificados.
- Frontend local: `ng serve` usa SSL; abrir `https://localhost:4200` (no `http://localhost:4200`). `frontend_pos/angular.json` debe conservar `serve.options.host = "0.0.0.0"` para escuchar fuera de localhost cuando haga falta.
- Tests backend con dependencias reales: usar Docker si el host no tiene paquetes instalados.
- Comando útil: `docker compose run --rm -v "$PWD:/app" backend python -m unittest tests.test_business_rules` desde `backend_pos`.
- Si hay migraciones: probar `docker compose run --rm backend alembic upgrade head` desde `backend_pos`.

## Tests Mínimos Existentes

- `backend_pos/tests/test_business_rules.py`.
- Valida conversión Bolivia/UTC.
- Valida ISO local Bolivia desde UTC.
- Valida que admin bypass scoping.
- Valida que no-admin requiere sucursal.
- Valida que no-admin no accede a otra sucursal.
- Valida que no-admin accede a su propia sucursal.

## Cambios Ya Realizados Importantes

### Infraestructura y seguridad
- Se implementó scoping por sucursal en backend para ventas, caja, inventario, transferencias, reportes y dashboard.
- Se agregó `app/core/scope.py`.
- Se agregó `app/core/timezone.py`.
- Se optimizaron consultas con `selectinload` para evitar N+1.
- Se agregó cache frontend con invalidación centralizada.
- Se corrigió uso móvil de `mousedown` a `pointerdown` en puntos críticos.
- Se ajustó dashboard para datos reales y comparaciones reales.
- Dashboard/reportes deben clasificar productos por `Categoria.tipo_uso` (`preparado`, `base`, `catalizador`), no por texto del nombre ni por `Producto.controlar_stock` como proxy funcional.
- Dashboard usa rangos de fecha Bolivia `[start, end)` y agrupa tendencias/series con `America/La_Paz`; las alertas/listas de stock excluyen preparados y respetan `stock_minimo > 0` y `alerta_ignorada`.
- Se normalizó tipografía global en frontend.
- Se removió el buscador del navbar.
- Se ajustó Docker Compose para que backend use `db:5432` dentro del contenedor.
- Se agregó volumen Docker persistente `product_images_pos` para imágenes de productos en compose base y compose de entrega cliente.
- Se agregó CORS configurable por entorno con `ALLOWED_ORIGINS` y headers de seguridad en `frontend_pos/nginx.conf`.
- Se endureció creación/reset de usuarios para generar contraseñas temporales aleatorias, no basadas en nombre de usuario.
- Se agregó guía Tailscale/MagicDNS (`backend_pos/deploy/TAILSCALE.md`) y checklist de seguridad/despliegue (`SECURITY_DEPLOYMENT.md`, `DEPLOYMENT_CHECKLIST.md`).
- Se protegió restore de base de datos con `ENABLE_DB_RESTORE=false` por defecto.
- Se restringieron rutas de backup con `BACKUP_ALLOWED_ROOTS`; para USB Windows/WSL se permite modo simple pegando rutas `/mnt/...` si `BACKUP_HOST_MOUNT_PATH=/mnt`.
- Se endureció subida de imágenes de productos: solo JPG/PNG/WebP reales por firma de archivo, máximo 5 MB, con limpieza de archivos parciales.
- Se escapó HTML dinámico en tickets, notas, proformas, comprobantes de preparados y etiquetas para evitar inyección al usar `document.write`.

### Entregas y despliegue
- Se actualizó paquete `entrega-cliente` para Windows 10 Pro + WSL2 con scripts portables, variables `.bat` editables y ZIP regenerado con imágenes Docker exportadas.

### Timezone y fechas
- Se corrigió una referencia runtime a `TZ` en `sales/router.py`; no volver a importar/usar zona horaria local fuera de `app.core.timezone`, salvo dashboard usando `TZ` importado explícitamente desde ese módulo.
- `app.config.ts` define `DATE_PIPE_DEFAULT_OPTIONS` con timezone `-0400` para mostrar fechas en hora Bolivia.
- `delivery/router.py` serializa fechas con `utc_to_local_iso()`.
- `venta-rapida.ts` usa `toLocaleString('es-BO', { timeZone: 'America/La_Paz' })` para impresión.
- `calculadora.component.ts` calcula fecha actual Bolivia para Control de Bases.

### Ventas y caja
- Se corrigió anulación de venta para reponer stock solo cuando el producto controla stock.
- Se corrigió anulación de transferencia para persistir `anulado_en`, `anulado_por`, `anulado_motivo` y calcular correctamente `stock_antes/stock_despues` del movimiento reverso.
- Se corrigió bug de `usa_conversion` en ventas (`sales/crud.py` línea 231 y `sales/router.py` línea 356): `MovimientoStock.cantidad` ahora usa `cantidad_stock` convertido (`detalle.cantidad / factor_conversion`) en vez del valor crudo. Esto asegura que los reportes de litros de bases sean correctos.
- Se agregó botón "Corregir" en historial de ventas: anula la venta, guarda los datos en `sessionStorage`, redirige al POS con el carrito precargado. Permite editar y recobrar. No modifica la venta original (auditable).
- Se rediseñó el modal `Cargar proforma` del POS y se corrigió error de totales cuando `total` llega como string (`toFixed is not a function`).
- Se agregaron endpoints de destinatarios y envío de orden en espera: `GET /sales/ordenes-espera/destinatarios` y `POST /sales/ordenes-espera/{orden_id}/enviar`.
- `OrdenEnEsperaDestinatario` incluye `rol_nombre`; el selector muestra nombre, rol y sucursal.
- Se agregó emisión WebSocket para órdenes en espera creadas, enviadas y eliminadas.
- Solicitudes de ventas (corrección/anulación/devolución): al ejecutar la acción autorizada, el backend ahora **marca la solicitud como `ejecutada` incluso si quien ejecuta tiene permiso directo** y recibe `solicitud_id` (antes caía en la rama `pass` y quedaba `aprobada` para siempre) y **emite broadcast `solicitud_actualizada`** tras marcarla (`_mark_request_executed` recibe `background_tasks`). Así el vendedor ve la solicitud como Ejecutada en tiempo real y pierde el botón Ejecutar.
- El panel de solicitudes del historial de ventas ahora es **resiliente en tiempo real**: además de escuchar `solicitud_creada`/`solicitud_actualizada`, refresca al reconectar el WebSocket (`connectionStatus$`) y tiene polling de respaldo cada 20s, para que el vendedor vea el botón Ejecutar tras la aprobación del admin sin recargar la página (importante si el WS estuvo caído, p.ej. por reinicios de `--reload`).
- Botón "Revisar" del historial de ventas ahora reutiliza el **modal de detalle de venta** en modo revisión (muestra el detalle de la venta + la nota de la solicitud y su respuesta), marca la solicitud como "En revisión" y solo muestra los botones Aprobar/Rechazar.
- "Corregir venta" desde el historial (o Ejecutar de una solicitud de corrección) ahora llega al POS **con los productos precargados**: en `venta-rapida.ts` `corregirPrecarga()` corre antes que la restauración de carrito local y antes de la sesión compartida, marca `correccionPrecargada`, y `recargarPosSession()` reemplaza la sesión compartida (aunque esté vacía) con la venta corregida. Antes la sesión compartida vacía sobrescribía el carrito y el POS abría vacío.
- El panel de solicitudes en historial de ventas muestra solo solicitudes abiertas (`pendiente`, `en_revision`, `aprobada`); las ejecutadas/canceladas se ocultan. Se agregó acción `Descartar` que marca la solicitud como `cancelada`.
- En operaciones, las solicitudes cargadas usan acciones UX `Cargar`/`Cargar a tabla` y `Descartar`; al procesar entrada/salida/transferencia se limpia automáticamente la solicitud cargada.

### Delivery y proformas
- Se agregó módulo delivery completo con proformas, entregas asignadas, ubicaciones/visitas y conversión a venta.
- Migraciones aplicadas/importantes:
  - `e2f3a4b5c6d8_add_delivery_proformas.py`.
  - `f2a3b4c5d6e7_delivery_remove_inventario_perm.py`.
  - `f4a5b6c7d8e9_add_delivery_ubicaciones.py`.
  - `f6a7b8c9d0e1_add_delivery_visit_fields.py`.
  - `f7a8b9c0d1e2_add_delivery_assignment_fields.py`.
  - `f8a9b0c1d2e3_add_delivery_cliente_fields.py`.
- Delivery es **online obligatorio**. No restaurar flujos offline para crear proformas: `/delivery/pos` reutiliza `VentaRapida`, guarda con `DeliveryService.syncProformas([proforma])`, usa carrito separado `delivery_pos_carrito` y muestra error claro si no hay conexión.
- Páginas delivery actuales/relevantes: `/delivery/pos`, `/delivery/mis-entregas`, `/delivery/mapa` y contenedor admin `/admin/delivery` con tabs `Asignar entregas` y `Mapa delivery`. Rutas legacy `/admin/delivery-proformas` y `/admin/delivery-mapa` cargan ese contenedor.
- Se eliminaron flujos offline legacy de delivery pendientes/offline; no reintroducir `delivery-offline.service.ts` salvo requerimiento explícito.
- `delivery-layout` conecta WebSocket para que pantallas delivery reciban eventos en vivo.
- Admin puede asignar entregas a repartidores; delivery puede actualizar estados por clicks.
- La conversión de delivery a venta emite eventos delivery y `stock_actualizado`.
- Asignar entregas (`delivery-proformas`) tiene botón `Guardar` con estado `Guardando...`, snackbar `Entrega guardada`, indicador `Guardado`, autocomplete de cliente vía `VentasService.buscarClientes(q)` y campos de cliente/fecha/lugar/monto/prioridad/repartidor estilizados.

### Sincronización en vivo
- Se agregó `broadcast_delivery_update()` al WebSocket manager.
- Se creó `frontend_pos/src/app/services/live-refresh.service.ts` para suscripción a eventos con debounce e invalidación de cache.
- Se extendió `cache-invalidation.service.ts` con scopes de usuarios, roles, configuración, precios, preparados y solicitudes.
- Backend emite eventos para clientes, usuarios, roles, configuración, política de precios, precios, maestros de inventario, productos, stock, ventas, caja, solicitudes, preparados, órdenes en espera y delivery.
- Páginas conectadas a live refresh: POS, historial ventas, caja, solicitudes, preparados, operaciones, inventario, stock vendedor, dashboards, layouts admin/vendedor/delivery, delivery POS/mis entregas/asignación/mapa, sucursales, personas, clientes, usuarios, actualizar precios y configuración modal.
- POS admin/vendedor, POS delivery y stock vendedor refrescan catálogo/precios ante eventos `producto_*`, `productos_importados`, `categoria_*` y `precios_actualizados`.
- Las órdenes/proformas en espera (`ordenes-espera`) se mantienen frescas en tiempo real: `cargarOrdenesEnEspera()` (en `venta-rapida.ts`) invalida la caché `shareReplay` de `ventas.service.ts` antes de cada fetch, de modo que al recibir un evento WS (`orden_espera_*`) de OTRO usuario (vendedor→admin o viceversa) se recarga del servidor y no de la caché local. Antes el destinatario tenía que recargar la página para ver la nota/proforma entrante.
- La tarjeta de producto del POS muestra siempre el stock con un solo badge unificado (`stockParaMostrar`/`stockTexto` en `venta-rapida.ts`): `AGOTADO` (rojo), `X restantes` (ámbar, 1–3) o `Stock: X` (neutro). Para productos con `usa_conversion` el stock se muestra en `unidad_venta` (stock × factor). Antes el badge `AGOTADO` estaba duplicado en el template.

### Configuración y precios
- Se agregó política de precios (`f5a6b7c8d9e0_add_politica_precios.py`) y modal de configuración con carga/guardado de política.
- Se agregó página `actualizar-precios` para actualización masiva, con evento `precios_actualizados`. Ahora incrustada como tab "Precios" dentro de `inventario` (ya no es item del sidebar).
- Cambios de política o precios invalidan cache de configuración/precios y refrescan vistas conectadas.

### Inventario y sucursales
- Se reforzó administración de sucursales/almacenes: sucursales solo admin; almacenes no-admin solo dentro de su sucursal.
- Se corrigieron nombres de archivo frontend para usar fecha local en inventario, caja, operaciones, backup y reporting.
- Se agregó relación `producto` y `almacen` al modelo `Stock` (`inventory/models.py`) para acceso ORM sin N+1.
- Se corrigieron los botones rápidos de `equivalencia_litros` en el modal de productos: `0.225 L` → `0.240 L`. Las medidas físicas reales son: galón (3.6 L), cuarto (0.9 L), botella (0.240 L).
- Se agregó emparejamiento de catalizadores/componentes de venta:
  - Tabla `producto_componentes_venta`.
  - El POS agrega componentes automáticos con precio `0` e indicador `Incluido`.
  - El vendedor puede `Desemparejar catalizador` para quitar el componente automático de esa venta.
  - Backend regenera/valida componentes al crear venta y en checkout POS.
  - Los catalizadores siguen apareciendo en POS para venta suelta.
- Se reemplazó la jerarquía de categorías por `tipo_uso`:
  - `preparado`: productos/preparados libres de stock físico.
  - `base`: bases usadas por calculadora/control de bases.
  - `catalizador`: productos filtrados para emparejamiento.
  - `null`/vacío: categoría normal.
  - La migración `a4b5c6d7e8f9_remove_categoria_padre_id.py` elimina `categorias.padre_id`.
- Se reforzó exportación/listado de productos y stock para uso de roles ventas/delivery donde corresponde.
- Se agregaron eventos WebSocket para sucursales, almacenes, categorías, proveedores, productos, importación y actualización batch de precios.
- Se normalizaron unidades de producto:
  - Opciones UI: `unidad`, `metro`, `litro`, `kilogramo`.
  - El formulario de producto ahora permite configurar venta en unidad distinta al stock con `usa_conversion`, `unidad_venta` y `factor_conversion`.
  - Importación/creación/edición backend normaliza valores legacy (`u`, `L`, `kg`, `m`, plurales) a las unidades funcionales.
  - POS mantiene compatibilidad con líquidos usando `L`, `litro` o `litros`.
  - Caso lija: stock/compra por `unidad`, venta por `metro`, factor igual a metros por rollo.
- Se eliminó `inventario-dialog.ts` (dialog legacy de producto sin referencias; el modal inline del inventario lo reemplazó) y `backend_pos/app/modules/inventory/router.py.bak`.
- El formulario de producto ya no maneja `color` (campo vestigial: no se muestra ni se envía; la UI usa `color_pastel` de la categoría). La columna `productos.color` se mantiene en BD y Excel por compatibilidad.

### Roles, permisos y navegación
- Se cambió navegación frontend para roles personalizados: layouts solo exigen sesión, `dashboard` exige permiso explícito y el destino inicial se calcula por primer permiso disponible.
- `/sales/clientes` acepta permisos `ventas` o `clientes` para alinear el módulo de clientes del frontend con backend.
- Clientes no debe existir como página independiente; se gestiona dentro de la página `Personas`. Un rol con permiso `clientes` puede entrar a `/admin/administracion` y ver la pestaña Clientes dentro de Personas.
- La administración quedó consolidada en `/admin/administracion` con tabs `Personas` y `Sucursales`; las rutas legacy `/admin/personas` y `/admin/sucursales` cargan el contenedor. Defaults de permisos: `personas`/`clientes` -> `/admin/administracion`, `sucursales` -> `/admin/administracion?tab=sucursales`.
- El menú admin muestra un solo item `Administración` para personas/sucursales y un solo item `Delivery` para asignación/mapa.
- `/sales/clientes` tiene endpoints completos de listar, obtener, crear, editar, activar/desactivar y baja lógica. Lectura acepta `ventas`, `clientes` o `personas`; gestión acepta `ventas` para crear desde POS o módulo `clientes/personas` + acción.
- `RolDialog` muestra páginas, acciones y otros permisos no categorizados para evitar ocultar permisos nuevos agregados en backend.
- Se agregó `/auth/me/context` para devolver rol, permisos, sucursal y flags del usuario actual sin requerir permiso `personas`; `AuthService` lo usa para poblar `localStorage` correctamente.
- Se agregó permiso `calculadora` al catálogo de permisos visibles en `RolDialog`.
- **Página "Configuración" eliminada** (`/admin/configuracion`): se quitó el navItem del sidebar admin, la ruta en `app.routes.ts`, el mapping `configuracion` de `auth.service.ts` y la carpeta `pages/configuracion/`. El `ConfiguracionModalComponent` global del menú de usuario **se conserva**. El permiso `configuracion` sigue existiendo en backend (seed/permisos) y se dejó intacto en `canActualizarPrecios()` (`inventario.component.ts`) y en `RolDialog` para no romper roles existentes; solo no apunta a ninguna página.

### Módulo de Control de Bases (calculadora)

**Objetivo:** Permitir al preparador registrar el paso de bases a la máquina tintométrica y reconciliar litros vendidos (preparados) vs litros consumidos (bases).

**Backend:**
- Nuevo modelo `ConsumoBase` en `inventory/models.py` con tabla `consumos_bases`. Columnas: `producto_id`, `almacen_id`, `usuario_id`, `movimiento_id` (FK a movimientos_stock), `cantidad` (unidades de producto), `unidad_ingreso` (galon/0.9l/240ml), `cantidad_ingresada`, `equivalencia_litros` (litros reales consumidos — naming: NO es lo mismo que `Producto.equivalencia_litros`), `nota`, `anulado`.
- Migración: `a8b2c3d4e5f6_add_consumos_bases.py`.
- Nuevo módulo `app/modules/calculator/` con:
  - `schemas.py`: Schemas para consumos y cuadre.
  - `router.py`: Endpoints:
    - `POST /calculator/consumo-maquina` — Registra paso de bases a máquina. Crea `MovimientoStock` salida + `ConsumoBase`. Convierte unidades de entrada (galón/0.9l/240ml) a litros y luego a unidades de producto usando `equivalencia_litros`.
    - `GET /calculator/consumo-maquina` — Lista consumos con filtros por fecha/almacén, incluye soft-delete via `anulado`.
    - `POST /calculator/consumo-maquina/{id}/anular` — Anula consumo, revierte stock, marca `anulado=true`.
    - `GET /calculator/cuadre` — Reconciliación: preparados vendidos (litros desde `DetalleVenta.cantidad` directo, sin multiplicar por `equivalencia_litros` porque el POS ya envía litros), bases a máquina (litros desde `ConsumoBase.equivalencia_litros`), stock bodega actual (unidades × equivalencia_litros), serie diaria, detalle por producto.
- Registrado en `app/main.py` como `calculator_router`.

**Frontend:**
- Nueva página `/admin/calculadora` y `/vendedor/calculadora` (componente standalone `CalculadoraComponent`).
- Servicio `calculadora.service.ts`.
- Dos pestañas rediseñadas con tarjetas grandes:
  - **"Registrar consumo"**: formulario multi-fila con selector de base, cantidad, unidad (galón/0.9l/240ml). Conversión automática a litros. Historial del día con opción de anular.
  - **"Reconciliación"**: KPIs de resumen (preparados, bases a máquina, diferencia, cobertura, stock bodega), gráfico de evolución diaria, tabla de bases con conteo físico editable y exportación Excel.
- Agregado al menú de navegación en admin-layout y vendedor-layout con ícono `science`.
- Proxy `/calculator` agregado en `proxy.conf.json`.
- La fecha actual de la calculadora debe calcularse en zona Bolivia (`America/La_Paz`). No restaurar fechas antiguas en Reconciliación si contradicen el día actual esperado por negocio.
- Si no existen productos de categoría `tipo_uso='base'`, mostrar aviso y deshabilitar `Agregar base` en Registrar consumo.
- La tabla Registrar consumo tiene ajustes responsive en `calculadora.component.scss`; no romper estructura móvil.
- En "Registrar consumo", el selector de base es un buscador/autocomplete por código/nombre, no un dropdown simple. La selección debe poblar producto, equivalencia y stock; mantener las sugerencias responsive.

**Corrección de reportes de preparados y bases:**
- `calculator/router.py`: para reconciliación de Control de Bases, los preparados suman `DetalleVenta.cantidad` directo porque el POS ya envía litros para preparados en ese flujo (ej: 0.9 para 1/4 galón).
- `reports/router.py` endpoint `/reports/comparativo-litros`: el comparativo actual calcula litros de ventas con `DetalleVenta.cantidad * COALESCE(Producto.equivalencia_litros, 1)` y salidas con `MovimientoStock.cantidad * COALESCE(Producto.equivalencia_litros, 1)`.
- Preparados y bases deben filtrarse por `Categoria.tipo_uso` (`preparado`/`base`), no por nombre de categoría ni por heurísticas de stock. Barnices, primers y otras categorías normales no deben entrar al control de bases si no tienen `tipo_uso='base'`.

### Reportes

- `comparativo-litros` usa dropdowns filtrados por `tipo_uso`: `Líneas preparadas` (`preparado`) y `Líneas base` (`base`).
- Endpoints nuevos en `backend_pos/app/modules/reports/router.py`: `/reports/stock-critico`, `/reports/devoluciones`, `/reports/delivery`, `/reports/solicitudes`, `/reports/metodos-pago`.
- `frontend_pos/src/app/pages/reportes/reportes.ts/html` tiene paneles para esos reportes con acciones `Generar`, `Imprimir` y `Excel`.
- Fechas de reportes deben usar helpers Bolivia (`_local_day_to_utc_range`, `utc_to_local_date` u otros de `app.core.timezone`) y rangos `[desde, hasta]` convertidos a UTC como `[start, end)` cuando consulten timestamps.

### Persistencia de estado entre navegaciones

**Objetivo:** Que los filtros, selecciones y el carrito del POS sobrevivan al navegar entre páginas dentro de la misma sesión del navegador.

**Servicio:** `filter-persistence.service.ts` — Servicio genérico que guarda/restaura objetos en `sessionStorage` con prefijo `pos_filtros_`. Soporta serialización JSON de señales, strings, números y fechas.

**Páginas con persistencia de filtros:**

| Página | Clave | Qué persiste | Mecanismo |
|---|---|---|---|
| `venta-rapida` (POS) | `pos_carrito` | Carrito completo, cliente, descuento, método de pago, almacén | `guardarEstadoCarrito()` en cada mutación del carrito. Se limpia al cobrar o "Nueva venta". |
| `venta-rapida` en delivery | `delivery_pos_carrito` | Carrito delivery/proforma separado del POS normal | Mismo componente `VentaRapida`, modo delivery por ruta `/delivery`. |
| `calculadora` | `calculadora` | Tab activo, almacén, fechas cuadre | `effect()` en constructor |
| `historial-ventas` | `historial_ventas` | Sucursal, sort, fechas, búsqueda, paginación | `effect()` en constructor |
| `reportes` | `reportes` | Fechas, sucursal, almacén, categorías, topN | `effect()` en constructor |
| `operaciones` | `operaciones` | Tab activo, almacén, filtros historial | `effect()` en constructor |
| `inventario` | `inventario` | Tab activo, filtros de cada pestaña, orden, lotes | `effect()` en constructor |

**POS — Carrito:**
- **Guardado**: en `agregarAlCarrito()`, `cambiarCantidad()`, `setCantidad()`, `eliminarItem()`, `seleccionarMetodoPago()`, `recuperarOrden()`, `corregirPrecarga()`.
- **Restauración**: en `loadData()` después de cargar productos, con `setTimeout(50ms)` para forzar detección de cambios de Angular.
- **Limpieza**: solo en `nuevaVenta()` (explícito) y al completar venta exitosa.
- **Integración con Corregir**: `corregirPrecarga()` se ejecuta después de `restaurarEstadoCarrito()` para que la corrección tenga prioridad. Al final guarda el estado.

**Importante:** `effect()` debe usarse SOLO en el constructor o en field initializers, NUNCA en `ngOnInit` u otros lifecycle hooks — causa `NG0203`.

## Riesgos A Vigilar

- Endpoints con `limit=100000` o `.all()` grandes pueden seguir siendo costosos.
- Cualquier nueva pantalla que liste datos por sucursal debe tener validación backend, no solo filtro frontend.
- Cualquier nuevo filtro de fecha debe usar `app.core.timezone`.
- Cualquier nueva mutación frontend debe invalidar cache relacionada.
- Cambios de almacenes deben invalidar también stock, porque stock y venta rápida dependen de almacén.
- Anulaciones o reversos deben persistir columnas reales del modelo. En `MovimientoStock` las columnas son `anulado`, `anulado_en`, `anulado_por`, `anulado_motivo`; no usar nombres inventados como `nota_anulacion`.
- No tocar cambios ajenos del worktree sin permiso explícito.
- No borrar `__pycache__`, archivos generados o cambios previos si no fueron parte de la tarea solicitada.
- **`effect()` solo en constructor**: Angular lanza `NG0203` si se usa `effect()` en `ngOnInit` u otros lifecycle hooks. Debe ir en el constructor o en field initializers.
- **Litros de preparados según módulo**: en `calculator/router.py` la reconciliación suma `DetalleVenta.cantidad` directo para preparados; en `/reports/comparativo-litros` el código actual multiplica `DetalleVenta.cantidad * Producto.equivalencia_litros`. Verificar el flujo antes de cambiar fórmulas para no duplicar ni omitir conversión.
- **Medidas físicas reales de latas**: galón (3.6 L), cuarto (0.9 L), botella (0.240 L). No usar 1 L ni 0.225 L para cálculos de consumo de bases.
- **`ConsumoBase.equivalencia_litros` ≠ `Producto.equivalencia_litros`**: mismo nombre de columna, distinto significado. En `ConsumoBase` almacena litros reales consumidos en la operación. En `Producto` almacena el factor de conversión unidades→litros.
- **Unidades normalizadas**: no reintroducir opciones `u`, `L`, `kg`, `ml` en formularios nuevos. Si llegan por datos legacy, normalizar a `unidad`, `litro`, `kilogramo`, `metro`.
- **Conversión de venta**: para productos con `usa_conversion=true`, el POS envía cantidad en `unidad_venta` y backend descuenta stock físico dividiendo por `factor_conversion`. No volver a descontar la cantidad cruda.
- **Categorías funcionales**: no filtrar preparados, bases o catalizadores por texto del nombre de categoría. Usar siempre `Categoria.tipo_uso`.
- **Catalizadores emparejados**: un componente automático debe descontar stock, pero no debe sumar precio. Si se desempareja, se elimina de esa venta y queda auditable en la nota/flag.

## Principio De Trabajo Para La IA

- Leer este archivo antes de modificar código.
- Buscar helpers existentes antes de crear nuevos.
- No duplicar lógica de fechas, scoping, permisos o cache.
- Backend manda en seguridad y reglas de negocio.
- Frontend solo acompaña UX.
- Preferir cambios pequeños, verificables y coherentes con la arquitectura actual.
- Al terminar, reportar qué se cambió y qué comandos pasaron.
