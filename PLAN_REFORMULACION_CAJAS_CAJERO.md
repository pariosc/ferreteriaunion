# Plan de reformulacion de cajas y nuevo modulo de cajero

## Estado del documento

- **Estado:** implementación local en validación; no desplegada en el VPS.
- **Fecha:** 2026-09-21.
- **Objetivo:** separar la preparacion comercial de una venta del manejo de dinero, sin perder el flujo directo para usuarios autorizados ni alterar el historial existente.
- **Produccion:** el sistema ya opera en un VPS; todos los cambios deben ser compatibles con datos existentes y desplegarse mediante una migracion Alembic y `./actualizar.sh`.
- **Documento rector:** este plan debe aplicarse junto con `angets.md` y `GUIA-DESPLIEGUE-VPS.md`.

## Avance local al 2026-09-21

- Implementados migración Alembic, rol `vendedor_cajero`, permisos, atribución comercial/financiera, reserva FIFO y transición de notas a cobros.
- Implementados la página Cobros y el seguimiento de notas del vendedor (incluida cancelación de notas pendientes).
- Cobros incluye una pestaña de historial paginado con fechas, metodo de pago, busqueda y acceso al comprobante. El administrador ve la sucursal; un vendedor-cajero solo sus cobros, incluso de turnos cerrados.
- Prueba de integración reversible con PostgreSQL local: reserva, competencia por stock, cobro, consumo FIFO e idempotencia. La compilación del frontend y las pruebas unitarias pasan.
- Pruebas de concurrencia con conexiones PostgreSQL independientes y una base temporal migrada con Alembic: toma simultánea de una nota por dos cajeros, reserva simultánea del mismo stock y cobro frente a venta directa. Se agregó prueba HTTP entre dos procesos backend para toma simultánea y reintento de cobro: una sola toma, una sola venta y un solo descuento de stock. La base temporal se elimina al finalizar.
- La prueba multiproceso detectó y permitió corregir una lectura ORM obsoleta tras `FOR UPDATE`; las mutaciones de notas ahora refrescan su estado antes de validar versión/propietario. Un reintento del cajero original devuelve la misma venta sin emitir otra notificación; otro cajero recibe conflicto.
- Migración sobre datos anteriores al módulo validada en base temporal: conserva ventas, atribuye `cobrado_por_id` al dueño de la caja (o al vendedor si no había caja) y ajusta permisos de `vendedor`/`admin`. Pruebas frontend del histórico y compilación pasan.
- Batería local final: 143 pruebas backend seleccionadas (1 omitida por requerir otra integración), 41 pruebas frontend, 5 pruebas de migración/concurrencia multiproceso y 1 integración transaccional de caja. Compilación frontend, sintaxis Python, Alembic `head/current` y `git diff --check` correctos. Las suites legacy Docker que borran fixtures amplios no se ejecutaron sobre la base compartida.
- El turno de Cobros enlaza al detalle de venta del historial para ver e imprimir el comprobante; falta validar presencialmente la impresión en los dispositivos reales.
- Pendiente antes de producción: revisión presencial del circuito con usuarios reales, validación de impresión y plan de despliegue/retroceso con respaldo. El VPS no se ha modificado.

## Decisiones funcionales aprobadas

1. El vendedor normal prepara una nota y la envia a caja.
2. El vendedor normal no abre caja, no la cierra, no registra pagos y no maneja dinero.
3. El administrador puede actuar como cajero por defecto.
4. Solo vendedores expresamente autorizados por el administrador pueden actuar como cajeros.
5. El cajero usa una pagina nueva para ver y cobrar notas pendientes.
6. La venta conserva dos responsables:
   - responsable comercial: vendedor que preparo la nota;
   - responsable financiero: cajero que recibio el dinero.
7. La sesion de caja y el arqueo pertenecen al cajero.
8. La venta oficial y su numero se crean unicamente cuando el cobro se confirma.
9. El producto solo se entrega despues de que la nota figure como cobrada.
10. Las ventas directas continuan disponibles para administradores y vendedores autorizados como cajeros.
11. Las ventas, sesiones de caja, arqueos y reportes historicos no se eliminan ni se reinterpretan.

## Flujos definitivos

### Vendedor normal

```text
Arma el carrito
    -> revisa cliente, cantidades, precios y descuento
    -> Enviar a caja
    -> el backend valida y reserva stock FIFO
    -> recibe codigo de cobro
    -> inicia automaticamente un carrito nuevo
    -> espera confirmacion de pago
    -> entrega el producto cuando la nota aparece COBRADA
```

### Administrador o vendedor-cajero

```text
Abre su sesion de caja
    -> entra a Cobros
    -> selecciona o escanea una nota pendiente de la misma sucursal
    -> verifica el resumen, sin editar productos ni precios
    -> registra uno o varios medios de pago
    -> confirma el cobro
    -> el backend crea la venta y consume las reservas FIFO
    -> el dinero queda en la sesion del cajero
    -> imprime ticket/nota y notifica al vendedor
```

### Venta directa autorizada

```text
Administrador o vendedor-cajero arma la venta
    -> cobra desde el POS actual
    -> vendedor y cajero son la misma persona
    -> la venta se vincula a su propia sesion de caja
```

## Matriz de permisos

| Perfil | Preparar venta | Enviar a caja | Abrir/cerrar caja | Pagina Cobros | Cobrar directo |
|---|---:|---:|---:|---:|---:|
| Administrador | Si | Si | Si | Si | Si |
| Vendedor normal | Si | Si | No | No | No |
| Vendedor-cajero | Si | Si | Si | Si | Si |
| Superadmin | Soporte controlado | Segun contexto | Si | Si | Si |

Permisos nuevos:

- `cajero`: acceso a la pagina Cobros.
- `ventas_enviar_caja`: permite congelar y enviar una nota.
- `caja_cobrar`: permite tomar y cobrar notas pendientes.

Permisos existentes que se conservan:

- `ventas`: acceso al POS y preparacion de ventas.
- `caja`: acceso a caja y arqueo.
- `caja_abrir`.
- `caja_cerrar`.

Cambios en roles base:

- `admin`: recibe `cajero`, `ventas_enviar_caja` y `caja_cobrar` por defecto.
- `superadmin`: recibe los permisos nuevos para soporte, sujeto al scope del backend.
- `vendedor`: recibe `ventas_enviar_caja` y pierde `caja`, `caja_abrir` y `caja_cerrar`.
- crear un rol base `vendedor_cajero`, o permitir un rol personalizado equivalente, con permisos de vendedor mas caja/cajero.

No se debe comprobar el nombre del rol para autorizar el cobro. El backend debe exigir modulo y accion. La excepcion comercial del rol exacto `admin` para precio minimo se evalua cuando se envia la nota; un administrador que solo actua como cajero no puede usar su privilegio para cambiar la nota de otro vendedor.

## Terminologia

- **Carrito:** `pos_session` en estado `abierta`, editable solo por su propietario.
- **Orden de cobro o preventa:** `pos_session` congelada y enviada a caja.
- **Venta:** registro definitivo en `ventas`, creado despues del pago.
- **Codigo de cobro:** identificador numerico de seis digitos para localizar una orden en la cola (puede crecer despues de agotar ese rango); no es el numero oficial de venta. Las ordenes ya emitidas conservan su codigo anterior.

No llamar venta a una orden pendiente en contratos o reportes contables. Tampoco reutilizar el modulo de Notas y Tareas para este flujo.

## Maquina de estados

Estados de `pos_sessions`:

```text
abierta
  | enviar
  v
pendiente_cobro
  | tomar temporalmente
  v
en_cobro
  | confirmar pago       -> cobrada
  | devolver con motivo  -> rechazada
  | cancelar             -> cancelada
  | superar vencimiento  -> vencida
```

Reglas:

- Solo `abierta` admite cambios de cliente, productos, cantidades, precios o descuento.
- `pendiente_cobro` y `en_cobro` son comercialmente inmutables.
- `en_cobro` es una toma temporal con vencimiento corto para evitar que una nota quede bloqueada por un navegador cerrado.
- Solo `pendiente_cobro` o una toma vencida pueden ser tomadas por otro cajero.
- Solo `cobrada` referencia una venta definitiva.
- Todo cambio de estado debe validar la version para evitar escrituras perdidas.
- Los estados finales no pueden regresar a un estado editable.

## Politica de precios y datos congelados

Al enviar a caja, el backend vuelve a resolver y validar:

- tenant, sucursal y almacen;
- cliente;
- productos y presentaciones activas;
- cantidades y conversion a unidad base;
- precio minimo segun el vendedor que prepara la nota;
- descuento maximo;
- total bruto, descuento y total final;
- disponibilidad efectiva de stock.

Despues del envio:

- productos, cantidades, presentaciones, precios, descuento y total quedan congelados;
- el cajero no puede cambiarlos;
- el medio de pago sugerido por el vendedor, si se conserva, es solo informativo;
- los pagos definitivos siempre los registra el cajero;
- la nota conserva sus precios validados hasta que se cobre o venza;
- si existe un error comercial, el cajero la rechaza con motivo y el vendedor arma o corrige una nueva nota.

## Reserva de stock

### Decision

La nota debe reservar stock cuando se envia a caja. No esperar hasta el pago, porque otro usuario podria vender el mismo producto y el cajero terminaria cobrando mercaderia no disponible.

Duracion inicial recomendada: **30 minutos**, configurable sin depender del frontend.

### Comportamiento

- Reservar solo productos con `controlar_stock=true`.
- Reservar cantidad base sobre capas FIFO disponibles.
- Considerar simultaneamente reservas interadmin y reservas de ordenes de cobro.
- No modificar `stock.cantidad` ni `lote_items.cantidad_restante` al reservar.
- Al cobrar, consumir exactamente las capas reservadas y generar `detalle_venta_lotes`.
- Al rechazar, cancelar o vencer, marcar las reservas como liberadas.
- Una reserva vencida deja de reducir disponibilidad aunque la limpieza fisica del estado se ejecute de forma diferida.
- Entradas, ventas directas, ajustes, conteos y transferencias deben considerar ambas clases de reserva.

### Tabla propuesta

Crear `pos_session_reservas`:

- `id` UUID.
- `session_id` FK a `pos_sessions`.
- `session_item_id` FK a `pos_session_items`.
- `lote_item_id` FK a `lote_items`.
- `cantidad_reservada` numeric con la misma precision de inventario.
- `costo_unitario_snapshot` numeric.
- `estado`: `reservada`, `consumida`, `liberada` o `vencida`.
- `expira_en` timestamp con zona horaria.
- timestamps de creacion y actualizacion.

Indices minimos:

- `(lote_item_id, estado)`.
- `(session_id, estado)`.
- `(expira_en, estado)`.

Los helpers centrales de reservas deben sumar reservas interadmin y reservas POS activas. No duplicar calculos de disponibilidad en cada modulo.

## Cambios de base de datos

Crear una migracion posterior al head vigente `i9c0d1e2f3a4` sin editar migraciones historicas.

### Extender `pos_sessions`

Campos propuestos:

- `codigo_cobro`: codigo corto; unico dentro del alcance definido para ordenes activas.
- `enviado_caja_en`.
- `expira_en`.
- `tomado_por_id`: FK a `usuarios`.
- `tomado_en`.
- `tomado_hasta`.
- `rechazado_por_id`: FK a `usuarios`.
- `rechazado_en`.
- `motivo_rechazo`.
- `venta_id`: FK nullable y unique a `ventas`, llenado al cobrar.

Indices propuestos:

- `(sucursal_id, estado, enviado_caja_en)` para la cola.
- `(usuario_id, estado, enviado_caja_en)` para seguimiento del vendedor.
- `(codigo_cobro, estado)` para busqueda rapida.
- `(expira_en, estado)` para vencimientos.

### Extender `ventas`

Agregar:

- `cobrado_por_id`: FK a `usuarios`.
- indice por `cobrado_por_id` y `creado_en`.

Compatibilidad historica:

- conservar `ventas.usuario_id` como vendedor;
- para ventas existentes, completar `cobrado_por_id` con el usuario propietario de `sesion_caja_id` cuando exista;
- usar `ventas.usuario_id` como fallback para registros antiguos sin sesion;
- no modificar `sesion_caja_id`, totales, pagos, detalles ni fechas historicas.

### Datos de permisos

La migracion o un seed idempotente debe:

- crear los tres permisos nuevos;
- concederlos a `admin` y `superadmin`;
- retirar los permisos de caja unicamente al rol base exacto `vendedor`;
- conceder `ventas_enviar_caja` al rol base `vendedor`;
- crear o actualizar `vendedor_cajero` si se adopta como rol base;
- no cambiar roles personalizados ni usuarios de otros roles.

El rol `admin` es inmutable en la API actual, por lo que no basta con agregar codigos a `ROLES_BASE`: la migracion/seed debe conceder efectivamente los permisos a administradores ya existentes.

## Refactor de la creacion de ventas

Actualmente `crear_venta` busca una caja abierta del mismo `usuario_id` que queda registrado como vendedor. Debe separar parametros:

- `vendedor_id`: autor comercial y valor de `ventas.usuario_id`.
- `cajero_id`: usuario que confirma el pago y valor de `ventas.cobrado_por_id`.
- `sesion_caja_id`: sesion abierta del cajero.
- `actor_comercial`: usuario cuyos permisos se usaron al validar precios y descuentos.

Reglas:

- Venta directa: `vendedor_id == cajero_id`.
- Orden de cobro: `vendedor_id` sale de `pos_sessions.usuario_id`; `cajero_id` es el usuario autenticado.
- La caja debe estar abierta, pertenecer al cajero y corresponder a la misma sucursal de la orden.
- El almacen debe pertenecer a la sucursal y a la cuenta de la orden.
- El total de pagos debe coincidir con el total congelado.
- El commit debe incluir en una sola transaccion: bloqueo de la orden, validaciones, pagos, venta, consumo FIFO, detalle de lotes, cambio de estado y enlace `venta_id`.

No permitir que el endpoint historico `POST /ventas` o el checkout actual sigan cobrando con solo el permiso `ventas`. Deben exigir `caja_cobrar`, ademas de la caja abierta.

## API propuesta

Mantener las rutas actuales del POS para carritos abiertos y ventas directas autorizadas. Agregar rutas especificas:

### Vendedor

- `POST /sales/pos-session/{id}/enviar-caja`
  - exige `ventas` + `ventas_enviar_caja`;
  - valida version;
  - valida y congela datos comerciales;
  - crea reservas FIFO;
  - asigna codigo y vencimiento;
  - cambia a `pendiente_cobro`.

- `GET /sales/ordenes-cobro/mias`
  - lista notas recientes del vendedor;
  - nunca expone informacion de otro tenant o sucursal no autorizada.

- `POST /sales/ordenes-cobro/{id}/cancelar`
  - vendedor propietario puede cancelar si sigue pendiente y no esta tomada;
  - admin puede cancelar dentro de su cuenta;
  - libera reservas.

### Cajero

- `GET /sales/cajero/pendientes?sucursal_id=...`
  - exige `cajero` + `caja_cobrar`;
  - requiere sesion propia abierta en esa sucursal;
  - devuelve solo notas de la misma cuenta y sucursal.

- `GET /sales/cajero/ordenes/{id}`
  - detalle congelado y datos necesarios para cobrar;
  - no expone costos internos.

- `POST /sales/cajero/ordenes/{id}/tomar`
  - crea una toma temporal para el cajero actual;
  - devuelve `409` si otro cajero mantiene una toma vigente.

- `POST /sales/cajero/ordenes/{id}/liberar`
  - libera la toma sin cancelar la nota.

- `POST /sales/cajero/ordenes/{id}/cobrar`
  - recibe version y pagos;
  - usa bloqueo `FOR UPDATE`;
  - consume reservas y crea la venta atomicamente;
  - reintentos de la misma operacion no pueden duplicar la venta.

- `POST /sales/cajero/ordenes/{id}/rechazar`
  - motivo obligatorio;
  - libera reservas;
  - notifica al vendedor.

- `GET /sales/cajero/cobradas?sucursal_id=...`
  - historial paginado del turno actual del cajero.

### Respuestas y errores estables

- `409 ORDEN_YA_TOMADA`.
- `409 ORDEN_YA_COBRADA`.
- `409 ORDEN_VENCIDA`.
- `409 STOCK_RESERVA_INSUFICIENTE`.
- `409 VERSION_DESACTUALIZADA`.
- `400 CAJA_NO_ABIERTA`.
- `403 CAJERO_NO_AUTORIZADO`.
- `403 SUCURSAL_NO_AUTORIZADA`.

Incluir un `code` estable ademas del mensaje legible para que Angular no dependa de comparar textos.

## Concurrencia e idempotencia

Casos obligatorios:

1. Dos vendedores intentan reservar la ultima unidad: bloquear capas FIFO y permitir solo una reserva.
2. Dos cajeros intentan tomar la misma nota: solo una toma vigente.
3. Dos solicitudes de cobro llegan simultaneamente: bloquear `pos_sessions` y crear una sola venta.
4. El navegador reintenta despues de un timeout: devolver la venta ya creada, no cobrar otra vez.
5. La reserva vence mientras el cajero tiene la pantalla abierta: impedir el cobro y mostrar estado vencido.
6. Una transferencia interadmin y una orden de cobro compiten por el mismo lote: ambas usan el mismo calculo consolidado de reservas.

Usar constraints e indices de base de datos ademas de validaciones de aplicacion. El frontend nunca es la barrera de seguridad.

## Pagina nueva `Cobros`

Rutas sugeridas:

- `/admin/cobros`.
- `/vendedor/cobros` para un vendedor-cajero.

Guard y navegacion:

- requiere permiso de pagina `cajero`;
- el menu aparece solo con `AuthService.canPage('cajero')`;
- las acciones usan `canModuleAction('cajero', 'caja_cobrar')` o el patron central equivalente;
- no usar nombre de rol ni permisos crudos en el componente.

### Distribucion de la pagina

1. Encabezado con sucursal y estado de la caja propia.
2. Alerta y acceso a abrir caja si no existe sesion activa.
3. Busqueda por codigo, numero temporal, vendedor o cliente.
4. Cola de pendientes ordenada por antiguedad.
5. Panel de detalle con productos, cantidades, precios, descuento y total congelado.
6. Formulario de pagos multiples, referencia, efectivo recibido y cambio.
7. Acciones `Cobrar`, `Devolver al vendedor` y `Liberar`.
8. Historial de cobros del turno actual.

El cajero no debe poder:

- agregar o retirar productos;
- cambiar cantidad, presentacion, precio o descuento;
- mover la orden a otra sucursal o almacen;
- cobrar sin caja abierta;
- cobrar una orden de otro tenant o sucursal.

## Cambios en el POS del vendedor

Para vendedor normal:

- ocultar el menu `Caja / Arqueo`;
- reemplazar `Cobrar` por `Enviar a caja`;
- no mostrar el formulario definitivo de medios de pago;
- mostrar confirmacion con codigo de cobro, total y tiempo de reserva;
- permitir ver estado de sus notas recientes;
- recibir actualizacion en vivo cuando se cobre, rechace, cancele o venza;
- iniciar un carrito nuevo inmediatamente despues de enviar.

Para administrador o vendedor-cajero:

- mantener `Cobrar ahora` para venta directa;
- ofrecer tambien `Enviar a caja` si necesita transferir el cobro a otra persona;
- cada accion debe indicar claramente quien manejara el dinero.

No condicionar la preparacion del carrito a tener una caja abierta. Solo las acciones que reciben o devuelven dinero requieren caja.

## WebSocket y sincronizacion

Eventos propuestos:

- `orden_cobro_enviada`.
- `orden_cobro_tomada`.
- `orden_cobro_liberada`.
- `orden_cobro_cobrada`.
- `orden_cobro_rechazada`.
- `orden_cobro_cancelada`.
- `orden_cobro_vencida`.

Reglas:

- emitir despues del commit;
- usar `broadcast_cuenta` o `send_to_user`, no un broadcast global con datos sensibles;
- incluir `sucursal_id` para filtrar la cola;
- notificar directamente al vendedor propietario;
- la API sigue siendo la fuente de verdad: el evento provoca recarga, no reemplaza la validacion backend;
- limpiar suscripciones en `ngOnDestroy`.

## Caja, arqueo y reportes

### Arqueo

- Las ventas se suman por `sesion_caja_id`, por lo que todo cobro centralizado cae en la caja del cajero.
- Los pagos en efectivo afectan efectivo esperado.
- QR, transferencia y tarjeta permanecen separados como hoy.
- Las notas pendientes no aparecen en ingresos ni ventas.

### Reportes comerciales

- Ventas por vendedor continúan usando `ventas.usuario_id`.
- Agregar filtros o columnas por `cobrado_por_id` donde sea relevante.
- Reporte Z y detalle de caja muestran vendedor y cajero cuando son distintos.
- Ticket/nota puede imprimir ambos nombres.
- Dashboard no debe contar ordenes pendientes como ventas.

### Anulaciones, devoluciones, correcciones e intercambios

Primera version:

- la cola central procesa ventas normales;
- correcciones e intercambios continúan en su flujo autorizado actual;
- anulaciones y devoluciones mantienen permisos actuales, pero deben mostrar quien vendio y quien cobro;
- cualquier devolucion de efectivo se registra en una sesion abierta del usuario autorizado que efectivamente entrega el dinero, con auditoria hacia la venta y caja originales;
- nunca atribuir automaticamente una devolucion al vendedor si el cobro lo realizo otra persona.

Antes de liberar se deben ejecutar pruebas especificas sobre ventas centralizadas cuya caja original ya fue cerrada.

## Entrega del producto

En la primera version no se reintroducira el modulo legacy `delivery` ni se creara un modulo paralelo de preparados.

La autorizacion operativa de entrega sera:

- estado `cobrada` visible en el POS del vendedor;
- ticket o nota con codigo verificable;
- evento en vivo al vendedor.

Si posteriormente se requiere registrar quien entrego fisicamente cada producto, se diseñara como una fase separada con estado e historial propios. No mezclar ese alcance con el movimiento financiero inicial.

## Vencimientos y limpieza

- Guardar todos los timestamps en UTC y responderlos convertidos a `America/La_Paz` mediante helpers centrales.
- Considerar una reserva activa solo si su estado es `reservada` y `expira_en > ahora`.
- Las lecturas de cola y operaciones de inventario pueden normalizar registros vencidos de forma idempotente.
- No depender de un scheduler dentro de cada worker web.
- Si se agrega limpieza periodica, ejecutarla en un unico worker y mantener correcta la disponibilidad aun cuando dicho worker este detenido.

## Plan de implementacion por fases

### Fase 0: cierre de decisiones y pruebas base

- Confirmar 30 minutos como vencimiento inicial.
- Confirmar etiqueta visible `Cobros`.
- Capturar pruebas del flujo directo actual, caja, pagos multiples, anulacion y FIFO.
- Inventariar sesiones de vendedor abiertas en el entorno de despliegue.

### Fase 1: migracion, permisos y compatibilidad

- Crear migracion Alembic posterior a `i9c0d1e2f3a4`.
- Agregar campos, tabla de reservas, FKs, constraints e indices.
- Backfill de `ventas.cobrado_por_id`.
- Crear permisos y ajustar solo roles base.
- Actualizar modelos y schemas.
- Probar upgrade sobre copia de produccion y base limpia.

### Fase 2: reservas consolidadas

- Extender helpers de reservas para interadmin + POS.
- Implementar reserva FIFO, liberacion, vencimiento y consumo.
- Adaptar ventas, ajustes, conteos y transferencias para respetar el total reservado.
- Probar competencia entre operaciones.

### Fase 3: backend de ordenes de cobro

- Implementar enviar, listar, tomar, liberar, rechazar, cancelar y cobrar.
- Refactorizar creacion de venta para separar vendedor y cajero.
- Proteger checkout directo y `POST /ventas` con `caja_cobrar`.
- Emitir eventos tenant-safe despues de commit.
- Agregar auditoria de transiciones.

### Fase 4: frontend vendedor y cajero

- Adaptar POS segun permisos.
- Crear pagina `Cobros` y servicio Angular.
- Agregar rutas y menus admin/vendedor.
- Implementar pagos multiples y contador de efectivo reutilizando patrones existentes.
- Agregar estados en vivo, codigos de cobro e impresion.

### Fase 5: reportes y postventa

- Exponer vendedor/cajero en venta completa, tickets, historial y caja.
- Revisar Reporte Z, dashboard y exportaciones.
- Validar anulacion, devolucion, correccion e intercambio con cajas abiertas/cerradas.

### Fase 6: validacion integral y despliegue

- Ejecutar pruebas backend y frontend.
- Probar migracion en una restauracion de backup de produccion.
- Generar paquete de entrega y checksum.
- Desplegar al cierre de jornada con backup previo.
- Verificar migracion head, health, permisos, cajas, cola, stock, venta, impresion y reportes.

## Estrategia para sesiones abiertas al desplegar

El cambio de permisos no debe cerrar cajas automaticamente ni inventar montos de cierre.

Procedimiento:

1. Desplegar preferentemente despues del cierre diario.
2. Antes de actualizar, identificar y cerrar cajas abiertas de vendedores normales con arqueo real.
3. Ejecutar backup manual y copiarlo fuera del VPS.
4. Aplicar la actualizacion.
5. Si quedo una caja de vendedor abierta, el administrador la cierra desde el control de cajas; el vendedor ya no podra operar con ella.
6. Verificar que los vendedores normales no puedan abrir una nueva caja ni invocar endpoints de cobro directamente.

No borrar sesiones abiertas ni cambiar su estado mediante migracion automatica.

## Pruebas obligatorias

### Permisos y scope

- Vendedor normal puede enviar y no puede abrir/cerrar/cobrar.
- Vendedor-cajero puede abrir su caja y cobrar.
- Admin puede cobrar por defecto.
- Usuario de otra cuenta no ve ni cobra la orden.
- Cajero de otra sucursal no ve ni cobra la orden.
- Peticiones directas a endpoints protegidos reciben `403`.

### Flujo funcional

- Envio crea codigo, congela total y abre carrito nuevo.
- Cobro efectivo calcula cambio.
- Cobro QR/transferencia/tarjeta exige referencia segun reglas vigentes.
- Pago mixto suma exactamente el total.
- Rechazo/cancelacion/vencimiento libera stock.
- Cobro crea una sola venta, pagos y trazabilidad FIFO.
- Venta muestra vendedor y cajero correctos.

### Inventario

- Reserva reduce disponibilidad y no stock fisico.
- Venta directa no consume stock reservado por otra orden.
- Interadmin no consume reserva POS.
- Ajuste negativo y traslado respetan reserva POS.
- Cobro consume las capas reservadas.
- Liberacion restaura disponibilidad.

### Concurrencia

- Ultima unidad disputada por dos ordenes.
- Misma orden tomada por dos cajeros.
- Doble clic y reintento de cobro.
- Vencimiento simultaneo con cobro.
- Cierre de caja mientras existe una orden tomada.

### Compatibilidad

- Ventas historicas mantienen vendedor, caja, pagos y totales.
- Reporte Z historico no cambia.
- Venta directa autorizada continua funcionando.
- Anulacion y devolucion no alteran caja o vendedor incorrectos.
- Seed repetido es idempotente y no devuelve caja al rol vendedor.

### Validacion tecnica

Desde `backend_pos`:

```bash
python3 -m compileall app tests alembic
docker compose exec -T backend alembic heads
docker compose exec -T backend alembic current
docker compose exec -T backend python -m unittest discover -s tests -v
```

Desde `frontend_pos`:

```bash
yarn build
```

En la raiz:

```bash
git diff --check
```

## Criterios de aceptacion

La funcionalidad se considera lista cuando:

- ningun vendedor normal puede abrir caja o cobrar, ni siquiera llamando la API directamente;
- admin puede cobrar por defecto;
- el administrador puede autorizar un vendedor-cajero mediante permisos/rol;
- una nota enviada es inmutable, tenant-safe y reserva stock FIFO;
- dos cajeros no pueden duplicar un cobro;
- el arqueo refleja el dinero del cajero;
- reportes comerciales mantienen la venta atribuida al vendedor;
- cancelar, rechazar o vencer libera las reservas;
- ventas historicas permanecen intactas;
- migracion, tests, build y verificacion del VPS terminan correctamente.

## Fuera de alcance inicial

- Reintroducir `prepared_orders`, `delivery`, `whatsapp` o `calculator`.
- Registrar rutas de reparto o entregas a domicilio.
- Permitir al cajero editar el contenido comercial de la nota.
- Contabilizar preventas pendientes como ventas.
- Cerrar cajas automaticamente durante la migracion.
- Borrar o reescribir ventas historicas.

## Riesgos principales y mitigacion

| Riesgo | Mitigacion |
|---|---|
| Cobro duplicado | bloqueo de fila, version, constraint y respuesta idempotente |
| Sobreventa | reserva FIFO atomica al enviar |
| Fuga entre tenants | scope backend por cuenta, sucursal y almacen |
| Dinero atribuido al vendedor | `cobrado_por_id` + `sesion_caja_id` del cajero |
| Venta atribuida al cajero | conservar `ventas.usuario_id` como vendedor |
| Reserva abandonada | vencimiento efectivo independiente del scheduler |
| Admin-cajero altera precio | datos comerciales congelados y privilegios evaluados al enviar |
| Vendedor llama API antigua | exigir `caja_cobrar` en todo endpoint que confirme dinero |
| Despliegue deja cajas abiertas | cierre operativo previo y control administrativo posterior |
| Regresion de postventa | pruebas de anulacion, devolucion, correccion e intercambio |
