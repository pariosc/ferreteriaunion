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
- `backend_pos/app/modules/inventory/`: productos, stock, compras, operaciones, transferencias.
- `backend_pos/app/modules/reports/`: reportes y dashboard.
- `backend_pos/alembic/versions/`: migraciones.
- `frontend_pos/src/app/services/`: servicios Angular y cache.
- `frontend_pos/src/app/pages/`: pantallas principales.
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

## Inventario Y Transferencias

- Stock debe limitarse a almacenes permitidos para no-admin.
- Compras, movimientos, operaciones bulk, exportaciones y anulaciones deben validar scope.
- Transferencia:
  - No-admin puede iniciar desde almacén permitido.
  - Destino puede ser otra sucursal si el almacén destino existe y está activo.
  - Confirmar, cancelar y anular deben validar el origen con `assert_transferencia_origin_access`.
- No crear endpoint duplicado para la misma ruta.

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
- Invalidar cache al mutar productos, stock, ventas, clientes, categorías, proveedores, almacenes o sucursales.
- Servicio central: `frontend_pos/src/app/services/cache-invalidation.service.ts`.
- No cachear datos que deban reflejar cambios inmediatos sin invalidación clara.

## UX Frontend

- Respetar patrones existentes de Angular Material.
- Botones táctiles importantes deben tener tamaño cómodo en móvil, idealmente `42x42` o superior.
- Para eventos táctiles preferir `pointerdown` sobre `mousedown` cuando aplique.
- Botones dentro de formularios deben tener `type="button"` si no deben enviar el formulario.
- Navbar no debe incluir buscador si genera ruido visual o funcional.
- Tipografía global se controla desde `frontend_pos/src/styles.scss`.
- En frontend no usar `toISOString().split('T')[0]` para fechas de negocio ni nombres de archivo; puede cambiar el día por UTC. Usar formato local `YYYY-MM-DD` con `getFullYear/getMonth/getDate`.

## Docker Y Entorno

- Backend dentro de Docker debe usar host de DB `db:5432`.
- Desde host local, la base expuesta puede estar en `localhost:5433`.
- `backend_pos/.env` real puede contener `DATABASE_URL` para host; no modificarlo sin necesidad.
- `backend_pos/docker-compose.yml` debe construir `DATABASE_URL` para contenedor con `db:5432`.
- `backend_pos/.env.example` debe documentar diferencia host vs Docker.
- Para migraciones usar Docker Compose desde `backend_pos`.
- Las imágenes de productos se guardan en `/app/app/static/productos` dentro del backend; Compose debe montar volumen persistente `product_images_pos` para no perderlas al actualizar contenedores.
- El paquete de cliente vive en `entrega-cliente/`; `build-images.sh` construye imágenes, `export-images.sh` genera `saavedra-pos-images.tar` y `docker-compose.prod.yml` consume esas imágenes importadas.
- Scripts Linux de entrega deben calcular `BASE_DIR` desde su ubicación, no depender de `/opt/saavedra-pos` salvo en los `.bat` de Windows.
- En `.bat` de entrega editar solo variables iniciales `WSL_DISTRO`, `WSL_USER` y `POS_DIR` si el cliente usa valores distintos.

## Migraciones E Índices

- Índices útiles ya agregados en migración `d92c1a6b8e4f_add_performance_indexes.py`.
- No agregar índice redundante sobre columnas con `unique=True`.
- No indexar booleanos de baja selectividad como `anulado` sin un caso muy claro.
- Índices existentes relevantes cubren ventas, detalle ventas, stock, compras, transferencias, movimientos y productos.

## Validaciones Mínimas Antes De Entregar Cambios

- Frontend: ejecutar `npm run build` en `frontend_pos`.
- Backend: ejecutar `python3 -m py_compile ...` sobre archivos modificados.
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

- Se implementó scoping por sucursal en backend para ventas, caja, inventario, transferencias, reportes y dashboard.
- Se agregó `app/core/scope.py`.
- Se agregó `app/core/timezone.py`.
- Se optimizaron consultas con `selectinload` para evitar N+1.
- Se agregó cache frontend con invalidación centralizada.
- Se corrigió uso móvil de `mousedown` a `pointerdown` en puntos críticos.
- Se ajustó dashboard para datos reales y comparaciones reales.
- Se normalizó tipografía global en frontend.
- Se removió el buscador del navbar.
- Se ajustó Docker Compose para que backend use `db:5432` dentro del contenedor.
- Se agregó volumen Docker persistente `product_images_pos` para imágenes de productos en compose base y compose de entrega cliente.
- Se actualizó paquete `entrega-cliente` para Windows 10 Pro + WSL2 con scripts portables, variables `.bat` editables y ZIP regenerado con imágenes Docker exportadas.
- Se corrigió una referencia runtime a `TZ` en `sales/router.py`; no volver a importar/usar zona horaria local fuera de `app.core.timezone`, salvo dashboard usando `TZ` importado explícitamente desde ese módulo.
- Se corrigió anulación de venta para reponer stock solo cuando el producto controla stock.
- Se corrigió anulación de transferencia para persistir `anulado_en`, `anulado_por`, `anulado_motivo` y calcular correctamente `stock_antes/stock_despues` del movimiento reverso.
- Se reforzó administración de sucursales/almacenes: sucursales solo admin; almacenes no-admin solo dentro de su sucursal.
- Se corrigieron nombres de archivo frontend para usar fecha local en inventario, caja, operaciones, backup y reporting.
- Se cambió navegación frontend para roles personalizados: layouts solo exigen sesión, `dashboard` exige permiso explícito y el destino inicial se calcula por primer permiso disponible.
- `/sales/clientes` acepta permisos `ventas` o `clientes` para alinear el módulo de clientes del frontend con backend.
- Clientes no debe existir como página independiente; se gestiona dentro de la página `Personas`. Un rol con permiso `clientes` puede entrar a `/admin/personas` y ver la pestaña Clientes.
- `/sales/clientes` tiene endpoints completos de listar, obtener, crear, editar, activar/desactivar y baja lógica. Lectura acepta `ventas`, `clientes` o `personas`; gestión acepta `ventas` para crear desde POS o módulo `clientes/personas` + acción.
- `RolDialog` muestra páginas, acciones y otros permisos no categorizados para evitar ocultar permisos nuevos agregados en backend.
- Se agregó `/auth/me/context` para devolver rol, permisos, sucursal y flags del usuario actual sin requerir permiso `personas`; `AuthService` lo usa para poblar `localStorage` correctamente.

## Riesgos A Vigilar

- Endpoints con `limit=100000` o `.all()` grandes pueden seguir siendo costosos.
- Cualquier nueva pantalla que liste datos por sucursal debe tener validación backend, no solo filtro frontend.
- Cualquier nuevo filtro de fecha debe usar `app.core.timezone`.
- Cualquier nueva mutación frontend debe invalidar cache relacionada.
- Cambios de almacenes deben invalidar también stock, porque stock y venta rápida dependen de almacén.
- Anulaciones o reversos deben persistir columnas reales del modelo. En `MovimientoStock` las columnas son `anulado`, `anulado_en`, `anulado_por`, `anulado_motivo`; no usar nombres inventados como `nota_anulacion`.
- No tocar cambios ajenos del worktree sin permiso explícito.
- No borrar `__pycache__`, archivos generados o cambios previos si no fueron parte de la tarea solicitada.

## Principio De Trabajo Para La IA

- Leer este archivo antes de modificar código.
- Buscar helpers existentes antes de crear nuevos.
- No duplicar lógica de fechas, scoping, permisos o cache.
- Backend manda en seguridad y reglas de negocio.
- Frontend solo acompaña UX.
- Preferir cambios pequeños, verificables y coherentes con la arquitectura actual.
- Al terminar, reportar qué se cambió y qué comandos pasaron.
