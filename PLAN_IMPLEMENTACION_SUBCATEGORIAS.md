# Plan de Implementación: Categorías y Subcategorías

## Estado del documento

- **Estado:** Fase 1 implementada; Fases 2 a 5 pendientes.
- **Fecha:** 2026-09-13.
- **Alcance aprobado para la primera versión:** categoría y subcategoría, con un solo nivel de profundidad.
- **Objetivo:** mejorar la organización, búsqueda, operación del POS, importación y reportes sin romper los productos ni las categorías existentes.
- **Estimación:** 10 a 16 días de desarrollo y pruebas, dependiendo del estado de los datos y de la cantidad de ajustes visuales.

Este documento es el punto de continuidad para retomar la implementación. No se deben modificar los módulos legacy indicados en `angets.md`.

> **Decisión posterior:** antes de la primera importación masiva, revisar `PLAN_CLASIFICACION_GLOBAL.md`. Ese documento propone agregar una taxonomía global al catálogo maestro y mapearla automáticamente a las categorías locales. La jerarquía local implementada aquí se conserva como capa operativa y de excepciones.

## Registro de ejecución

### Fase 1: modelo, migración y validaciones

**Estado:** completada el 2026-09-13.

- Migración creada: `backend_pos/alembic/versions/b1c2d3e4f5a6_add_categoria_hierarchy.py`.
- Head aplicado en Docker: `b1c2d3e4f5a6`.
- `Categoria` ahora tiene `padre_id`, relaciones `padre`/`hijas`, `es_raiz` y `nivel`.
- La base impone relación padre-hijo dentro del mismo tenant mediante FK compuesta.
- La base impide terceros niveles mediante `trg_validar_categoria_jerarquia`.
- La base impide duplicados por nombre normalizado dentro del mismo nivel.
- CRUD de categorías valida tenant, padre válido, profundidad, ciclos, duplicados y eliminación de nodos con hijos.
- Eventos de categorías incluyen `padre_id` y `cuenta_admin_id`.
- Se verificaron `compileall`, `alembic current`, `alembic heads`, carga del mapper SQLAlchemy, FK, índices y trigger.
- La suite de tests no se ejecutó dentro de Docker porque `backend_pos/.dockerignore` excluye `tests`; el host no tiene instaladas las dependencias Python del backend.

**Siguiente paso:** Fase 2, actualizar API de productos/catálogo y exponer la jerarquía en todos los contratos necesarios antes de tocar el POS.

### Fase 2: productos, catálogo y contratos API

**Estado:** completada el 2026-09-13.

- Los endpoints de productos conservan `categoria_id` para compatibilidad y siguen validando que la categoría pertenezca al tenant.
- Las respuestas de producto ya incluyen la entidad `categoria`, cuyo contrato expone `padre_id`, `es_raiz` y `nivel`.
- Sugerencia de pedido, centro de precios y hoja de conteo exponen `categoria_padre_id` y `categoria_padre_nombre`.
- La importación/exportación de configuración del catálogo maestro conserva `categoria_id`, con validación por `cuenta_admin_id`; no se duplicó la categoría en el modelo global `catalogo_productos` porque la clasificación es propia de cada cuenta.
- Se validó la carga de los schemas Pydantic, mapper SQLAlchemy y helpers de relaciones dentro de Docker.

**Siguiente paso:** Fase 3, actualizar importación masiva de productos, filtros y consultas de reportes para resolver descendientes de una categoría raíz.

### Fase 3: importación, filtros y reportes backend

**Estado:** completada el 2026-09-13.

- La plantilla oficial y la exportación de productos usan `categoria` y `subcategoria` como columnas separadas.
- La hoja de listas muestra categorías raíz y subcategorías con su ruta padre/hija.
- Los archivos anteriores siguen siendo aceptados sin la columna `subcategoria`.
- La importación valida que la subcategoría pertenezca a la categoría raíz y al mismo tenant.
- `BORRAR` en categoría elimina ambas asignaciones; `BORRAR` en subcategoría deja el producto en la raíz indicada.
- Se agregó `_expand_categoria_ids` en reportes para resolver descendientes en backend.
- Margen por producto, productos sin rotación, rentabilidad por categorías y stock crítico aceptan filtros jerárquicos.
- Las respuestas de reportes exponen `categoria_padre_id` y `categoria_padre_nombre` donde corresponde.
- Se validó con Docker la carga de routers, generación de encabezados de Excel, mapper, expansión raíz/hija y `compileall`.

**Siguiente paso:** Fase 4, adaptar frontend y POS para administrar y navegar la jerarquía.

### Fase 4: frontend y POS

**Estado:** completada el 2026-09-13.

- Interfaces Angular de categorías incluyen `padre_id`, `es_raiz` y `nivel`.
- Administración de inventario permite crear y editar subcategorías mediante categoría principal.
- La tabla de categorías muestra el padre de cada nodo.
- Selectores de productos muestran la ruta `Categoría / Subcategoría`.
- Filtros de productos, stock, sin stock y conteo incluyen descendientes de una categoría raíz.
- El POS navega categorías principales y subcategorías, mantiene botón `Todos`, breadcrumb y búsqueda global.
- Los conteos del POS consideran productos directos y descendientes para la categoría raíz.
- Se mantuvieron permisos, eventos WebSocket y cache existentes.
- `yarn build` completó correctamente; Angular reportó únicamente warnings preexistentes de presupuesto de bundle/SCSS.

**Siguiente paso:** Fase 5, pruebas integrales y validación de despliegue.

### Fase 5: pruebas y validación de despliegue

**Estado:** completada con observaciones el 2026-09-13.

- `python3 -m compileall -q app alembic`: correcto.
- `git diff --check`: correcto.
- Alembic `current` y `heads`: `b1c2d3e4f5a6`.
- La base Docker conserva la migración aplicada y el trigger de jerarquía.
- Pruebas específicas en Docker aprobadas:
  - reglas de negocio: 9 tests;
  - aislamiento de catálogo: 4 tests;
  - plantilla de catálogo: 3 tests;
  - plantilla de productos: 4 tests.
- `yarn build`: correcto. Solo queda el warning de presupuesto de `inventario.component.scss`.
- `/health` del backend activo respondió `{"status":"ok"}`.
- La pantalla de login en `http://127.0.0.1:4300` cargó con HTTP 200, título `Ferreteria Union POS`, sin errores de consola ni requests fallidas.
- La suite completa contiene varios E2E que necesitan un backend HTTP levantado en `127.0.0.1:9010`; al ejecutarlos como contenedor aislado reportan errores de conexión y no representan regresiones de categorías.
- No se reemplazó el proceso Python que ya ocupaba el puerto `9010`; `docker compose up -d backend` no pudo recrearlo por ese conflicto y se preservó el proceso existente.
- `test_migration_catalogo_maestro_docker.py` conserva una expectativa histórica de head `aa1b2c3d4e5f`; debe actualizarse en una tarea de mantenimiento de pruebas para reconocer `b1c2d3e4f5a6` y no se modificó automáticamente para preservar cambios ajenos.

## Estado funcional actual

La funcionalidad de categorías y subcategorías de un nivel está implementada en backend, base de datos, importación, reportes, inventario y POS. Queda pendiente una validación E2E con el backend y frontend desplegados juntos, además de actualizar la expectativa histórica del test de migración.

## Contexto actual

Actualmente:

- `Producto` tiene una única referencia `categoria_id`.
- `Categoria` es una entidad plana y pertenece a `cuenta_admin_id`.
- Las reglas `tipo_uso` y `controlar_stock_default` viven en la categoría.
- La importación masiva usa la columna textual `categoria`.
- Inventario, stock, precios, POS, catálogo maestro y reportes filtran por `categoria_id`.
- La relación padre de categoría existió históricamente, pero fue eliminada por `a4b5c6d7e8f9_remove_categoria_padre_id.py`.
- El worktree ya contiene cambios no relacionados. La implementación debe evitar sobrescribirlos o revertirlos.

## Decisiones funcionales

### Jerarquía

Se implementará una sola profundidad:

```text
Categoría
└── Subcategoría
    └── Productos
```

No se implementará una jerarquía ilimitada ni un árbol recursivo para la primera versión.

### Modelo de datos

Se reutilizará la tabla `categorias` y se agregará una relación autorreferenciada:

- `categorias.padre_id`: nullable.
- `padre_id IS NULL`: categoría principal.
- `padre_id IS NOT NULL`: subcategoría.
- `padre_id` debe apuntar a otra categoría de la misma `cuenta_admin_id`.
- No se permitirá que una subcategoría sea hija de otra subcategoría.
- El índice será `(cuenta_admin_id, padre_id)`.
- La unicidad del nombre se evaluará dentro del mismo nivel y mismo padre:
  - categorías principales: `(cuenta_admin_id, nombre_normalizado)`;
  - subcategorías: `(cuenta_admin_id, padre_id, nombre_normalizado)`.

Se conservará `Producto.categoria_id`. El campo podrá referenciar una categoría principal o una subcategoría para mantener compatibilidad con los productos actuales.

### Asignación de productos

- Los productos actuales conservan su categoría sin migración destructiva.
- Los productos nuevos podrán asignarse a una categoría principal o subcategoría durante la transición.
- La interfaz recomendará asignar productos a subcategorías cuando la categoría tenga hijos.
- No se permitirá eliminar una categoría o subcategoría que tenga productos asociados.
- No se permitirá eliminar una categoría principal que tenga subcategorías.
- Mover una subcategoría entre categorías será posible solo si no genera conflicto de nombre y mantiene el mismo tenant.

Esta compatibilidad evita obligar a reclasificar todos los productos en la primera entrega.

### Reglas de stock

- `tipo_uso` y `controlar_stock_default` continuarán aplicándose según la categoría asignada al producto.
- Al crear una subcategoría, el frontend propondrá los valores de la categoría padre.
- El backend seguirá siendo la fuente de verdad y aplicará las reglas del nodo finalmente asignado.
- No se crearán campos paralelos ni se duplicarán helpers de reglas de stock.

### Filtros

- Seleccionar una categoría principal incluirá sus productos directos y los de sus subcategorías.
- Seleccionar una subcategoría incluirá únicamente sus productos.
- Se mantendrá la opción `Todas` y la opción de productos sin categoría donde ya exista.
- Los filtros backend recibirán IDs de categoría y resolverán los descendientes con reglas tenant-safe.
- No se confiará en que el frontend expanda la jerarquía para garantizar seguridad o exactitud.

### POS

La venta rápida mostrará:

1. Categorías principales.
2. Subcategorías de la categoría seleccionada.
3. Productos de la subcategoría o categoría seleccionada.


### Reportes e histórico

- Los reportes actuales seguirán funcionando con la categoría asignada al producto.
- Los reportes nuevos mostrarán `categoria_nombre` y, cuando corresponda, `subcategoria_nombre`.
- Agrupar por categoría principal incluirá productos directos y productos de sus subcategorías.
- Agrupar por subcategoría mostrará el detalle por nodo.
- No se alterarán snapshots históricos de ventas.
- Si un producto cambia de categoría, los reportes que consultan la categoría actual pueden reflejar la clasificación actual; los reportes históricos no deben inventar una subcategoría que no fue guardada en el snapshot.
- Antes de tocar las consultas históricas se debe verificar si existe snapshot suficiente en `detalle_ventas`.

## Cambios de base de datos

Crear una nueva migración Alembic posterior al head vigente, sin editar migraciones históricas.

### Migración propuesta

Archivo sugerido:

```text
backend_pos/alembic/versions/<revision>_add_categoria_parent_id.py
```

Cambios:

- Agregar `categorias.padre_id` nullable.
- Crear foreign key autorreferenciada con `ON DELETE RESTRICT` o comportamiento equivalente.
- Crear índices para tenant, padre y búsquedas por nombre.
- Agregar una restricción o trigger para impedir padre de otro nivel y padre de otro tenant.
- Verificar que los datos existentes permanezcan sin `padre_id`.
- Probar upgrade y downgrade en una base temporal.

No se debe reutilizar la migración que eliminó `padre_id`, ni asumir que la jerarquía histórica se puede recuperar.

## Cambios de backend

### Modelos y schemas

Archivos principales:

- `backend_pos/app/modules/inventory/models.py`
- `backend_pos/app/modules/inventory/schemas.py`
- `backend_pos/app/modules/inventory/router.py`
- `backend_pos/app/modules/catalog/models.py`, si el catálogo mantiene modelos propios.
- `backend_pos/app/modules/catalog/router.py`
- `backend_pos/app/modules/catalog/schemas.py`, si aplica.

Agregar:

- Campo `padre_id` y relación `padre`/`hijas` en el modelo.
- `padre_id` opcional en creación y actualización.
- Respuesta con `padre_id`, `es_raiz` y, cuando sea útil, `nivel`.
- Validaciones de existencia, tenant, ciclo, profundidad máxima y nombre duplicado.
- Respuestas ordenadas por nombre y luego por tipo de nodo.

Usar los helpers existentes de scope y acceso a entidades. No crear una validación paralela de tenant.

### API de categorías

Mantener las rutas actuales para evitar romper clientes:

- `POST /inventory/categorias`
- `GET /inventory/categorias`
- `GET /inventory/categorias/{id}`
- `PUT /inventory/categorias/{id}`
- `DELETE /inventory/categorias/{id}`

Extenderlas con:

- `padre_id` en payloads.
- `padre_id` y metadatos jerárquicos en respuestas.
- Filtros opcionales `solo_raices` y `padre_id` si la paginación o la UX los necesitan.

No es necesario crear un CRUD separado de `/subcategorias`; son la misma entidad y deben compartir permisos, scope y eventos.

### Reglas de actualización y eliminación

- No permitir `padre_id == id`.
- No permitir asignar como padre una subcategoría.
- No permitir padre de otra cuenta.
- No permitir convertir una categoría con subcategorías en subcategoría sin validar que la nueva relación siga teniendo como máximo un nivel.
- No permitir eliminar nodos con productos o hijos.
- Devolver errores HTTP claros y estables para que Angular pueda mostrarlos.

### Productos y reglas de categoría

Actualizar las funciones existentes, no crear helpers duplicados:

- `_apply_categoria_stock_default`.
- `_apply_categoria_producto_rules`.
- Validación de `categoria_id` en creación y actualización de productos.
- Serializadores que exponen el nombre de categoría.
- Consultas de catálogo y POS.

Cuando se necesite la categoría raíz, resolverla desde la relación ya validada, sin permitir joins fuera del tenant.

### Importación masiva

Archivos principales:

- `backend_pos/app/modules/inventory/router.py`.
- Pruebas de importación existentes.

La plantilla agregará una columna opcional:

```text
categoria | subcategoria
```

Reglas:

- `categoria` conserva su significado actual.
- `subcategoria` se busca dentro de la categoría indicada y de la misma cuenta.
- Si se informa subcategoría sin categoría, la fila se rechaza con error explícito.
- Si la subcategoría no pertenece a la categoría, la fila se rechaza.
- Vacío conserva el valor actual al actualizar, siguiendo la política existente.
- `BORRAR` elimina la asignación de categoría y subcategoría.
- Archivos anteriores, sin la columna nueva, siguen importándose.
- La hoja de listas debe separar categorías raíz y subcategorías o usar una lista validable sin ambigüedad.

Actualizar también la exportación de productos y la documentación de la plantilla.

### Catálogo maestro

Revisar y actualizar:

- Importación/exportación de `catalog_productos`.
- Validación de `categoria_id`.
- Respuestas que muestran categoría.
- Filtros del catálogo.

Debe definirse si la categoría del catálogo maestro pertenece al tenant o al catálogo global. La primera versión debe conservar el mismo scope que el modelo actual y no mezclar categorías entre cuentas.

### Reportes y dashboard

Archivos principales:

- `backend_pos/app/modules/reports/router.py`.
- `backend_pos/app/modules/reports/schemas.py`.
- `backend_pos/app/modules/reports/dashboard_router.py`.

Revisar todas las consultas que actualmente hacen `Producto.categoria_id` o `JOIN categorias`:

- margen por producto;
- rentabilidad por categorías;
- stock detallado;
- stock crítico y agotados;
- productos sin rotación;
- exportaciones.

Agregar filtros por subcategoría donde el endpoint sea paginado o filtrable. Los joins deben mantener filtros de cuenta, sucursal y almacén existentes.

## Cambios de frontend

### Modelos y servicios

Archivos principales:

- `frontend_pos/src/app/services/inventario.service.ts`.
- Interfaces/types de categorías en las páginas que los declaran.
- `frontend_pos/src/app/services/cache-invalidation.service.ts`, si el cache requiere una clave nueva.

Actualizar el tipo `Categoria` con:

- `padre_id`.
- `hijas` o una estructura equivalente si el endpoint devuelve árbol.
- `es_raiz`.

Preferir una lista plana con `padre_id` y construir el árbol en el frontend solo para presentación. El backend debe seguir entregando la lista completa y validando las relaciones.

### Administración de inventario

Archivo principal:

- `frontend_pos/src/app/pages/inventario/inventario.component.ts`.
- `frontend_pos/src/app/pages/inventario/inventario.component.html`.
- `frontend_pos/src/app/pages/inventario/inventario.component.scss`.

Cambios:

- Formulario para crear y editar categoría con selector de padre.
- Lista jerárquica o columnas `Categoría` y `Subcategoría`.
- Indicador visual de raíz/subcategoría.
- Prevención visual de seleccionar subcategorías como padre.
- Confirmaciones de movimiento y eliminación.
- Selector de categoría del producto que filtre subcategorías dependientes.
- Preservar presets de `tipo_uso` y control de stock.

### Filtros y operaciones

Revisar y adaptar:

- `frontend_pos/src/app/pages/vendedor-stock/vendedor-stock.ts`.
- `frontend_pos/src/app/pages/actualizar-precios/actualizar-precios.ts` y `.html`.
- Conteos, ajustes y sugerencia de pedido dentro de inventario.
- Componentes de filtros compartidos, si existen.

Al seleccionar una raíz, el frontend debe mostrar todos sus descendientes, pero el endpoint también debe recibir una selección semántica segura o los IDs resueltos por backend.

### POS

Archivo principal:

- `frontend_pos/src/app/pages/venta-rapida/venta-rapida.ts`.
- Plantilla y estilos asociados, si la navegación requiere cambios visuales.

Implementar navegación de dos pasos con:

- categorías principales;
- subcategorías;
- botón `Todos`;
- volver al nivel anterior;
- búsqueda global sin perder productos sin categoría;
- actualización por eventos WebSocket.

No cambiar la lógica de precios mínimos, presentaciones, stock o permisos de venta.

### Reportes

Archivos principales:

- `frontend_pos/src/app/pages/reportes/reportes.ts`.
- `frontend_pos/src/app/pages/reportes/reportes.html`.

Actualizar tipos, filtros, tablas, exportación Excel/PDF y etiquetas para mostrar categoría y subcategoría sin eliminar las columnas actuales.

### WebSocket y cache

Conservar los eventos:

- `categoria_creada`;
- `categoria_actualizada`;
- `categoria_eliminada`.

Sus payloads deben incluir, como mínimo, `categoria_id`, `padre_id` y `cuenta_admin_id` cuando sea seguro y necesario. El frontend debe invalidar el cache de categorías y limpiar suscripciones en `ngOnDestroy`.

No agregar polling si los eventos existentes son suficientes.

## Pruebas requeridas

### Base de datos y tenant

- Upgrade desde una base existente con categorías planas.
- Downgrade en base temporal.
- Categoría de cuenta A no puede ser padre de cuenta B.
- Producto de cuenta A no puede usar categoría de cuenta B.
- No se puede crear un tercer nivel.
- No se puede crear un ciclo.
- Nombres duplicados se validan dentro del mismo nivel, permitiendo el mismo nombre bajo padres distintos si la regla de negocio lo admite.

### Productos e inventario

- Crear y actualizar producto con categoría raíz.
- Crear y actualizar producto con subcategoría.
- Cambiar de subcategoría.
- Mantener reglas de stock y `tipo_uso`.
- Filtrar stock, conteo, ajustes y sugerencias por raíz y subcategoría.
- Verificar que FIFO, reservas, costos y ventas no cambien por la jerarquía.

### Importación

- Plantilla nueva con columna `subcategoria`.
- Plantilla antigua sin esa columna.
- Subcategoría válida.
- Subcategoría inexistente.
- Subcategoría de otra categoría.
- Subcategoría de otro tenant.
- `BORRAR` y celda vacía según la política vigente.
- Filas válidas guardadas aunque otras filas fallen.

### POS y frontend

- Navegar raíz → subcategoría → productos.
- Volver al nivel anterior.
- Buscar productos sin categoría.
- Recibir cambios por WebSocket.
- Validar permisos con `AuthService.canPage`, `canAction` o `canModuleAction`.
- Probar desktop y resolución móvil.

### Reportes

- Categoría raíz agrupa productos directos y de sus subcategorías.
- Subcategoría filtra solo su contenido.
- Sin categoría continúa visible.
- Stock físico, reservado, disponible y faltante no cambian.
- Fechas siguen usando `America/La_Paz` y rangos `[inicio, fin)`.
- Scope por cuenta, sucursal y almacén continúa funcionando.

## Secuencia de implementación

### Fase 0: inventario y respaldo

1. Confirmar `alembic heads` y estado de la base objetivo.
2. Respaldar base de datos antes de migrar.
3. Auditar categorías y productos actuales por cuenta.
4. Confirmar si existen nombres duplicados que requieran normalización.

### Fase 1: modelo y migración

1. Agregar `padre_id` al modelo y schemas.
2. Crear migración Alembic.
3. Implementar restricciones de tenant y profundidad.
4. Probar upgrade/downgrade en base temporal.

### Fase 2: API y reglas de negocio

1. Extender CRUD de categorías.
2. Agregar validaciones centralizadas.
3. Actualizar producto, catálogo maestro, POS y serializadores.
4. Actualizar eventos WebSocket.

### Fase 3: importación, filtros y reportes

1. Actualizar plantilla y parser Excel.
2. Actualizar filtros de inventario y operaciones.
3. Adaptar reportes y dashboard.
4. Agregar pruebas backend antes de cambiar la UI final.

### Fase 4: frontend y POS

1. Actualizar servicios y cache.
2. Implementar administración jerárquica.
3. Implementar selector de producto.
4. Implementar navegación del POS.
5. Actualizar filtros y reportes.

### Fase 5: validación y despliegue

1. Ejecutar pruebas backend.
2. Ejecutar `python3 -m compileall app tests alembic` desde `backend_pos`.
3. Ejecutar `yarn build` desde `frontend_pos`.
4. Ejecutar `git diff --check`.
5. Probar migración en staging.
6. Verificar login, permisos, WebSocket, ventas, stock y reportes.
7. Desplegar primero backend/migración y luego frontend compatible.

## Criterios de aceptación

La funcionalidad se considerará terminada cuando:

- Se puedan crear, editar, mover y eliminar subcategorías válidas.
- No existan fugas entre cuentas administradoras.
- No se puedan crear niveles superiores a categoría → subcategoría.
- Los productos actuales continúen operativos sin reclasificación obligatoria.
- La importación acepte archivos antiguos y nuevos.
- El POS permita navegar categorías y subcategorías sin perder búsqueda ni productos sin categoría.
- Inventario, stock, conteos, ajustes, precios y sugerencias filtren correctamente.
- Los reportes puedan distinguir categoría y subcategoría sin alterar FIFO, reservas ni costos.
- Los permisos actuales sigan siendo la fuente de autorización.
- WebSocket y cache actualicen todas las pantallas relevantes.
- Las pruebas de tenant, migración, importación, POS y reportes estén cubiertas.

## Fuera de alcance de la primera versión

- Jerarquía de más de dos niveles.
- Clasificación múltiple de un producto en varias categorías.
- Atributos dinámicos por categoría.
- Reglas de precios diferentes por subcategoría.
- Reasignación automática masiva basada en texto.
- Recuperación de la jerarquía eliminada por migraciones históricas.
- Reintroducción de calculadora, preparados, delivery o WhatsApp.

## Riesgos y decisiones pendientes antes de programar

1. Confirmar si se permitirá el mismo nombre de subcategoría bajo padres diferentes. Este plan lo permite.
2. Confirmar si los administradores necesitan una acción masiva para mover productos a una subcategoría. No es requisito de la primera entrega.
3. Confirmar si el catálogo maestro usa categorías por cuenta o globales. No se debe implementar hasta verificarlo en el módulo actual.
4. Revisar snapshots históricos de ventas antes de agregar nombres de subcategoría a reportes históricos.
5. Medir cantidad real de categorías y productos para decidir si el endpoint plano necesita paginación.

## Archivos de referencia

- `angets.md`
- `backend_pos/app/modules/inventory/models.py`
- `backend_pos/app/modules/inventory/schemas.py`
- `backend_pos/app/modules/inventory/router.py`
- `backend_pos/app/modules/catalog/router.py`
- `backend_pos/app/modules/reports/router.py`
- `backend_pos/app/modules/reports/schemas.py`
- `backend_pos/app/modules/reports/dashboard_router.py`
- `backend_pos/alembic/versions/a4b5c6d7e8f9_remove_categoria_padre_id.py`
- `frontend_pos/src/app/services/inventario.service.ts`
- `frontend_pos/src/app/pages/inventario/inventario.component.ts`
- `frontend_pos/src/app/pages/inventario/inventario.component.html`
- `frontend_pos/src/app/pages/venta-rapida/venta-rapida.ts`
- `frontend_pos/src/app/pages/reportes/reportes.ts`
