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
- La whitelist global se administra en Superadmin, acepta IP/CIDR y se aplica a login, refresh, requests autenticados y WebSocket.
- `superadmin` queda exento de la whitelist como acceso de emergencia, pero siempre requiere contraseña válida y su 2FA si lo activó.
- La IP de seguridad debe salir de `request.client` después del proxy confiable; Nginx sobrescribe `X-Forwarded-For` y el backend Docker sólo publica su puerto en loopback.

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
- `stock.ubicacion` (`varchar(50)`, nullable) es la ubicacion fisica del producto por `producto_id + almacen_id` (estante/pasillo, texto libre). No es un evento: se fija con `PUT /inventory/productos/{id}/ubicacion` (upsert de la fila `stock`, permiso `inventario/editar`). Se expone en `/stock/detallado`, `/stock/exportar`, `/pos/catalogo` (usa el almacen principal de la sucursal) y en la hoja de conteo (`_conteo_to_response` la trae y ordena las lineas por ubicacion para armar ruta de picking).
- El tab Ajustes usa el permiso compuesto `inventario|operaciones + stock_ajustar` tanto en frontend como backend; no debe limitarse por nombre de rol si un rol personalizado tiene el permiso.
- Un ajuste manual puede incluir productos físicos sin fila previa de stock (existencia cero) y productos inactivos para regularizacion. Positivos exigen costo explicito; negativos validan disponibilidad efectiva y consumen FIFO.
- El historial liviano de ajustes devuelve `total_items` sin incrustar el detalle. `GET /inventory/ajustes/{id}` siempre vuelve a validar acceso al almacen antes de exponer productos, costos o lotes.
- Los ajustes son atomicos: se rechazan productos duplicados, valores no finitos, mas de 500 lineas o cantidades/costos fuera del rango de las columnas numericas.
- Conteo y selector de ajustes permiten filtrar por categoria, proveedor y marca; conteo tambien por ubicacion. En conteo estos filtros solo cambian las lineas visibles y nunca reducen el snapshot ni permiten completar parcialmente el alcance original.
- `ConteoFisicoDetalleItem` expone metadatos de categoria/proveedor/marca y `ubicacion_ids` activas con stock positivo para filtrar sin depender solo de `stock.ubicacion` legacy.
- La sugerencia de pedido expone categoria y marca por item. Sus filtros frontend recalculan totales y tambien limitan las filas exportadas o enviadas a Operaciones.

## Importacion Masiva De Productos

- La plantilla oficial se descarga en `GET /inventory/productos/plantilla`; solo la hoja `Productos` se importa.
- `codigo` y `nombre` son obligatorios por fila. El codigo es unico dentro de la cuenta: existente actualiza, nuevo crea.
- En productos existentes, una celda opcional vacia conserva el valor actual. Para limpiar `categoria`, `proveedor`, `equivalencia_litros` o `precio_venta_minimo` se escribe `BORRAR`.
- Categoria y proveedor deben existir en la misma cuenta; el proveedor debe estar activo. Datos desconocidos o invalidos rechazan esa fila sin convertir valores silenciosamente a cero.
- La plantilla no carga stock fisico. Stock inicial o correcciones entran por compras, entradas, ajustes o conteos para preservar FIFO y trazabilidad.
- `esta_activo=false` usa la politica central de estado: no elimina stock ni historial y se sincroniza por WebSocket dentro de la cuenta.
- Limites: archivo `.xlsx`, 10 MB y 10.000 filas. Las filas validas se guardan aunque otras filas tengan errores, y el resultado informa ambos grupos.

## Catálogo Común Y Proveedores De Producto

- `catalogo_productos.proveedor_referencial` es un texto global informativo. Sirve para búsqueda, revisión e importación del catálogo común, pero nunca enlaza ni expone proveedores privados de una cuenta.
- Los proveedores reales siguen perteneciendo a `cuenta_admin_id`. Un producto local puede tener varios mediante `producto_proveedores`.
- `productos.proveedor_id` se conserva como proveedor principal por compatibilidad con compras, sugerencias, reportes y clientes anteriores. Debe coincidir con la única relación activa marcada `es_principal=true`.
- Las claves foráneas compuestas de `producto_proveedores` impiden relacionar un producto con un proveedor de otra cuenta. Validar el tenant también en aplicación antes de escribir.
- Registrar una compra con un proveedor alternativo agrega o reactiva la relación y actualiza su costo referencial; no reemplaza silenciosamente al proveedor principal existente.
- La migración `g7a8b9c0d1e2` convierte cada `productos.proveedor_id` histórico válido en relación principal y limpia referencias legacy que crucen tenants.
- En las plantillas orientadas al usuario, las categorías se identifican por `nombre` y `categoria_padre`; el código global es interno, opcional, autogenerado y se conserva oculto para actualizaciones idempotentes.
- La plantilla del catálogo común usa `categoria` y `subcategoria` por nombre. La resolución normaliza mayúsculas, espacios y acentos; vacío conserva la clasificación al actualizar y `BORRAR` la elimina.
- Mantener compatibilidad de importación con `padre_codigo`, `categoria_global_codigo` y `subcategoria_global_codigo` para archivos anteriores.

## Backups

- El backup es general para todo el sistema y solo lo administra `superadmin`; no se genera uno por cuenta admin.
- Programacion acordada: una ejecucion diaria a las 22:00 de Bolivia, con las 3 copias `.dump` y las 3 `.fubackup` locales mas recientes.
- En Docker Compose la programacion corre en el servicio dedicado `backup-worker`; el proceso web no ejecuta un scheduler duplicado.
- Google Drive usa OAuth de una cuenta Gmail dedicada y el scope limitado `drive.file`.
- La copia externa `.fubackup` esta cifrada con AES-256-GCM e incluye PostgreSQL, imagenes de productos y manifiesto SHA-256.
- Cada `.fubackup` se construye desde un snapshot estable de imagenes, se valida antes de publicarse y se copia de forma atomica.
- La entrega VPS incluye `actualizar-y-reiniciar-base.sh` para reinicios totales excepcionales. Exige la frase `REINICIAR-FERRETERIA-UNION`, crea primero un backup manual y nunca debe ejecutarse como parte de una actualización ordinaria.
- El reinicio total conserva `.env` y backups, pero recrea el esquema PostgreSQL, limpia las imágenes operativas, vuelve a ejecutar migraciones/seed y requiere reconectar Google Drive.
- Retencion Drive: union de 7 diarias, 4 semanales y 3 mensuales, sin subir duplicados por periodo (maximo teorico 14 archivos).
- El refresh token se guarda cifrado con `SECRET_KEY`; `BACKUP_ENCRYPTION_KEY` debe conservarse fuera del servidor o las copias no podran recuperarse.
- Configuracion y recuperacion: `backend_pos/docs/backup_google_drive.md`.
- La restauracion permanece deshabilitada por defecto; al habilitarla crea backup preventivo, activa mantenimiento, valida el archivo, usa bloqueo exclusivo y ejecuta `pg_restore` en una sola transaccion.
- En desarrollo local la clave de `.fubackup` puede montarse desde `BACKUP_ENCRYPTION_KEY_FILE_HOST` a `/run/secrets/ferreteria-backup-key`; el host path debe quedar fuera de Git y `ENABLE_DB_RESTORE=true` solo en el `.env` local.

## Imágenes De Productos

- Las cargas de Inventario y Catálogo Maestro se normalizan a WebP sin metadatos, con máximo 1600 px por lado y 5 MB.
- El archivo se identifica por el SHA-256 del WebP normalizado (`/static/productos/img-{hash}.webp`): cargar otra vez la misma imagen reutiliza la URL y no duplica almacenamiento.
- Productos y catálogos pueden compartir esa URL. Al reemplazarla, el archivo anterior sólo se elimina cuando no queda ninguna referencia en `productos` ni `catalogo_productos`.
- Los cambios de referencia y la limpieza se serializan con bloqueos transaccionales de PostgreSQL para evitar borrar una imagen mientras otra carga concurrente la reutiliza.
- La biblioteca visual se consulta con `GET /catalog/imagenes` y permite buscar, previsualizar y reutilizar referencias desde Inventario y Catálogo Maestro. No expone imágenes privadas de productos legacy pertenecientes a otras cuentas.
- `PUT /inventory/productos/{id}/imagen-existente` reutiliza una referencia sin copiar el archivo y conserva las mismas reglas de edición/propagación del catálogo común que una carga nueva.

## Presentaciones Y Precios

- `ProductoPresentacion.factor_unidad_base` define conversion a unidad base.
- Una presentacion `es_base=true` debe tener factor `1`.
- Ventas deben persistir snapshots: producto, presentacion, factor, cantidad presentacion y `cantidad_base`.
- Reportes de unidades/costos deben usar `COALESCE(cantidad_base, cantidad)`.
- Precios vigentes por sucursal viven en `sucursal_presentacion_precios`.
- El precio negociado por línea en el POS se conserva si es igual o mayor a `precio_minimo` de la sucursal/presentación; `precio_venta` es una referencia, no un techo. El backend recalcula el subtotal y valida el mínimo al sincronizar y cobrar. El rol exacto `admin` conserva su excepción al mínimo.
- El centro de precios filtra en backend por categoria, proveedor y marca porque pagina los resultados. La busqueda libre incluye nombre canonico, codigo, marca, presentacion y barras; la marca canonica del catalogo prevalece sobre la legacy del producto.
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
- Los lectores por cámara comparten `frontend_pos/src/app/utils/barcode-camera.ts`: solicitan cámara trasera 1080p, activan enfoque/exposición/balance continuos cuando el hardware los soporta y permiten tocar la vista para reenfocar. El motor elige un solo decodificador: `BarcodeDetector` únicamente si cubre todo el perfil rápido o ZXing como respaldo; nunca ejecutar ambos sobre el mismo video. El perfil rápido cubre QR, EAN-13/8, UPC-A/E, Code 128 y Code 39. Mantener alineados el diálogo compartido, el POS embebido y `/escanner`, incluyendo linterna, zoom, cambio de lente y pausa cuando la pestaña queda oculta.
- La resolución POS de un código es autoritativa en backend y contempla presentación, código principal y SKU; una colisión responde `409` y nunca debe caer en una selección local silenciosa. Los códigos conservan mayúsculas y ceros iniciales, se recortan y admiten máximo 50 caracteres.
- El escáner remoto usa `scanner_sessions` + `scanner_events` en PostgreSQL (migración `e4f5a6b7c8d9`), código de vinculación por POS, evento WebSocket dirigido y consulta de respaldo. No volver a una cola en memoria ni a un broadcast por sucursal: con varios workers del VPS se perderían o duplicarían lecturas.

## WebSocket Y Sincronizacion

- Backend emite eventos despues de `commit` cuando sea posible.
- Usar `manager.broadcast(evento, payload)` para eventos globales.
- Frontend debe limpiar suscripciones en `ngOnDestroy`.
- No hacer polling si ya existe evento WebSocket confiable.
- Eventos activos principales: ventas/caja, stock, solicitudes, clientes, usuarios/roles, maestros inventario, configuracion/precios e interadmin.

## Cierre Operativo Para Vendedores

- El cierre es por `cuenta_admin_id`; un admin no puede cerrar otros tenants.
- Solo el rol exacto `admin` configura apagar ahora, horario semanal o reabrir. `admin` y `superadmin` nunca quedan bloqueados.
- El estado se guarda en `configuracion_sistema` con clave `SYSTEM_SHUTDOWN:{cuenta_admin_id}`; no requiere una tabla paralela.
- `app.modules.config.system_shutdown.assert_system_available` se ejecuta en autenticacion, refresh, requests autenticados y handshake WebSocket.
- Un vendedor bloqueado recibe HTTP `423` con codigo `SYSTEM_SHUTDOWN`; el frontend limpia su sesion y muestra `/sistema-cerrado`.
- El horario recurrente selecciona dias de operacion, hora de encendido y hora de apagado en `America/La_Paz`; fuera de esas ventanas el backend bloquea a vendedores. Soporta horarios que cruzan medianoche.
- El evento tenant-safe `system_shutdown_updated` sincroniza navbar, configuracion y sesiones de vendedores.

## Notas Y Tareas Operativas

- El modulo vive en `backend_pos/app/modules/notes` y usa las tablas `notas` y `notas_historial`.
- Cada nota pertenece a `cuenta_admin_id`; las personales solo son visibles para su autor y las compartidas para usuarios de la misma cuenta.
- Tipos soportados: `informativa`, `tarea`, `entrega` y `seguimiento`. Estados: `pendiente`, `en_progreso`, `completada` y `cancelada`; el archivado es independiente.
- El tipo técnico se conserva por compatibilidad, pero ya no se muestra en el formulario. Las notas pueden relacionarse con clientes, proveedores, productos o una referencia libre, y registrar condición de pago, monto, pago realizado y saldo calculado.
- El permiso de pagina es `notas`. Administradores pueden compartir y asignar responsables; vendedores trabajan con notas propias y notas compartidas visibles.
- Las fechas de limite/completado se persisten en UTC y se convierten a `America/La_Paz` en las respuestas.
- Rutas frontend: `/admin/notas` y `/vendedor/notas`; API: `/notes`, `/notes/{id}`, `/notes/{id}/estado` y `/notes/{id}/history`.

## Produccion Y Docker

- Compose activo: `backend_pos/docker-compose.yml`.
- Backend en host: `http://127.0.0.1:9010` (el puerto `9000` está reservado para Saavedra Colors).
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

## Licencia: Tope De Cuentas Admin (2026-09-20)

- El sistema está licenciado para **2 cuentas administradoras** (`MAX_CUENTAS_ADMIN`, default 2; Ferretería Unión 1 y 2). Crear una cuenta por encima del tope exige la **clave del propietario**.
- Lógica central en `app/core/licencia.py`; se aplica en `POST /superadmin/cuentas-admin` y `POST /superadmin/cuentas-admin/con-dueno` (únicos puntos que crean `CuentaAdmin`, aparte del seed). `GET /superadmin/licencia` informa `max_cuentas`, `cuentas_registradas`, `requiere_clave`, `clave_configurada`. La UI (`administradores-superadmin.ts`) muestra el campo de clave solo cuando `requiere_clave`.
- **El hash de la clave vive solo en el `.env` del servidor** (`CLAVE_PROPIETARIO_HASH`), nunca en la BD: ni un superadmin ni nadie con acceso al panel puede cambiarlo. Formato `pbkdf2:sha256:iter:salt:hash` **sin `$`** a propósito (Docker Compose interpreta `$` como variable en `.env`; un hash bcrypt se corrompería). Generar con `docker compose exec backend python -m app.core.licencia`.
- Sin hash configurado, el tope es infranqueable (nadie puede crear la tercera cuenta). Suspender una cuenta **no libera cupo** (se cuentan todas). Cuentas ya existentes por encima del tope quedan tal cual; solo se bloquean las nuevas.
- Intentos fallidos: se registran en `log_auditoria` (`accion=DENEGADO`, `evento=clave_propietario_rechazada`) y tras 5 fallos se bloquea 15 min (contador en memoria del proceso).
- Alcance real: frena a quien opera dentro del sistema, no a quien tenga acceso al servidor/`.env` ni a quien copie el código. Contra eso solo sirven lo contractual y no entregar el paquete completo.
- Tests: `tests/test_licencia_cuentas.py` (unitarios) y `test_j2_*` en `test_hardening_superadmin_admin_docker.py` (integración; necesita `TEST_CLAVE_PROPIETARIO` o `MAX_CUENTAS_ADMIN` alto en el servidor QA para que `test_j_*` pueda crear cuentas).
