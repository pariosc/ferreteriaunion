# Correcciones aplicadas (sesión 2026-08-23) — guía para replicar en otro proyecto

Este documento resume bugs reales encontrados y corregidos en `saavedracolors` (backend FastAPI/SQLAlchemy/PostgreSQL + frontend Angular/Material). Está escrito para que sea fácil detectar y arreglar los mismos problemas en otro proyecto parecido: cada sección tiene **síntoma**, **causa raíz**, **cómo detectarlo** y **cómo arreglarlo**.

---

## 1. Corrección/Intercambio de venta anulaba ANTES de terminar

**Síntoma:** el botón "Corregir venta" (o cualquier flujo de "editar y volver a cobrar") anulaba o creaba la devolución de la venta original **antes** de que el usuario terminara de armar el nuevo carrito. Si el usuario cancelaba, cerraba la pestaña, o la sesión de caja se cerraba en el medio, quedaba la venta original anulada **sin** una venta de reemplazo — pérdida de datos / descuadre de caja.

**Causa raíz:** el flujo hacía dos llamadas HTTP separadas y no atómicas: (1) anular/crear-devolución, (2) navegar a la pantalla de venta y, más tarde, crear la venta nueva. Cualquier interrupción entre (1) y (2) dejaba el sistema en un estado a medias.

**Cómo detectarlo en otro proyecto:**
- Buscar el handler del botón "Corregir"/"Editar venta" en el frontend. Si llama a un endpoint de anular/anular-y-devolver **inmediatamente** al hacer click (antes de que el usuario edite algo), tiene este bug.
- Buscar en el backend si existe un endpoint que combine "anular venta original + crear venta nueva" en una sola transacción. Si no existe, el bug está presente.

**Cómo arreglarlo:**
1. Backend: en las funciones de creación (`crear_venta`, `crear_devolucion` o equivalentes) agregar un parámetro `commit: bool = True`. Cuando es `False`, la función hace todo el trabajo (inserts, validaciones, ajuste de stock) pero **no** hace `db.commit()` ni `db.rollback()` — deja el manejo de la transacción al llamador.
2. Crear un endpoint nuevo que orqueste ambos pasos en una sola transacción:
   ```python
   @router.post("/correcciones/finalizar")
   def finalizar_correccion(data, db, current_user):
       try:
           _anular_venta_en_transaccion(db, venta_original, motivo, usuario_id)  # no hace commit
           venta_nueva = crud.crear_venta(db, data.venta, usuario_id, commit=False)
           db.commit()          # ← todo o nada
           db.refresh(venta_original); db.refresh(venta_nueva)
       except Exception:
           db.rollback()        # si algo falla (ej. stock insuficiente), NADA queda aplicado
           raise
       return {...}
   ```
   Mismo patrón para "intercambio" (devolución + venta nueva).
3. Frontend: el botón "Corregir"/"Cambiar por productos" ya **no** llama a anular/devolver. Solo guarda los datos pendientes (venta original, motivo, etc.) en `sessionStorage` y navega a la pantalla de venta/carrito.
4. La pantalla de venta, al leer esos datos pendientes, guarda un estado en memoria (`correccionActual`/`intercambioActual`) y cuando el usuario **efectivamente cobra**, llama al endpoint atómico del paso 2 en vez del endpoint normal de crear venta.
5. Bloquear la anulación si la sesión de caja de la venta original ya está cerrada (mostrar mensaje: "usar Devolución en su lugar").

**Cómo verificar que quedó bien (sin navegador):** loguearse por API, crear una venta de prueba, llamar al endpoint de corrección con una cantidad de producto imposible (stock insuficiente) para forzar un error 400, y confirmar por SQL directo que la venta original **no** quedó anulada y el stock **no** se movió. Después repetir con datos válidos y confirmar que sí se aplican ambos cambios juntos.

---

## 2. Endpoint de detalle de venta no devolvía el campo `anulada`

**Síntoma:** una venta ya anulada se seguía mostrando como "activa" en la vista de detalle, al reimprimir el ticket (no aparecía el sello "ANULADA"), y en el modal de revisión de solicitudes. El botón "Anular" volvía a aparecer disponible (aunque el backend lo rechazaba al hacer click).

**Causa raíz:** el endpoint de detalle (`GET /ventas/{id}`) arma la respuesta así:
```python
result = {**schemas.Venta.model_validate(venta).model_dump(), ...}
```
pero el schema Pydantic `Venta` (usado también por `VentaConDetalles`) **no declaraba** los campos `anulada`, `anulada_motivo`, `anulada_en` — aunque el modelo ORM sí los tiene. `model_dump()` solo serializa lo que el schema declara, así que esos campos se perdían silenciosamente, sin error visible.

**Cómo detectarlo en otro proyecto:**
- Buscar el schema de respuesta usado por el endpoint de detalle de una entidad que tiene soft-delete/anulación (`anulada`, `activo`, `eliminado`, etc.).
- Comparar los campos del modelo ORM contra los campos declarados en el schema Pydantic/DTO. Cualquier campo booleano de estado que exista en el modelo pero no en el schema de respuesta es candidato a este mismo bug.
- Probar en caliente: `curl` al endpoint de detalle de un registro que sabés que está anulado/inactivo, y revisar si el campo aparece en el JSON.

**Cómo arreglarlo:** agregar los campos faltantes al schema base:
```python
class Venta(VentaBase):
    ...
    anulada: bool = False
    anulada_en: Optional[datetime] = None
    anulada_motivo: Optional[str] = None
```
**Lección general:** cuando se agrega un campo de estado nuevo a un modelo, revisar **todos** los schemas/DTOs que envuelven esa entidad, no solo el que se está tocando activamente.

---

## 3. Carrito/estado pendiente que se "perdía" al navegar (race condition determinista)

**Síntoma:** después de arreglar el punto 1, el flujo de "Corregir"/"Intercambio" navegaba a la pantalla de venta pero **nunca** precargaba los productos ni activaba el modo especial — como si los datos guardados en `sessionStorage` nunca hubieran existido.

**Causa raíz:** el `ngAfterViewInit` (o equivalente hook de montaje) de la pantalla de venta hacía:
```ts
this.loadData();      // async: dispara llamadas HTTP
this.resetVenta();    // sync: borra sessionStorage['corregir_venta'] etc.
```
`loadData()` es asíncrono — su callback (que lee `sessionStorage` para precargar el carrito) solo se ejecuta **después** de que la pila síncrona actual termine, es decir, después de `resetVenta()`. Como JS es de un solo hilo, esto **no es intermitente**: `resetVenta()` siempre borra las claves antes de que el código que las necesita llegue a leerlas, sin importar el orden en que se escriban las dos líneas (mientras ambas sean síncronas dentro del mismo hook).

**Cómo detectarlo en otro proyecto:**
- Buscar cualquier hook de ciclo de vida (`ngOnInit`, `ngAfterViewInit`, `componentDidMount`, etc.) que llame a una función "resetear todo" (que borre `sessionStorage`/`localStorage`) en la misma ejecución síncrona en la que también dispara una carga asíncrona cuyo callback depende de leer esas mismas claves.
- Buscar si existe un patrón "correcto" en otra parte del mismo archivo (por ejemplo, un listener de cambio de contexto) donde el reset se hace **antes** de la carga — eso confirma cuál es el orden correcto, y que el bug es una inconsistencia, no el diseño intencional.

**Cómo arreglarlo:** en este caso la solución correcta fue simplemente **eliminar** la llamada a `resetVenta()` en el montaje inicial — una instancia recién creada del componente ya arranca "limpia" por los valores por defecto de sus campos, así que ese reset era puramente redundante y el único efecto real que tenía era destruir el estado pendiente antes de poder usarlo. (Si tu caso sí necesita el reset, la regla es: nunca resetear estado del que depende una carga asíncrona *en la misma pasada síncrona* que dispara esa carga — resetear antes de iniciar la carga, no "en paralelo" con ella.)

---

## 4. Panel/banner que le come el espacio a una lista scrolleable

**Síntoma:** al activar un modo especial (banner de "modo intercambio"), el panel ocupaba tanto espacio vertical que la lista de productos del carrito (la parte que sí necesita scroll) quedaba casi sin espacio visible.

**Causa raíz:** el layout tenía un header fijo (no scrolleable) + un body con `flex: 1; min-height: 0; overflow-y: auto`. Cualquier contenido variable agregado al header (banner condicional con `*ngIf`) resta espacio directamente al body scrolleable, porque el header no tiene límite de altura propio.

**Cómo detectarlo:** buscar contenedores con el patrón `flex:1; min-height:0; overflow-y:auto` (la "única zona scrolleable") y revisar qué hay en su hermano no-scrolleable (el header): si tiene banners condicionales con grids de información, párrafos de ayuda, etc., es candidato a este problema, especialmente si esa misma información ya se muestra en otro lado (footer, por ejemplo).

**Cómo arreglarlo:**
1. Reducir el banner a un resumen de una sola línea (ícono + dato clave + botón de cerrar).
2. Sacar del banner cualquier información duplicada que ya se muestre en otro lugar visible (footer, header de otra sección), y mover el texto instructivo largo a un `matTooltip` o similar en vez de un párrafo fijo.

---

## 5. Múltiples sistemas de alerta/toast conviviendo en la misma app

**Síntoma:** las notificaciones ("Venta registrada", "Error al...") se veían distintas según la pantalla — a veces una barra gris de Material en una esquina, a veces una píldora oscura con ícono centrada abajo, a veces la misma píldora pero en otra esquina con otro radio de borde.

**Causa raíz:** cada página había implementado su propio mecanismo de notificación en algún momento (algunas usando `MatSnackBar` de Angular Material directamente, dos páginas con un `<div class="toast">` propio y estilos CSS casi-pero-no-idénticos entre sí). Ningún archivo compartía una única fuente de verdad. Incluso había una inyección de `MatSnackBar` completamente muerta (importada pero nunca usada) en un archivo que ya tenía su propio toast custom.

**Cómo detectarlo en otro proyecto:**
```bash
# Buscar todos los mecanismos de alerta/toast/snackbar del proyecto
grep -rl "MatSnackBar\|class=\"toast\"\|showToast\|mostrarToast" src/app --include="*.ts" --include="*.html"
```
Si aparece más de un patrón (ej. `MatSnackBar` en la mayoría de archivos + un `<div class="toast">` custom en 1-2 archivos), hay fragmentación.

**Cómo arreglarlo:**
1. Elegir **un solo** estilo/mecanismo canónico (idealmente el mejor visualmente, no necesariamente el más usado).
2. Crear un servicio único (`ToastService`, con signals/observables de `visible`/`mensaje`/`icono` y un método `show(msg, icon)`).
3. Crear un componente único (`ToastComponent`) que lea ese servicio y se monte **una sola vez**, en el componente raíz de la app (ej. `app.html`), no por página.
4. Migrar cada página:
   - Si la página ya tenía un método wrapper propio (`toast(msg, tipo)`, `mostrarToast(msg, icon)`), **solo hay que cambiar el cuerpo de ese método** para que llame al servicio compartido — no hace falta tocar cada sitio donde se llama `this.toast(...)`. Esto reduce mucho el diff.
   - Si la página llamaba a `snackBar.open(...)` inline en varios lugares sin wrapper, reemplazar cada llamada por el servicio compartido (si el patrón de argumentos es uniforme en todo el proyecto, esto se puede scriptear con una regla de reemplazo de texto, verificando antes que la cantidad de "aperturas" coincide con la cantidad de "colas" del patrón para no romper nada).
5. Borrar imports/inyecciones muertas de `MatSnackBar`/`MatSnackBarModule`, y cualquier CSS (`.snack-error`, `.snack-success`, etc.) que dependiera del viejo mecanismo.
6. Verificar al final: `grep -r "MatSnackBar\|snackBar" src/app` no debería devolver nada.

---

## 6. Checkbox "Recordar" (remember me) del login no hacía nada

**Síntoma:** tildar "Recordar" en el login no guardaba absolutamente nada; el usuario tenía que volver a escribir su usuario cada vez.

**Causa raíz:** el checkbox en el HTML no tenía **ningún** binding de estado (`[(ngModel)]`, `formControlName`, nada) — visualmente se podía tildar, pero no estaba conectado a ninguna variable del componente. Pista reveladora: en el `logout()` del servicio de autenticación había un `localStorage.removeItem('username')` **sin que ningún otro lugar del código hiciera el `setItem` correspondiente** — resto de una funcionalidad a medio implementar.

**Cómo detectarlo en otro proyecto:**
- Revisar el HTML del login: buscar el checkbox/toggle de "recordar" y confirmar que tiene un binding real.
- Buscar en el servicio de auth referencias sueltas a `localStorage.getItem/removeItem('username')` (o `remember_user`, etc.) que no tengan un `setItem` correspondiente en ningún archivo — eso es la huella de una función a medio hacer.
```bash
grep -rn "localStorage.\(setItem\|getItem\|removeItem\)('username'" src/app
```

**Cómo arreglarlo:**
1. Agregar un campo `recordar` al componente de login, bindeado al checkbox: `[(ngModel)]="recordar"`.
2. En el constructor/`ngOnInit`, precargar: si existe `localStorage.getItem('username')`, poner ese valor en el campo usuario y marcar `recordar = true`.
3. Al loguear con éxito: si `recordar` está tildado, `localStorage.setItem('username', usuario)`; si no, `localStorage.removeItem('username')`.
4. **Importante:** si el `logout()` general borra esa misma clave, quitar esa línea — borrar el usuario recordado en cada logout anula el propósito de la función (especialmente en un POS donde varios usuarios entran/salen del mismo equipo en el día).

---

## Checklist rápido para aplicar todo esto en el otro proyecto

- [ ] ¿El botón de "corregir/editar y recobrar" venta anula/crea devolución **antes** de terminar de editar? → Sección 1.
- [ ] ¿El endpoint de detalle de una entidad con anulación/soft-delete devuelve el campo de estado? (`curl` + revisar JSON) → Sección 2.
- [ ] ¿Algún hook de montaje resetea estado en la misma pasada síncrona en la que dispara una carga async que depende de ese estado? → Sección 3.
- [ ] ¿Algún banner condicional en una zona no-scrolleable le come espacio a una lista? → Sección 4.
- [ ] `grep -rl "MatSnackBar\|class=\"toast\"" src/app` — ¿hay más de un mecanismo de alerta? → Sección 5.
- [ ] ¿El checkbox "Recordar" del login tiene binding real y de verdad persiste algo? → Sección 6.
