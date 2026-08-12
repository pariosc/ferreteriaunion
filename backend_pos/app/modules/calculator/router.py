from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi import Query as FastQuery
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, text
from typing import Optional, List
from uuid import UUID, uuid4
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from app.modules.calculator import schemas as calc_schemas
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import (
    assert_almacen_access, get_allowed_almacen_ids, is_admin, require_user_sucursal,
    assert_sucursal_access
)
from app.core.timezone import local_day_to_utc_range as _local_day_to_utc_range, TZ, utc_now
from app.core.websocket_manager import manager
from app.modules.auth.models import Usuario
from app.modules.inventory.models import (
    Producto, Almacen, Stock, MovimientoStock, ConsumoBase,
    OperacionSecuencia, Sucursal, Categoria
)
from app.modules.sales.models import Venta, DetalleVenta

router = APIRouter(prefix="/calculator", tags=["Calculator"])

CONVERSION_A_LITROS = {
    "galon": Decimal("3.6"),
    "0.9l": Decimal("0.9"),
    "240ml": Decimal("0.240"),
}

UNIDAD_LABELS = {
    "galon": "galón(es)",
    "0.9l": "0.9 L (1/4 galón)",
    "240ml": "240 ml",
}


def _has_any_perm(user: Usuario, required: list[str]) -> bool:
    if user.rol and (user.rol.nombre or '').lower() == 'admin':
        return True
    perms = getattr(getattr(user, 'rol', None), 'permisos', None)
    if not perms:
        return False
    codes = {p.codigo for p in perms}
    return any(c in codes for c in required)


def _require_any_perm(user: Usuario, required: list[str], detail: str):
    if not _has_any_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _convertir_a_litros(cantidad: Decimal, unidad: str) -> Decimal:
    factor = CONVERSION_A_LITROS.get(unidad)
    if factor is None:
        raise HTTPException(status_code=400, detail=f"Unidad no soportada: {unidad}. Use: galon, 0.9l, 240ml")
    return cantidad * factor


def _cantidad_producto(cantidad_ingresada: Decimal, unidad_ingreso: str, equivalencia_litros: Decimal) -> Decimal:
    litros = _convertir_a_litros(cantidad_ingresada, unidad_ingreso)
    if equivalencia_litros <= 0:
        raise HTTPException(status_code=400, detail="El producto tiene equivalencia_litros inválida")
    return litros / equivalencia_litros


def _to_local_dt(utc_dt: datetime | None) -> datetime:
    if utc_dt is None:
        utc_dt = utc_now()
    if utc_dt.tzinfo is None:
        utc_dt = utc_dt.replace(tzinfo=timezone.utc)
    return utc_dt.astimezone(TZ)


@router.post("/consumo-maquina", response_model=calc_schemas.ConsumoBulkResponse)
def registrar_consumo_maquina(
    data: calc_schemas.ConsumoBaseCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["operaciones", "inventario", "calculadora"],
                      "No autorizado: calculadora")

    almacen = db.query(Almacen).filter(Almacen.id == data.almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_almacen_access(db, current_user, data.almacen_id)

    exitosos = 0
    fallidos = 0
    mensajes = []
    detalles_resp = []

    consumo_fecha = data.fecha or utc_now().astimezone(TZ).date()

    try:
        for item in data.items:
            producto = db.query(Producto).filter(Producto.id == item.producto_id).first()
            if not producto:
                mensajes.append(f"Producto {item.producto_id} no encontrado")
                fallidos += 1
                continue

            if not producto.esta_activo:
                mensajes.append(f"Producto '{producto.nombre}' está inactivo")
                fallidos += 1
                continue

            if not producto.controlar_stock:
                mensajes.append(f"'{producto.nombre}' es preparado/libre stock, no puede pasarse a máquina")
                fallidos += 1
                continue

            if not producto.categoria or producto.categoria.tipo_uso != "base":
                mensajes.append(f"'{producto.nombre}' debe pertenecer a una categoría de bases")
                fallidos += 1
                continue

            if item.unidad_ingreso not in CONVERSION_A_LITROS:
                mensajes.append(f"Unidad '{item.unidad_ingreso}' no válida para '{producto.nombre}'")
                fallidos += 1
                continue

            equivalencia = Decimal(str(producto.equivalencia_litros or 1))
            if equivalencia <= 0:
                mensajes.append(f"'{producto.nombre}' tiene equivalencia litros inválida")
                fallidos += 1
                continue

            try:
                cant = _cantidad_producto(item.cantidad_ingresada, item.unidad_ingreso, equivalencia)
            except HTTPException as exc:
                mensajes.append(f"'{producto.nombre}': {exc.detail}")
                fallidos += 1
                continue

            litros_consumo = _convertir_a_litros(item.cantidad_ingresada, item.unidad_ingreso)

            stock_reg = db.query(Stock).filter(
                Stock.producto_id == item.producto_id,
                Stock.almacen_id == data.almacen_id
            ).with_for_update().first()

            stock_actual = stock_reg.cantidad if stock_reg else Decimal("0")
            if stock_actual < cant:
                mensajes.append(
                    f"Stock insuficiente para '{producto.nombre}': "
                    f"disponible {float(stock_actual)}, requiere {float(cant)}"
                )
                fallidos += 1
                continue

            if stock_reg:
                stock_antes = stock_reg.cantidad
                stock_reg.cantidad -= cant
            else:
                stock_antes = Decimal("0")
                nuevo_stock = Stock(
                    producto_id=item.producto_id,
                    almacen_id=data.almacen_id,
                    cantidad=-cant
                )
                db.add(nuevo_stock)

            nota_mov = f"Paso a máquina: {item.cantidad_ingresada} {UNIDAD_LABELS.get(item.unidad_ingreso, item.unidad_ingreso)}"
            if data.nota:
                nota_mov += f" - {data.nota}"

            seq = db.connection().execute(
                text("SELECT COALESCE(MAX(CAST(SPLIT_PART(numero, '-', 2) AS INTEGER)), 0) + 1 "
                     "FROM operaciones_secuencia WHERE tipo = 'consumo_maquina'")
            ).fetchone()
            num_op = f"CMA-{seq[0]:05d}" if seq else f"CMA-{1:05d}"

            seq_operacion = OperacionSecuencia(
                operacion_id=uuid4(),
                tipo='consumo_maquina',
                numero=num_op
            )
            db.add(seq_operacion)
            operacion_id = seq_operacion.operacion_id

            mov = MovimientoStock(
                operacion_id=operacion_id,
                tipo='salida',
                producto_id=item.producto_id,
                almacen_id=data.almacen_id,
                cantidad=cant,
                stock_antes=stock_antes,
                stock_despues=stock_antes - cant,
                usuario_id=current_user.id,
                nota=nota_mov,
                numero_operacion=num_op,
            )
            db.add(mov)
            db.flush()

            consumo = ConsumoBase(
                producto_id=item.producto_id,
                almacen_id=data.almacen_id,
                usuario_id=current_user.id,
                movimiento_id=mov.id,
                cantidad=cant,
                unidad_ingreso=item.unidad_ingreso,
                cantidad_ingresada=item.cantidad_ingresada,
                equivalencia_litros=litros_consumo,
                nota=data.nota,
            )
            db.add(consumo)
            db.flush()

            detalles_resp.append(calc_schemas.ConsumoBaseResponse(
                id=consumo.id,
                producto_id=consumo.producto_id,
                producto_codigo=producto.codigo,
                producto_nombre=producto.nombre,
                almacen_id=consumo.almacen_id,
                almacen_nombre=almacen.nombre,
                usuario_nombre=current_user.nombre_completo or current_user.nombre_usuario,
                cantidad=float(cant),
                unidad_ingreso=consumo.unidad_ingreso,
                cantidad_ingresada=float(consumo.cantidad_ingresada),
                equivalencia_litros=float(consumo.equivalencia_litros),
                nota=consumo.nota,
                creado_en=_to_local_dt(consumo.creado_en),
                anulado=False,
            ))
            exitosos += 1

        db.commit()

        if exitosos > 0:
            background_tasks.add_task(
                manager.broadcast, "stock_actualizado",
                {"tipo": "consumo_maquina", "mensaje": f"{exitosos} bases pasadas a máquina"}
            )

        return calc_schemas.ConsumoBulkResponse(
            exitosos=exitosos,
            fallidos=fallidos,
            mensajes=mensajes,
            detalles=detalles_resp,
        )

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en transacción: {str(e)}")


@router.get("/consumo-maquina", response_model=List[calc_schemas.ConsumoBaseResponse])
def listar_consumos_maquina(
    almacen_id: Optional[UUID] = None,
    desde: Optional[date] = None,
    hasta: Optional[date] = None,
    incluir_anulados: bool = False,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["operaciones", "inventario", "calculadora"],
                      "No autorizado: calculadora")

    if is_admin(current_user):
        if almacen_id:
            assert_almacen_access(db, current_user, almacen_id)
        allowed_ids = None if not almacen_id else [almacen_id]
        if not almacen_id:
            allowed_ids = get_allowed_almacen_ids(db, current_user)
    else:
        if almacen_id:
            assert_almacen_access(db, current_user, almacen_id)
            allowed_ids = [almacen_id]
        else:
            allowed_ids = get_allowed_almacen_ids(db, current_user)

    q = db.query(ConsumoBase).options(
        joinedload(ConsumoBase.producto),
        joinedload(ConsumoBase.almacen),
    )

    if allowed_ids:
        q = q.filter(ConsumoBase.almacen_id.in_(allowed_ids))
    elif almacen_id:
        q = q.filter(ConsumoBase.almacen_id == almacen_id)

    if not incluir_anulados:
        q = q.filter(ConsumoBase.anulado == False)

    if desde:
        start_utc, _ = _local_day_to_utc_range(desde)
        q = q.filter(ConsumoBase.creado_en >= start_utc)
    if hasta:
        _, end_utc = _local_day_to_utc_range(hasta)
        q = q.filter(ConsumoBase.creado_en < end_utc)

    q = q.order_by(ConsumoBase.creado_en.desc()).limit(min(limit, 500))

    consumos = q.all()
    return [
        calc_schemas.ConsumoBaseResponse(
            id=c.id,
            producto_id=c.producto_id,
            producto_codigo=c.producto.codigo if c.producto else None,
            producto_nombre=c.producto.nombre if c.producto else None,
            almacen_id=c.almacen_id,
            almacen_nombre=c.almacen.nombre if c.almacen else None,
            usuario_nombre=None,
            cantidad=float(c.cantidad),
            unidad_ingreso=c.unidad_ingreso,
            cantidad_ingresada=float(c.cantidad_ingresada),
            equivalencia_litros=float(c.equivalencia_litros),
            nota=c.nota,
            creado_en=_to_local_dt(c.creado_en),
            anulado=c.anulado or False,
            anulado_motivo=c.anulado_motivo,
        )
        for c in consumos
    ]


@router.post("/consumo-maquina/{consumo_id}/anular", response_model=calc_schemas.ConsumoBaseResponse)
def anular_consumo_maquina(
    consumo_id: UUID,
    motivo: str = FastQuery(default="Anulación de consumo de máquina"),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["operaciones", "inventario", "calculadora"],
                      "No autorizado: calculadora")

    consumo = db.query(ConsumoBase).filter(ConsumoBase.id == consumo_id).first()
    if not consumo:
        raise HTTPException(status_code=404, detail="Consumo no encontrado")
    if consumo.anulado:
        raise HTTPException(status_code=400, detail="Este consumo ya está anulado")

    assert_almacen_access(db, current_user, consumo.almacen_id)

    if consumo.movimiento_id:
        movimiento = db.query(MovimientoStock).filter(
            MovimientoStock.id == consumo.movimiento_id
        ).first()
        if movimiento:
            if movimiento.anulado:
                raise HTTPException(status_code=400, detail="El movimiento de stock asociado ya está anulado")
            movimiento.anulado = True
            movimiento.anulado_en = utc_now()
            movimiento.anulado_por = current_user.id
            movimiento.anulado_motivo = motivo

            stock_reg = db.query(Stock).filter(
                Stock.producto_id == consumo.producto_id,
                Stock.almacen_id == consumo.almacen_id
            ).first()
            if stock_reg:
                stock_reg.cantidad += consumo.cantidad

    consumo.anulado = True
    consumo.anulado_en = utc_now()
    consumo.anulado_por = current_user.id
    consumo.anulado_motivo = motivo

    db.commit()

    return calc_schemas.ConsumoBaseResponse(
        id=consumo.id,
        producto_id=consumo.producto_id,
        producto_codigo=None,
        producto_nombre=None,
        almacen_id=consumo.almacen_id,
        almacen_nombre=None,
        usuario_nombre=current_user.nombre_completo or current_user.nombre_usuario,
        cantidad=float(consumo.cantidad),
        unidad_ingreso=consumo.unidad_ingreso,
        cantidad_ingresada=float(consumo.cantidad_ingresada),
        equivalencia_litros=float(consumo.equivalencia_litros),
        nota=consumo.nota,
        creado_en=_to_local_dt(consumo.creado_en),
        anulado=True,
        anulado_motivo=motivo,
    )


@router.get("/cuadre", response_model=calc_schemas.CuadreResponse)
def obtener_cuadre(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    categoria_ids: Optional[List[UUID]] = FastQuery(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["operaciones", "inventario", "calculadora", "reportes"],
                      "No autorizado: calculadora")

    if desde > hasta:
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")

    if not isinstance(categoria_ids, list):
        categoria_ids = []

    if is_admin(current_user):
        if almacen_id:
            assert_almacen_access(db, current_user, almacen_id)
        resolved_sucursal = sucursal_id
        resolved_almacen = almacen_id
    else:
        if almacen_id:
            assert_almacen_access(db, current_user, almacen_id)
            resolved_almacen = almacen_id
            resolved_sucursal = None
        elif sucursal_id:
            assert_sucursal_access(current_user, sucursal_id)
            resolved_sucursal = sucursal_id
            resolved_almacen = None
        else:
            resolved_sucursal = require_user_sucursal(current_user)
            resolved_almacen = None

    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    def _scope_almacen(q, AlmacenAlias, col_almacen):
        if resolved_almacen:
            return q.filter(col_almacen == resolved_almacen)
        if resolved_sucursal:
            return q.join(AlmacenAlias, col_almacen == AlmacenAlias.id).filter(
                AlmacenAlias.sucursal_id == resolved_sucursal
            )
        return q

    # Preparados vendidos (litros) — POS ya envía en litros, no multiplicar por equivalencia_litros
    q_prep = (
        db.query(func.coalesce(func.sum(DetalleVenta.cantidad), 0))
        .select_from(DetalleVenta)
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .join(Producto, DetalleVenta.producto_id == Producto.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
        .filter(Producto.controlar_stock == False)
    )
    q_prep = _scope_almacen(q_prep, Almacen, Venta.almacen_id)
    preparados_litros = float(q_prep.scalar() or 0)

    # Consumo bases (litros pasados a máquina)
    q_cons = (
        db.query(func.coalesce(func.sum(ConsumoBase.equivalencia_litros), 0))
        .select_from(ConsumoBase)
        .join(Producto, ConsumoBase.producto_id == Producto.id)
        .join(Categoria, Producto.categoria_id == Categoria.id)
        .filter(ConsumoBase.anulado == False)
        .filter(ConsumoBase.creado_en >= start_utc)
        .filter(ConsumoBase.creado_en < end_utc)
        .filter(Categoria.tipo_uso == "base")
    )
    q_cons = _scope_almacen(q_cons, Almacen, ConsumoBase.almacen_id)
    if categoria_ids:
        q_cons = q_cons.filter(Producto.categoria_id.in_(categoria_ids))
    consumo_litros = float(q_cons.scalar() or 0)

    diferencia = round(preparados_litros - consumo_litros, 3)
    cobertura = round((consumo_litros / preparados_litros * 100), 1) if preparados_litros else 0.0

    # Stock bodega actual (bases con controlar_stock=True)
    q_stock_base = db.query(Stock).join(Producto, Stock.producto_id == Producto.id).join(
        Categoria, Producto.categoria_id == Categoria.id
    ).filter(
        Producto.controlar_stock == True,
        Producto.esta_activo == True,
        Categoria.tipo_uso == "base",
        Stock.cantidad > 0,
    )
    q_stock_base = _scope_almacen(q_stock_base, Almacen, Stock.almacen_id)
    if categoria_ids:
        q_stock_base = q_stock_base.filter(Producto.categoria_id.in_(categoria_ids))
    stock_rows = q_stock_base.all()

    stock_unidades_total = float(sum(r.cantidad for r in stock_rows) or 0)
    stock_litros_total = float(sum(
        float(r.cantidad) * float(r.producto.equivalencia_litros or 1)
        for r in stock_rows
    ) or 0)

    # Detalle por producto
    productos_stock = {}
    for sr in stock_rows:
        pid = sr.producto_id
        litros = float(sr.cantidad) * float(sr.producto.equivalencia_litros or 1)
        productos_stock[pid] = {
            "producto_id": pid,
            "producto_codigo": sr.producto.codigo,
            "producto_nombre": sr.producto.nombre,
            "stock_sistema": float(sr.cantidad),
            "stock_sistema_litros": litros,
        }

    # Pasado a máquina por producto en el período
    q_pasado = (
        db.query(
            ConsumoBase.producto_id,
            func.coalesce(func.sum(ConsumoBase.cantidad), 0).label("cantidad_total"),
            func.coalesce(func.sum(ConsumoBase.equivalencia_litros), 0).label("litros_total"),
        )
        .join(Producto, ConsumoBase.producto_id == Producto.id)
        .join(Categoria, Producto.categoria_id == Categoria.id)
        .filter(ConsumoBase.anulado == False)
        .filter(ConsumoBase.creado_en >= start_utc)
        .filter(ConsumoBase.creado_en < end_utc)
        .filter(Categoria.tipo_uso == "base")
    )
    q_pasado = _scope_almacen(q_pasado, Almacen, ConsumoBase.almacen_id)
    if categoria_ids:
        q_pasado = q_pasado.filter(Producto.categoria_id.in_(categoria_ids))
    pasado_rows = q_pasado.group_by(ConsumoBase.producto_id).all()

    for pr in pasado_rows:
        pid = pr.producto_id
        if pid in productos_stock:
            productos_stock[pid]["pasado_maquina"] = float(pr.cantidad_total)
            productos_stock[pid]["pasado_maquina_litros"] = float(pr.litros_total)

    productos_list = []
    for _, pdata in productos_stock.items():
        pdata.setdefault("pasado_maquina", 0.0)
        pdata.setdefault("pasado_maquina_litros", 0.0)
        productos_list.append(calc_schemas.CuadreProductoRow(**pdata))

    productos_list.sort(key=lambda x: x.stock_sistema_litros, reverse=True)

    # Serie diaria
    serie = []
    cur = desde
    while cur <= hasta:
        day_start, day_end = _local_day_to_utc_range(cur)

        prep_day = (
            db.query(func.coalesce(func.sum(DetalleVenta.cantidad), 0))
            .select_from(DetalleVenta)
            .join(Venta, DetalleVenta.venta_id == Venta.id)
            .join(Producto, DetalleVenta.producto_id == Producto.id)
            .filter(Venta.anulada == False)
            .filter(Venta.creado_en >= day_start)
            .filter(Venta.creado_en < day_end)
            .filter(Producto.controlar_stock == False)
        )
        prep_day = _scope_almacen(prep_day, Almacen, Venta.almacen_id)
        prep_l = float(prep_day.scalar() or 0)

        cons_day = (
            db.query(func.coalesce(func.sum(ConsumoBase.equivalencia_litros), 0))
            .join(Producto, ConsumoBase.producto_id == Producto.id)
            .join(Categoria, Producto.categoria_id == Categoria.id)
            .filter(ConsumoBase.anulado == False)
            .filter(ConsumoBase.creado_en >= day_start)
            .filter(ConsumoBase.creado_en < day_end)
            .filter(Categoria.tipo_uso == "base")
        )
        cons_day = _scope_almacen(cons_day, Almacen, ConsumoBase.almacen_id)
        if categoria_ids:
            cons_day = cons_day.filter(Producto.categoria_id.in_(categoria_ids))
        cons_l = float(cons_day.scalar() or 0)

        serie.append(calc_schemas.CuaDia(
            fecha=cur,
            preparados_litros=round(prep_l, 3),
            consumo_litros=round(cons_l, 3),
        ))
        cur = cur + timedelta(days=1)

    return calc_schemas.CuadreResponse(
        desde=desde,
        hasta=hasta,
        resumen_preparados_litros=round(preparados_litros, 3),
        resumen_consumo_litros=round(consumo_litros, 3),
        diferencia_litros=diferencia,
        cobertura_pct=cobertura,
        stock_bodega_litros=round(stock_litros_total, 3),
        stock_bodega_unidades=round(stock_unidades_total, 3),
        productos=productos_list,
        serie_diaria=serie,
    )


# ── Scanner remoto bridge ──
import threading
import time
from pydantic import BaseModel as PydanticModel

class BarcodeEnvio(PydanticModel):
    barcode: str
    sucursal_id: Optional[UUID] = None

_scanner_queue: dict[str, dict] = {}
_scanner_lock = threading.Lock()


@router.post("/scanner/enviar")
def scanner_enviar_barcode(
    data: BarcodeEnvio,
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas", "operaciones", "inventario", "calculadora"], "No autorizado: scanner")
    sucursal_id = data.sucursal_id or (None if is_admin(current_user) else require_user_sucursal(current_user)) or current_user.sucursal_id
    key = str(sucursal_id) if sucursal_id else '__global__'
    with _scanner_lock:
        _scanner_queue[key] = {
            'barcode': data.barcode,
            'timestamp': time.time(),
        }
    return {'ok': True}


@router.get("/scanner/ultimo")
def scanner_ultimo_barcode(
    sucursal_id: Optional[UUID] = None,
    desde: float = 0,
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas", "operaciones", "inventario", "calculadora"], "No autorizado: scanner")
    resolved_sucursal = sucursal_id or (None if is_admin(current_user) else require_user_sucursal(current_user)) or current_user.sucursal_id
    if sucursal_id:
        assert_sucursal_access(current_user, sucursal_id)
    key = str(resolved_sucursal) if resolved_sucursal else '__global__'
    with _scanner_lock:
        entry = _scanner_queue.get(key)
        if entry and entry['timestamp'] > desde:
            return {'barcode': entry['barcode'], 'timestamp': entry['timestamp']}
        return {'barcode': None, 'timestamp': 0}
