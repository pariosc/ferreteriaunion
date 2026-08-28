# INFORME FINAL — FASE 7: POSVENTA (REVERSIÓN, CORRECCIÓN Y DEVOLUCIÓN)

- **Proyecto**: Ferretería Unión
- **Fecha**: 2026-08-16
- **Estado**: Completado (backend + frontend + tests Docker + build + smoke)

---

## 1. Control de versiones y auditoría

1. **Repositorio**: `ferreteriaunion` (git). Cambios NO pusheados (pendiente autorización explícita).
2. **Rama de trabajo**: la actual del repo local (`git status` limpio salvo archivos de la fase).
3. **Última revisión disponible**: diffs revisados con `git diff --check` (0 trailing whitespace tras corrección de `router.py:1078`).
4. **Política de ramas**: sin ramas adicionales creadas durante la fase; cambios directos sobre el repo.
5. **Artefacto de auditoría**: `LogAuditoria` global en `app/core/audit.py` registra operaciones sensibles (anulación/reversión/corrección/devolución) con usuario, sucursal y acción.

## 2. Migración y esquema de datos

6. **Migración Alembic**: `backend_pos/alembic/versions/s1a2b3c4d5e6_post_sale_reversals_returns.py`.
7. **Head único**: `s1a2b3c4d5e6`; `down_revision = "r1a2b3c4d5e6"` (cadena no rota). Verificado con `alembic heads`.
8. **Aplicada**: ejecutada sobre la DB Docker; columnas/tablas presentes.
9. **Tablas nuevas**:
   - `venta_reversiones` (ID UUID, venta_id UNIQUE, tipo, estado, motivo, numero_operacion, venta_corregida_id FK→ventas, creado_en, usuario_id).
   - `venta_reversion_lotes` (reversion_id FK, lote_item_id FK, detalle_venta_id FK, cantidad, costo_unitario_snapshot, cantidad_restante_snapshot).
   - `devolucion_lotes` (devolucion_id FK, detalle_devolucion_id FK NOT NULL, lote_item_id FK, cantidad, costo_unitario_snapshot, cantidad_restante_snapshot, creado_en).
10. **Columnas nuevas**: `ventas.venta_original_id` (FK→ventas, nullable) y `detalle_devoluciones.condicion` (varchar, default `'bueno'`, CHECK en bueno|danado).
11. **Índices**: `ix_venta_reversiones_venta_id` (UNIQUE), `ix_venta_reversiones_creado_en`, `ix_venta_reversiones_usuario_id`, `ix_venta_reversion_lotes_*`, `ix_devolucion_lotes_*`.
12. **Sufijos de numeración**: `REV-{n}` (secuencia `venta_reversion_numero_seq`), `DEV-{n}` (reutiliza contador de devoluciones).

## 3. Modelo y relaciones

13. **Modelos nuevos** (`app/modules/sales/models.py`): `VentaReversion`, `VentaReversionLote`, `DevolucionLote`.
14. **Relaciones corregidas**: `Venta.reversion` con `foreign_keys="VentaReversion.venta_id"` (evita ambigüedad de mapper por `venta_corregida_id`).
15. **`Venta`**: nueva columna `venta_original_id`; `venta_corregida`/`venta_corregida_id` expuestos vía relación de `VentaReversion`.
16. **`DetalleDevolucion.condicion`**: traza si el artículo devuelto está en condiciones vendibles (`bueno`) o no (`danado`).

## 4. Flujos y motor (backend)

17. **Reversión** (`crud.reversar_venta`): venta confirmada se revierte en vez de borrarse; `DetalleVentaLote` = fuente de verdad; restaura el MISMO `LoteItem` (prohibido lote sintético/promedio); guardrail `cantidad_restante <= cantidad_original`; `MovimientoStock` entrada con `ref_id = reversion.id`; marca `Venta.anulada = True` (compatibilidad histórica).
18. **Idempotencia/concurrencia**: UNIQUE en `venta_reversiones.venta_id` + `with_for_update` sobre la venta; doble anulación concurrente → 1 éxito + 1 rechazo (400).
19. **Política de caja** (solo EFECTIVO afecta caja):
    - Sesión de la venta **abierta** → sin egreso (exclusión del resumen logra el efecto −100; evita doble conteo).
    - Sesión **cerrada + efectivo** → `MovimientoCaja` egreso compensatorio en la sesión abierta actual del aprobador (misma sucursal); si no hay sesión abierta → 400. La sesión cerrada NO se reabre ni se altera.
    - **No efectivo** → sin egreso.
20. **Corrección** (`crud.corregir_venta`): atómica = `reversar_venta(commit=False, tipo='correccion')` + `crear_venta(commit=False, venta_original_id=...)` + vínculo `reversion.venta_corregida_id`. Requiere misma sucursal, caja abierta, `almacen_id` forzado al de la original; la venta corregida no es anulable/corregible directamente.
21. **Devolución** (`crud.crear_devolucion`): `with_for_update` sobre venta y `DetalleVenta` (límite = vendido − devuelto); `condicion` `bueno` restaura stock vendible, `danado` NO; criterio determinista DESC (capas más recientes primero) reabriendo el `LoteItem` original; `DevolucionLote` trazable (se crea `DetalleDevolucion` primero porque su FK es NOT NULL); fallback de lote de devolución solo si no hay trazabilidad.
22. **Anulación de devolución** (`crud.anular_devolucion`): re-consume los `DevolucionLote` cuando la condición es `buena` (stock neto consistente).

## 5. API

23. **`POST /sales/ventas/{id}/anular`**: reescrito sobre `reversar_venta` (tipo `anulacion`); pre-chequeo de caja cerrada+efectivo; devuelve `reversion_id` + `numero_operacion`.
24. **`POST /sales/ventas/{id}/corregir`** (nuevo): `CorregirVentaRequest{motivo, solicitud_id?, venta: VentaCreate}`; devuelve `reversion_id`, `venta_corregida_id`, `venta_corregida_numero_nota`.
25. **`GET /sales/ventas`** y **`GET /sales/ventas/{id}`**: exponen `reversion` (tipo, estado, numero_operacion, motivo, venta_corregida_numero_nota), `venta_original_id` y `es_venta_corregida`.
26. **Schemas**: `DetalleDevolucionCreate.condicion = "bueno"`; `CorregirVentaRequest`.
27. **Accesos**: `assert_venta_access` + permisos `ventas_anular`/`ventas_devolver` + `Solicitud` aprobada opcional; superadmin omite sucursal, admin restringido por cuenta.

## 6. Frontend

28. **Servicio** `ventas.service.ts`: nuevo `corregirVenta(venta_id, motivo, ventaPayload, solicitud_id?)` → `POST /corregir`.
29. **`historial-ventas`**: tabla muestra badges REV/CORR/ANUL/CORREG/DEV según `estadoVenta()`; acciones corregir/anular/devolver ocultas para revertidas/corregidas; detalle muestra badge de estado + motivo de reversión + venta corregida vinculada.
30. **Corrección**: `corregirVenta()` reconstruye el payload de la venta original (detalles idénticos) y ejecuta la corrección atómica del backend (motivo vía diálogo), sin abrir el POS; toasts con el número de la nueva nota.

## 7. Pruebas y calidad

31. **Tests Fase 7** (`tests/test_phase7_post_sale_reversals_docker.py`): setup FIFO 2 capas (costo 0.50/0.65), consumo de venta, reversión FIFO exacta (restaura mismo LoteItem, sin lote sintético, `cantidad_restante <= original`, MovimientoStock ref=reversion, UNIQUE), idempotencia/concurrencia, atomicidad (fallo forzado revierte stock/reversión/flag), devolución parcial/excesiva/costo, caja cerrada (egreso −10 en nueva sesión, original no borrado), no efectivo sin egreso, corrección (stock neto `stock_before_corr + 2`, corregida no anulable), tenancy (403), `tipo_reembolso` intercambio.
32. **Suite completa**: 43 tests OK en ~30s dentro del contenedor (no toca DB real; contenedores de QA por prefijo y limpieza al final). DB limpia tras la suite (0 reversiones, 0 devolucion_lotes, 0 datos QA).
33. **Build y smoke**: `yarn build` OK (warnings preexistentes en inventario); `docker compose build/up` backend+frontend; smoke `:4300` → 200, `:9000/docs` → 200.
34. **Backups**: `fase7_backup_20260816_005544.dump` (pre-fase) y `fase7_final_20260816_052510.dump` (post-fase).

---

## Notas y riesgos residuales

- No se implementaron pagos mixtos, transferencias interadministrador, 2FA ni SIN/facturación (fuera de alcance Fase 7).
- Compatibilidad preservada: dashboard y reporte Z siguen filtrando `anulada = FALSE`; `metodo_pago`, `Devolucion` y `Solicitud` legacy intactos.
- No se realizó push; el informe no se subió a ningún destino.
