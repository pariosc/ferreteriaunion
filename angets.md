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
- `backend_pos/app/modules/reports/`: reportes y dashboard.
- `backend_pos/alembic/versions/`: migraciones. Última: `a8b2c3d4e5f6_add_consumos_bases.py`.
- `frontend_pos/src/app/services/`: servicios Angular, cache, y `filter-persistence.service.ts` (persistencia de filtros).
- `frontend_pos/src/app/pages/`: pantallas principales. Incluye `calculadora/` (control de bases).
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

### Infraestructura y seguridad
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

### Entregas y despliegue
- Se actualizó paquete `entrega-cliente` para Windows 10 Pro + WSL2 con scripts portables, variables `.bat` editables y ZIP regenerado con imágenes Docker exportadas.

### Timezone y fechas
- Se corrigió una referencia runtime a `TZ` en `sales/router.py`; no volver a importar/usar zona horaria local fuera de `app.core.timezone`, salvo dashboard usando `TZ` importado explícitamente desde ese módulo.

### Ventas y caja
- Se corrigió anulación de venta para reponer stock solo cuando el producto controla stock.
- Se corrigió anulación de transferencia para persistir `anulado_en`, `anulado_por`, `anulado_motivo` y calcular correctamente `stock_antes/stock_despues` del movimiento reverso.
- Se corrigió bug de `usa_conversion` en ventas (`sales/crud.py` línea 231 y `sales/router.py` línea 356): `MovimientoStock.cantidad` ahora usa `cantidad_stock` convertido (`detalle.cantidad / factor_conversion`) en vez del valor crudo. Esto asegura que los reportes de litros de bases sean correctos.
- Se agregó botón "Corregir" en historial de ventas: anula la venta, guarda los datos en `sessionStorage`, redirige al POS con el carrito precargado. Permite editar y recobrar. No modifica la venta original (auditable).

### Inventario y sucursales
- Se reforzó administración de sucursales/almacenes: sucursales solo admin; almacenes no-admin solo dentro de su sucursal.
- Se corrigieron nombres de archivo frontend para usar fecha local en inventario, caja, operaciones, backup y reporting.
- Se agregó relación `producto` y `almacen` al modelo `Stock` (`inventory/models.py`) para acceso ORM sin N+1.
- Se corrigieron los botones rápidos de `equivalencia_litros` en el modal de productos: `0.225 L` → `0.240 L`. Las medidas físicas reales son: galón (3.6 L), cuarto (0.9 L), botella (0.240 L).

### Roles, permisos y navegación
- Se cambió navegación frontend para roles personalizados: layouts solo exigen sesión, `dashboard` exige permiso explícito y el destino inicial se calcula por primer permiso disponible.
- `/sales/clientes` acepta permisos `ventas` o `clientes` para alinear el módulo de clientes del frontend con backend.
- Clientes no debe existir como página independiente; se gestiona dentro de la página `Personas`. Un rol con permiso `clientes` puede entrar a `/admin/personas` y ver la pestaña Clientes.
- `/sales/clientes` tiene endpoints completos de listar, obtener, crear, editar, activar/desactivar y baja lógica. Lectura acepta `ventas`, `clientes` o `personas`; gestión acepta `ventas` para crear desde POS o módulo `clientes/personas` + acción.
- `RolDialog` muestra páginas, acciones y otros permisos no categorizados para evitar ocultar permisos nuevos agregados en backend.
- Se agregó `/auth/me/context` para devolver rol, permisos, sucursal y flags del usuario actual sin requerir permiso `personas`; `AuthService` lo usa para poblar `localStorage` correctamente.
- Se agregó permiso `calculadora` al catálogo de permisos visibles en `RolDialog`.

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

**Corrección de reportes de preparados:**
- `calculator/router.py` y `reports/router.py`: para preparados (`controlar_stock=False`), `DetalleVenta.cantidad` ya viene en litros desde el POS (ej: 0.9 para 1/4 galón). Se eliminó la multiplicación por `Producto.equivalencia_litros` que duplicaba la conversión. Ahora se suma `DetalleVenta.cantidad` directamente.

### Persistencia de estado entre navegaciones

**Objetivo:** Que los filtros, selecciones y el carrito del POS sobrevivan al navegar entre páginas dentro de la misma sesión del navegador.

**Servicio:** `filter-persistence.service.ts` — Servicio genérico que guarda/restaura objetos en `sessionStorage` con prefijo `pos_filtros_`. Soporta serialización JSON de señales, strings, números y fechas.

**Páginas con persistencia de filtros:**

| Página | Clave | Qué persiste | Mecanismo |
|---|---|---|---|
| `venta-rapida` (POS) | `pos_carrito` | Carrito completo, cliente, descuento, método de pago, almacén | `guardarEstadoCarrito()` en cada mutación del carrito. Se limpia al cobrar o "Nueva venta". |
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
- **Preparados ya usan litros en el POS**: `DetalleVenta.cantidad` para preparados (`controlar_stock=False`) viene en litros desde el frontend (ej: 0.9 = 1/4 galón). No multiplicar por `equivalencia_litros` en reportes — sería doble conversión.
- **Medidas físicas reales de latas**: galón (3.6 L), cuarto (0.9 L), botella (0.240 L). No usar 1 L ni 0.225 L para cálculos de consumo de bases.
- **`ConsumoBase.equivalencia_litros` ≠ `Producto.equivalencia_litros`**: mismo nombre de columna, distinto significado. En `ConsumoBase` almacena litros reales consumidos en la operación. En `Producto` almacena el factor de conversión unidades→litros.

## Principio De Trabajo Para La IA

- Leer este archivo antes de modificar código.
- Buscar helpers existentes antes de crear nuevos.
- No duplicar lógica de fechas, scoping, permisos o cache.
- Backend manda en seguridad y reglas de negocio.
- Frontend solo acompaña UX.
- Preferir cambios pequeños, verificables y coherentes con la arquitectura actual.
- Al terminar, reportar qué se cambió y qué comandos pasaron.
