# Memoria Tecnica Para IA

Este archivo es la memoria de trabajo del proyecto. Leelo antes de cambiar codigo para evitar duplicaciones, helpers paralelos, fugas tenant, fechas mal filtradas o reintroduccion de modulos legacy.

## Objetivo Del Sistema

Sistema POS fullstack para ferreteria/pintureria con ventas, caja, inventario FIFO, compras, transferencias internas, transferencias interadmin, reportes y dashboard BI.

El backend es la fuente de verdad para permisos, scope tenant/sucursal/almacen, stock, reservas y costos. El frontend solo mejora experiencia de usuario.

## Stack Principal

- Backend: FastAPI, SQLAlchemy, PostgreSQL, Alembic.
- Frontend: Angular, Angular Material, SCSS.
- Base de datos: PostgreSQL en UTC.
- Contenedores: Docker Compose en `backend_pos/docker-compose.yml`.
- Zona horaria negocio: `America/La_Paz`.
- Python local del host: usar `python3`, no `python`.

## Estructura Vigente

- `backend_pos/app/core/`: configuracion, seguridad, scope, timezone, seed y helpers centrales.
- `backend_pos/app/core/scope.py`: reglas centrales de cuenta admin, sucursal, almacen, venta, caja y transferencias.
- `backend_pos/app/core/timezone.py`: conversion Bolivia/UTC y rangos `[inicio, fin)`.
- `backend_pos/app/modules/auth/`: usuarios, roles, permisos y cuentas admin.
- `backend_pos/app/modules/inventory/`: productos, presentaciones, precios por sucursal, stock, lotes FIFO, compras, operaciones, transferencias internas, conteos y ajustes.
- `backend_pos/app/modules/sales/`: ventas, caja, sesiones, anulaciones, devoluciones y correcciones.
- `backend_pos/app/modules/interadmin/`: transferencias de inventario entre cuentas admin con reservas FIFO.
- `backend_pos/app/modules/reports/`: reportes y dashboard.
- `backend_pos/app/modules/config/`: configuracion, politica de precios y backups.
- `frontend_pos/src/app/pages/`: pantallas Angular actuales.
- `frontend_pos/src/app/services/`: servicios Angular, cache, filtros y sincronizacion.

## Modulos Legacy Eliminados

No reintroducir sin requerimiento explicito:

- Backend: `calculator`, `prepared_orders`, `delivery`, `whatsapp` como funcionalidad/rutas activas.
- Frontend: calculadora, preparados, delivery admin/pos/mapa/proformas/layout.
- Integracion WhatsApp y variables `WHATSAPP_*`.
- Reportes legacy `/reports/ventas`, `/reports/stock/bajo`, `/reports/caja/{sesion_id}`.

Pueden quedar migraciones historicas o carpetas con `__pycache__`; no significan funcionalidad activa.

## Reglas Criticas De Fechas

- La DB guarda timestamps en UTC.
- El negocio opera en Bolivia: `America/La_Paz`, UTC-4.
- Usar siempre `backend_pos/app/core/timezone.py`.
- Para filtros de dia usar `local_day_to_utc_range(fecha)` y rango `[start, end)`.
- No usar `23:59:59` como fin de dia.
- Para mostrar fechas al frontend usar helpers centrales (`utc_to_local_iso`, `utc_to_local_date`).

Ejemplo correcto:

```python
start, end = local_day_to_utc_range(fecha)
query = query.filter(Model.creado_en >= start, Model.creado_en < end)
```

## Seguridad, Tenant Y Scope

- Nunca confiar en frontend para limitar datos.
- Todo endpoint sensible debe validar scope en backend.
- `superadmin` puede cruzar cuentas.
- `admin` opera solo su `cuenta_admin_id`, con alcance amplio dentro de su cuenta.
- No-admin requiere `sucursal_id` y solo opera su sucursal/almacenes permitidos.
- Admin es rol exacto `admin`; no usar `includes('admin')` ni equivalentes.
- No-admin sin `sucursal_id` debe recibir `403`, no datos globales.
- Almacen usado en venta, stock, compra o transferencia debe validarse con helpers centrales.
- Acciones criticas deben validar modulo + accion; no solo permisos globales.

Helpers clave en `app.core.scope`:

- `is_superadmin(user)`
- `is_admin(user)`
- `require_user_cuenta_admin(user)`
- `require_user_sucursal(user)`
- `assert_cuenta_admin_access(user, cuenta_admin_id)`
- `assert_sucursal_access(user, sucursal_id)`
- `get_allowed_almacen_ids(db, user)`
- `assert_almacen_access(db, user, almacen_id)`
- `assert_venta_access(db, user, venta_id)`
- `assert_sesion_caja_access(db, user, sesion_id)`

## Inventario, FIFO Y Reservas

- El stock fisico vive en `stock.cantidad` por `producto_id + almacen_id`.
- La valorizacion y trazabilidad usan `lotes` + `lote_items`.
- Entradas reales deben crear lote/lote_items; no crear lotes sinteticos para tapar inconsistencias.
- Salidas, ventas, traslados, ajustes negativos y conteos deben consumir FIFO desde lotes disponibles.
- Las reservas interadmin reducen disponibilidad, no stock fisico.
- Disponibilidad efectiva = `stock.cantidad - stock_reservado(producto, almacen)`.
- Operaciones que consumen stock deben respetar reservas activas.
- Reportes/stock detallado deben exponer fisico, reservado y disponible cuando aplique.

## Presentaciones Y Precios

- `ProductoPresentacion.factor_unidad_base` define conversion a unidad base.
- Una presentacion `es_base=true` debe tener factor `1`.
- Ventas deben persistir snapshots: producto, presentacion, factor, cantidad presentacion y `cantidad_base`.
- Reportes de unidades/costos deben usar `COALESCE(cantidad_base, cantidad)`.
- Precios vigentes por sucursal viven en `sucursal_presentacion_precios`.
- No basar nuevas ventas en campos legacy si existen presentaciones/precios por sucursal.

## Ventas, Caja Y Postventa

- Crear venta valida sucursal, almacen, permisos y disponibilidad.
- Venta consume FIFO y registra trazabilidad en `detalle_venta_lotes` cuando hay cobertura.
- Anulacion/reversion debe restaurar lotes originales cuando hay trazabilidad.
- Devoluciones reabren lote consumido; solo usan flujo alterno si no hay trazabilidad.
- Correcciones deben preservar relacion con venta original.
- Caja activa, cierre, movimientos y reportes deben validar sesion por scope.

## Transferencias Interadmin

- Modulo: `backend_pos/app/modules/interadmin/`.
- Tablas principales: `transferencias_interadmin`, `transferencia_interadmin_items`, `transferencia_interadmin_lotes_origen`, `producto_equivalencias`.
- Al enviar, reserva FIFO en origen por lote.
- Venta/traslado/ajuste negativo debe fallar si intenta consumir cantidad reservada.
- Rechazo/cancelacion libera reservas.
- Aceptacion crea stock/lote destino con costo acordado de transferencia, no con costo FIFO privado de origen.
- Receptor puede ver costo acordado; no debe ver costos FIFO internos de origen.
- Transferencias aceptadas son inmutables.

## Reportes Y Dashboard

- Todos los reportes deben aplicar scope backend por cuenta/sucursal/almacen.
- Para reportes que dependen de almacen, usar lista de almacenes permitidos, no filtros parciales.
- Cantidades/costos/margenes de venta usan `COALESCE(detalle_ventas.cantidad_base, detalle_ventas.cantidad)`.
- Margen por producto usa snapshots de venta con fallback al producto actual.
- Productos sin rotacion valoriza con FIFO: `lote_items.cantidad_restante * lote_items.costo_unitario`.
- Stock critico considera fisico, reservado, disponible y calcula faltante con disponible.
- Dashboard debe usar fechas Bolivia, periodo anterior real y scope tenant-safe.
- No agregar metricas legacy de preparados/delivery/calculadora.

## Frontend

- Preservar patrones Angular Material existentes.
- Usar `AuthService.canPage(...)`, `canAction(...)` o `canModuleAction(...)`; no usar permisos crudos en componentes nuevos.
- Ruta inicial post-login sale de `AuthService.getDefaultRoute()`.
- Cache central: `frontend_pos/src/app/services/cache-invalidation.service.ts`.
- No incluir scopes legacy `preparados`, `delivery`, `whatsapp` o `calculator`.
- Para fechas negocio en frontend, no usar `toISOString().split('T')[0]`; formatear local con `getFullYear/getMonth/getDate`.

## WebSocket Y Sincronizacion

- Backend emite eventos despues de `commit` cuando sea posible.
- Usar `manager.broadcast(evento, payload)` para eventos globales.
- Frontend debe limpiar suscripciones en `ngOnDestroy`.
- No hacer polling si ya existe evento WebSocket confiable.
- Eventos activos principales: ventas/caja, stock, solicitudes, clientes, usuarios/roles, maestros inventario, configuracion/precios e interadmin.

## Produccion Y Docker

- Compose activo: `backend_pos/docker-compose.yml`.
- Backend en host: `http://127.0.0.1:9000`.
- Frontend en host: `https://127.0.0.1:4300`.
- DB y pgAdmin no exponen puertos host por defecto.
- Backend dentro de Docker usa `db:5432`.
- `ENVIRONMENT=production` debe deshabilitar docs/openapi/redoc.
- `/health` debe responder para healthcheck.
- No modificar `.env` real salvo requerimiento explicito.
- `.env.example` debe documentar variables no secretas y placeholders.

## Validacion Recomendada

- Backend syntax: `python3 -m compileall app tests alembic` desde `backend_pos`.
- Alembic head/current: `docker compose exec -T backend alembic heads` y `docker compose exec -T backend alembic current`.
- Tests backend Docker: `docker compose exec -T backend python -m unittest discover -s tests -v`.
- Tests especificos reportes: `docker compose exec -T backend python -m unittest tests.test_phase10_reports_docker -v`.
- Frontend build: `yarn build` desde `frontend_pos`.
- Diff whitespace: `git diff --check`.

## Estado Fase 10

- Reportes tenant-safe/FIFO/reservas corregidos.
- Dashboard limpio de legacy y tenant-safe.
- Stock detallado y stock critico muestran `reservado` y `disponible`.
- Proxies/CSP/frontend limpios de calculator/prepared/delivery/whatsapp.
- Tests backend completos incluyen Fase 10 reportes.
- Migracion a head y seed idempotente validados en DB temporal limpia.
