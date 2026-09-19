# Plan de Clasificación Global del Catálogo

## Estado

- **Estado:** diseño propuesto, todavía no implementado.
- **Motivo:** evitar clasificar manualmente la misma familia de productos en dos o más ferreterías durante la primera importación.
- **Relación con:** `PLAN_IMPLEMENTACION_SUBCATEGORIAS.md`.
- **Decisión recomendada:** taxonomía global para reutilizar clasificación, categorías locales para reglas operativas y excepciones.

### Registro de ejecución

**G2 completada el 2026-09-13.**

- Creada la entidad `categorias_globales` con raíz/subcategoría de un nivel.
- `catalogo_productos.categoria_global_id` permite clasificar la identidad maestra.
- `categorias.categoria_global_id` permite mapear la taxonomía global a categorías operativas locales.
- La migración `d3e4f5a6b7c8_add_global_catalog_taxonomy.py` fue aplicada y es el head actual.
- La base valida códigos únicos, nombres por nivel y profundidad mediante trigger.
- CRUD `/catalog/categorias-globales` creado; escritura restringida a `superadmin` y lectura para administradores autorizados.
- `Producto.categoria_id` no fue eliminado.

**Siguiente paso:** G3, plantilla e importación inicial de taxonomía y productos maestros.

**G3 backend completada el 2026-09-13.**

- Se creó `GET/POST /catalog/categorias-globales/plantilla|importar`.
- La importación global usa códigos estables, soporta raíces y subcategorías, es repetible y reporta errores por fila.
- La plantilla de productos maestros incluye `categoria_global_codigo` y `subcategoria_global_codigo`.
- La importación de productos maestros resuelve ambos códigos y conserva la clasificación anterior si las columnas no existen.
- Al vincular un producto maestro clasificado, se crean automáticamente en la cuenta las categorías locales mapeadas y se asigna `Producto.categoria_id` solo cuando no existía una clasificación local.
- Las excepciones locales se conservan porque una categoría local existente no se sobrescribe automáticamente.

**Siguiente paso:** G4, pantalla superadmin para administrar taxonomía global y visualización de clasificación global/local.

**G4 base completada el 2026-09-13.**

- El servicio Angular administra categorías globales y descarga/importa su plantilla.
- La pantalla de Catálogo común muestra la clasificación global y permite crear raíces/subcategorías.
- El editor de productos maestros permite seleccionar la categoría global.
- La tabla conserva la identidad, estado y vínculos del catálogo maestro.
- `yarn build` continúa pasando; permanece únicamente el warning de presupuesto de SCSS de inventario.
- El código global ya no es obligatorio en el formulario: el backend lo genera automáticamente a partir del nombre y su padre.
- El código interno continúa apareciendo en exportaciones para permitir importaciones idempotentes y sincronización estable.
- La pantalla prioriza nombre, jerarquía y búsqueda; el código queda como dato técnico secundario.
- La identidad global queda administrada únicamente por `superadmin`; los administradores de tienda solo consultan y vinculan productos.
- Las altas locales ya no crean automáticamente una identidad global; pueden permanecer como productos locales hasta ser vinculadas por el catálogo maestro.
- La fotografía de productos vinculados también queda protegida para evitar que una tienda sobrescriba la identidad compartida.

**Pendiente:** mostrar indicadores global/local y excepciones dentro de Inventario para administradores de cada cuenta, además de ejecutar una importación real de staging.

**Sincronización y auditoría implementadas el 2026-09-13.**

- `POST /catalog/categorias-globales/sincronizar` revisa productos maestros vinculados.
- Soporta selección por cuenta, modo `solo_sin_clasificar` y modo de aplicación.
- Devuelve revisados, asignados, categorías locales creadas, excepciones y conflictos.
- La acción no sobrescribe una clasificación local existente.
- Superadmin puede ejecutar la sincronización desde Catálogo común.
- Inventario muestra la clasificación global junto a la categoría local.
- Se validó el modo de simulación con base Docker vacía: respuesta correcta sin modificaciones.
- El ciclo Excel quedó completo para catálogo maestro: plantilla, importación y exportación con códigos globales.
- El ciclo Excel de taxonomía global también quedó completo: plantilla, importación y exportación.

**Siguiente paso:** G5, probar con una copia de staging, importar la taxonomía real y revisar conflictos antes de aplicar la sincronización a las tiendas.

### G5: auditoría de datos actual

**Estado:** simulación completada el 2026-09-13.

Auditoría de la base Docker actual:

- `categorias_globales`: 0.
- Productos maestros: 34.
- Productos tenant vinculados: 30.
- Productos vinculados con clasificación global: 0.

La simulación de sincronización con `aplicar=false` devolvió cero cambios y no modificó datos. No se ejecutó una sincronización real porque todavía no existe una taxonomía global aprobada para importar.

También se agregaron pruebas de estructura y contrato global; las 3 pruebas pasan en Docker.

**Próximo paso operativo:** preparar la plantilla real de categorías globales, importarla en staging y ejecutar primero la simulación para revisar conflictos.

La auditoría detallada quedó documentada en `INFORME_AUDITORIA_TAXONOMIA_GLOBAL.md`. No se generó ni aplicó una taxonomía automáticamente porque la base actual tiene pocas categorías y la mayoría de los productos aún no están clasificados.

## Problema que se quiere resolver

Las cuentas administradoras pueden compartir los mismos productos, pero actualmente cada producto tenant tiene su propia categoría. Esto puede obligar a repetir la clasificación en cada tienda.

La solución no debe hacer que una categoría global controle directamente:

- precios;
- stock;
- proveedores;
- almacenes;
- reglas comerciales particulares;
- permisos o alcance tenant.

## Diseño recomendado

Usar dos capas relacionadas:

```text
Catálogo maestro global
└── CategoriaGlobal
    └── SubcategoriaGlobal
        └── CatalogoProducto.categoria_global_id

Cuenta administradora
└── Categoria local
    └── Producto.categoria_id
```

La categoría global clasifica la identidad compartida. La categoría local sigue siendo la clasificación operativa de cada cuenta.

### Por qué no reemplazar directamente la categoría local

La categoría local actual contiene reglas que no son puramente descriptivas, por ejemplo `tipo_uso` y `controlar_stock_default`. Además, pertenece a una cuenta y ya es utilizada por inventario, filtros y reportes.

Reemplazarla por una categoría global produciría:

- reglas de stock compartidas accidentalmente entre cuentas;
- conflictos si una tienda necesita una excepción;
- cambios tenant-wide difíciles de revertir;
- riesgo para reportes y operaciones existentes.

La clasificación global debe ahorrar trabajo, no eliminar el aislamiento operativo.

## Modelo de datos propuesto

### Nueva tabla `categorias_globales`

Campos recomendados:

- `id` UUID.
- `nombre`.
- `padre_id` nullable, con máximo un nivel.
- `codigo` opcional, único global y estable para importaciones.
- `esta_activa`.
- `orden_visual`.
- `color_pastel` opcional, únicamente visual.
- `creado_en`, `actualizado_en`.

Reglas:

- `padre_id IS NULL` representa categoría raíz.
- `padre_id IS NOT NULL` representa subcategoría.
- No se permite un tercer nivel.
- No se permiten ciclos.
- El nombre es único por nivel.
- Las categorías globales no contienen `cuenta_admin_id`.
- No deben contener reglas de stock, precios ni permisos.

### `catalogo_productos`

Agregar:

- `categoria_global_id` nullable, FK a `categorias_globales`.

El campo será nullable para conservar productos maestros existentes sin clasificación y permitir una migración gradual.

### `categorias` locales

Agregar:

- `categoria_global_id` nullable, FK a `categorias_globales`.

Esto representa el mapeo de una categoría operativa local a su categoría canónica global.

Reglas:

- Una categoría local raíz solo puede mapear a una categoría global raíz.
- Una subcategoría local solo puede mapear a una subcategoría global cuyo padre corresponda al padre local.
- El mapeo debe respetar `cuenta_admin_id` de la categoría local.
- Dos categorías locales de la misma cuenta pueden mapear a la misma categoría global si existe una necesidad operativa.
- Eliminar una categoría global no debe borrar categorías locales ni productos; debe bloquearse si tiene referencias o marcarse inactiva.

### `productos` locales

Mantener `Producto.categoria_id`.

La clasificación global se obtiene por:

```text
Producto.categoria_id
→ Categoria.categoria_global_id
```

Para productos vinculados al catálogo, la categoría global también puede consultarse desde:

```text
Producto.catalogo_producto
→ CatalogoProducto.categoria_global_id
```

Durante la vinculación, ambas capas deben quedar alineadas salvo que el administrador haya elegido una excepción local explícita.

## Flujo de primera importación

### Paso 1: importar taxonomía global

El superadmin carga o mantiene una plantilla con:

```text
codigo_categoria_global
categoria
codigo_subcategoria_global
subcategoria
esta_activa
orden_visual
```

La importación debe ser idempotente:

- código existente actualiza;
- código nuevo crea;
- nombre desconocido no se crea silenciosamente sin código;
- categorías duplicadas o jerarquías inválidas rechazan la fila;
- las filas válidas se guardan aunque existan errores en otras filas.

### Paso 2: importar productos maestros

La plantilla global de productos agrega:

- `categoria_global_codigo`.
- `subcategoria_global_codigo`.

Preferir códigos estables sobre nombres para evitar ambigüedades. Los nombres pueden mantenerse como columnas legibles, pero el backend debe resolver por código.

### Paso 3: vincular o crear productos tenant

Al crear o vincular un producto en cada cuenta:

1. Leer la categoría global del producto maestro.
2. Buscar el mapeo local de la cuenta.
3. Si existe, usarlo.
4. Si no existe, crear automáticamente la categoría local raíz/subcategoría con el nombre global y valores operativos seguros.
5. Asignar `Producto.categoria_id` al nodo local creado.
6. Mantener precios, proveedor, stock y configuración comercial propios de la cuenta.
7. Registrar si la asignación fue automática o modificada manualmente.

No se debe exigir que el usuario seleccione categoría producto por producto durante la primera importación.

### Paso 4: reporte de conflictos

La importación debe informar:

- productos sin categoría global;
- códigos globales inexistentes;
- categorías locales con mapeo incompatible;
- productos con una clasificación local diferente a la global;
- categorías creadas automáticamente;
- categorías que requieren revisión manual.

## Reglas de precedencia

### Producto vinculado sin excepción local

La clasificación global del catálogo es la fuente sugerida y la categoría local se sincroniza automáticamente.

### Producto con excepción local

La categoría local puede diferir de la global para esa cuenta. La diferencia debe quedar registrada, no sobrescribirse en cada sincronización del catálogo.

### Cambio posterior de categoría global

No debe mover automáticamente productos que tengan excepción local.

Para productos sin excepción:

- actualizar el mapeo local si ya existe;
- crear el nodo local si falta;
- emitir evento de sincronización dentro de cada cuenta afectada;
- registrar resultado y errores.

## API propuesta

Crear el módulo global dentro del catálogo maestro, con permisos exclusivos de superadmin para administración:

- `GET /catalog/categorias-globales`.
- `POST /catalog/categorias-globales`.
- `PUT /catalog/categorias-globales/{id}`.
- `DELETE /catalog/categorias-globales/{id}` o desactivación segura.
- `GET /catalog/categorias-globales/plantilla`.
- `POST /catalog/categorias-globales/importar`.
- `POST /catalog/categorias-globales/sincronizar` para ejecutar asignaciones masivas controladas.

El catálogo maestro debe exponer en sus respuestas:

- `categoria_global_id`.
- `categoria_global_nombre`.
- `subcategoria_global_id`.
- `subcategoria_global_nombre`.

Los endpoints tenant pueden exponer además:

- `categoria_id` local.
- `categoria_nombre` local.
- `clasificacion_global_id`.
- `clasificacion_global_nombre`.
- `tiene_excepcion_clasificacion`.

## Frontend

### Superadmin

Agregar una pantalla de taxonomía global para:

- crear y editar categorías raíz/subcategorías;
- importar y exportar clasificación;
- buscar por código y nombre;
- ver cuántos productos maestros usan cada nodo;
- ejecutar sincronización masiva;
- revisar conflictos.

### Administrador de cuenta

Mostrar la clasificación global en catálogo e inventario, pero permitir solo las acciones autorizadas:

- aceptar asignación automática;
- crear una excepción local;
- volver a heredar clasificación global;
- revisar productos sin clasificación.

No permitir que un administrador modifique la taxonomía global directamente.

### POS y reportes

- El POS puede navegar por clasificación local para respetar excepciones.
- Los reportes operativos deben seguir usando clasificación local.
- Los reportes comparativos entre cuentas pueden usar clasificación global.
- Los filtros deben indicar si filtran por clasificación local o global.

## Migración desde la implementación actual

La jerarquía local ya implementada no debe eliminarse.

Secuencia:

1. Crear `categorias_globales` y su migración.
2. Agregar `categoria_global_id` a `catalogo_productos` y `categorias` locales.
3. Crear códigos globales para categorías existentes mediante un proceso explícito, no por nombres silenciosos.
4. Mapear categorías locales equivalentes por cuenta.
5. Marcar como pendientes las categorías ambiguas.
6. Clasificar productos maestros.
7. Sincronizar productos vinculados sin excepción.
8. Verificar conteos antes y después.
9. Mantener productos sin categoría operativos.

No se deben borrar categorías locales ni cambiar precios, stock, FIFO, reservas o historiales durante esta migración.

## Seguridad y tenant

- Solo superadmin administra la taxonomía global.
- Un admin no puede modificar la clasificación global de otra cuenta.
- La sincronización debe validar cuenta destino antes de crear categorías locales.
- Los productos de una cuenta nunca deben recibir una categoría local de otra cuenta.
- La taxonomía global no debe utilizarse como bypass de `cuenta_admin_id`.
- Las respuestas globales no deben exponer costos, stock ni datos privados de tenants.

## Pruebas requeridas

- Crear raíz y subcategoría global.
- Rechazar tercer nivel y ciclos.
- Importar taxonomía de forma idempotente.
- Impedir referencias a categorías globales inexistentes.
- Crear automáticamente clasificación local al vincular producto.
- Reutilizar mapeo local existente.
- Crear excepción local y conservarla ante cambios globales.
- Sincronizar dos cuentas sin mezclar categorías locales.
- Importar productos sin clasificación sin bloquear toda la carga.
- Reportar conflictos de códigos y jerarquías.
- Mantener precios, stock, FIFO, reservas y proveedores sin cambios.
- Verificar permisos de superadmin y admin.
- Verificar que reportes operativos sigan usando clasificación local.

## Orden de implementación

### Fase G1: diseño y auditoría

- Confirmar si todos los productos maestros deben tener clasificación.
- Definir catálogo de códigos globales.
- Auditar categorías locales actuales y detectar duplicados.
- Definir excepciones permitidas.

### Fase G2: backend y base de datos

- Crear modelo y migración de `categorias_globales`.
- Agregar relaciones globales a catálogo y categorías locales.
- Implementar CRUD y validaciones.
- Implementar mapeo y sincronización automática.

### Fase G3: importación inicial

- Crear plantilla de taxonomía.
- Crear plantilla de productos maestros con códigos globales.
- Ejecutar importación en staging.
- Revisar conflictos y conteos.

### Fase G4: frontend

- Pantalla superadmin de taxonomía.
- Indicadores global/local en inventario.
- Gestión de excepciones.
- Filtros y sincronización.

### Fase G5: pruebas y producción

- Ejecutar pruebas tenant-safe.
- Ejecutar importación de prueba.
- Comparar productos antes/después.
- Respaldar base.
- Ejecutar migración en producción.
- Importar primero taxonomía y después productos.

## Criterios de aceptación

- La clasificación común se carga una sola vez.
- Las dos tiendas reciben categorías locales automáticamente al vincular/importar productos.
- Ningún producto requiere selección manual individual salvo conflictos o excepciones.
- Cada cuenta conserva sus precios, proveedores, stock y reglas operativas.
- Un cambio global no sobrescribe excepciones locales.
- No existen fugas entre tenants.
- La importación es repetible sin duplicar categorías ni productos.
- La clasificación actual puede continuar funcionando mientras se migra.

## Decisión pendiente antes de programar

Confirmar si la categoría global será:

1. **Solo una clasificación común sugerida**, con posibilidad de excepciones locales. **Recomendado.**
2. **Clasificación obligatoria para todos los tenants**, sin excepciones.

La opción 1 es más segura y permite ahorrar trabajo sin bloquear diferencias futuras entre las tiendas.
