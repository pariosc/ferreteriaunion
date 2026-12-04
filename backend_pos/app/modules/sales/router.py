from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session, selectinload
from typing import List, Optional
from uuid import UUID
from decimal import Decimal
from datetime import datetime, date, timedelta
from sqlalchemy import and_, case, or_, func
import json

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_almacen_access, assert_catalog_entity_access, assert_cuenta_admin_access, assert_sesion_caja_access, assert_sucursal_access, assert_sucursal_record_access, assert_venta_access, filter_query_by_cuenta, get_target_cuenta_admin_id, is_admin, is_superadmin, require_user_cuenta_admin, require_user_sucursal
from app.core.timezone import local_day_to_utc_range as local_to_utc_range, utc_now, utc_to_local_date, utc_to_local_iso as to_local_iso
from app.core.websocket_manager import manager
from app.core.search import contains_all_terms_without_accents, contains_text_without_accents, search_terms
from app.modules.sales import models, schemas
from app.modules.sales.crud import (
    get_sesion_caja, get_ventas_por_sesion, get_movimientos_por_sesion
)
from app.modules.auth.models import Rol, Usuario
from app.modules.sales import models, schemas, crud, cashier
from app.modules.inventory import models as inv_models
from app.modules.inventory.models import Lote, LoteItem
from app.modules.inventory import crud as inventory_crud
from app.modules.inventory.barcodes import normalize_barcode
from app.modules.interadmin.reservas import stock_reservado
from app.modules.notifications.helpers import notificar_admins, enviar_notificacion_ws
from app.modules.requests.models import Solicitud
from app.modules.config.models import ConfiguracionSistema

router = APIRouter(prefix="/sales", tags=["Sales"])


def _clamp_limit(limit: int, max_limit: int = 500) -> int:
    return max(1, min(limit, max_limit))


def _assert_orden_destino_same_sucursal(orden, destino: Usuario) -> None:
    if not orden.sucursal_id:
        raise HTTPException(status_code=400, detail="La proforma no tiene una sucursal asignada")
    if destino.sucursal_id != orden.sucursal_id:
        raise HTTPException(status_code=403, detail="El destinatario no pertenece a la sucursal de la proforma")


def _has_any_perm(user: Usuario, required: list[str]) -> bool:
    if user.rol and (user.rol.nombre or '').lower() in {'admin', 'superadmin'}:
        return True
    perms = getattr(getattr(user, 'rol', None), 'permisos', None)
    if not perms:
        return False
    codes = {p.codigo for p in perms}
    return any(c in codes for c in required)


def _require_any_perm(user: Usuario, required: list[str], detail: str):
    if not _has_any_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _require_module_action(user: Usuario, modules: list[str], action: str, detail: str):
    if not _has_any_perm(user, modules) or not _has_any_perm(user, [action]):
        raise HTTPException(status_code=403, detail=detail)


def _get_approved_sale_request(db: Session, current_user: Usuario, solicitud_id: Optional[UUID], venta_id: UUID, tipos: list[str]) -> Optional[Solicitud]:
    if is_admin(current_user) and not solicitud_id:
        return None
    query = db.query(Solicitud).filter(
        Solicitud.estado == "aprobada",
        Solicitud.tipo.in_(tipos),
        Solicitud.referencia_id == str(venta_id),
    )
    if not is_admin(current_user):
        query = query.filter(Solicitud.solicitante_id == current_user.id)
    if solicitud_id:
        query = query.filter(Solicitud.id == solicitud_id)
    solicitud = query.order_by(Solicitud.creado_en.desc()).with_for_update().first()
    if not solicitud:
        raise HTTPException(status_code=403, detail="No autorizado: solicitud aprobada requerida")
    if not is_admin(current_user) and solicitud.solicitante_id != current_user.id:
        raise HTTPException(status_code=403, detail="La solicitud no pertenece al usuario")
    if solicitud.estado != "aprobada":
        raise HTTPException(status_code=403, detail="La solicitud no está aprobada o ya fue ejecutada")
    if solicitud.tipo not in tipos:
        raise HTTPException(status_code=400, detail="La solicitud no corresponde a esta acción")
    if solicitud.modulo and solicitud.modulo != "ventas":
        raise HTTPException(status_code=400, detail="La solicitud no corresponde a ventas")
    if str(solicitud.referencia_id or "") != str(venta_id):
        raise HTTPException(status_code=400, detail="La solicitud no corresponde a esta venta")
    if solicitud.sucursal_id and current_user.sucursal_id and solicitud.sucursal_id != current_user.sucursal_id:
        raise HTTPException(status_code=403, detail="La solicitud no corresponde a la sucursal asignada")
    return solicitud


def _mark_request_executed(solicitud: Optional[Solicitud], current_user: Usuario, background_tasks: Optional[BackgroundTasks] = None):
    if not solicitud:
        return None
    solicitud.estado = "ejecutada"
    solicitud.resuelto_por = current_user.id
    solicitud.resuelto_en = utc_now()
    if background_tasks:
        background_tasks.add_task(
            manager.broadcast,
            "solicitud_actualizada",
            {
                "solicitud_id": str(solicitud.id),
                "solicitante_id": str(solicitud.solicitante_id),
                "sucursal_id": str(solicitud.sucursal_id) if solicitud.sucursal_id else None,
                "estado": solicitud.estado,
            },
        )
    return solicitud


def _emit_pos_cart(background_tasks: BackgroundTasks, user_id: UUID, session: models.PosSession, event_type: str = "pos_cart_updated"):
    background_tasks.add_task(manager.send_to_user, str(user_id), event_type, {
        "session_id": str(session.id),
        "sucursal_id": str(session.sucursal_id),
        "almacen_id": str(session.almacen_id),
        "version": session.version,
    })


def _emit_orden_cobro(background_tasks: BackgroundTasks, session: models.PosSession, event_type: str):
    cuenta_id = session.sucursal.cuenta_admin_id if session.sucursal else None
    payload = {
        "orden_id": str(session.id),
        "codigo_cobro": session.codigo_cobro,
        "estado": session.estado,
        "sucursal_id": str(session.sucursal_id),
        "vendedor_id": str(session.usuario_id),
        "venta_id": str(session.venta_id) if session.venta_id else None,
        "version": session.version,
    }
    if cuenta_id:
        background_tasks.add_task(manager.broadcast_cuenta, str(cuenta_id), event_type, payload)
    background_tasks.add_task(manager.send_to_user, str(session.usuario_id), event_type, payload)


def _require_cajero(user: Usuario):
    _require_module_action(user, ["cajero"], "caja_cobrar", "No autorizado: caja_cobrar")


def _assert_orden_scope(user: Usuario, session: models.PosSession) -> None:
    assert_sucursal_record_access(user, session.sucursal)


def _require_caja_abierta_sucursal(db: Session, user: Usuario, sucursal_id: UUID) -> models.SesionCaja:
    caja = db.query(models.SesionCaja).filter(
        models.SesionCaja.usuario_id == user.id,
        models.SesionCaja.sucursal_id == sucursal_id,
        models.SesionCaja.estado == "abierta",
    ).first()
    if not caja:
        raise HTTPException(
            status_code=400,
            detail={"code": "CAJA_NO_ABIERTA", "message": "Debe abrir su caja en esta sucursal antes de cobrar"},
        )
    return caja


def _get_pos_session(db: Session, session_id: UUID, current_user: Usuario) -> models.PosSession:
    session = db.query(models.PosSession).options(selectinload(models.PosSession.items)).filter(
        models.PosSession.id == session_id,
        models.PosSession.usuario_id == current_user.id,
    ).first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesión POS no encontrada")
    if session.estado != "abierta":
        raise HTTPException(status_code=400, detail="La sesión POS no está abierta")
    return session


def _assert_pos_catalog_item(db: Session, session: models.PosSession, producto_id: UUID, producto_principal_id: UUID | None = None) -> inv_models.Producto:
    producto = db.query(inv_models.Producto).filter(inv_models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    if not session.sucursal or producto.cuenta_admin_id != session.sucursal.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Producto inválido para la cuenta de la sesión POS")
    if producto_principal_id:
        principal = db.query(inv_models.Producto).filter(inv_models.Producto.id == producto_principal_id).first()
        if not principal or principal.cuenta_admin_id != session.sucursal.cuenta_admin_id:
            raise HTTPException(status_code=400, detail="Producto principal inválido para la cuenta de la sesión POS")
    return producto


def _build_pos_item_values(db: Session, session: models.PosSession, data, producto_principal_id: UUID | None = None) -> dict:
    producto, presentacion, _precio_venta, precio_minimo = crud._resolver_item_comercial(db, data, session.sucursal_id)
    if producto_principal_id:
        principal = db.query(inv_models.Producto).filter(inv_models.Producto.id == producto_principal_id).first()
        if not principal or principal.cuenta_admin_id != producto.cuenta_admin_id:
            raise HTTPException(status_code=400, detail="Producto principal inválido para la cuenta de la sesión POS")
    cantidad_presentacion = Decimal(str(getattr(data, "cantidad_presentacion", None) or data.cantidad))
    if cantidad_presentacion <= 0:
        raise HTTPException(status_code=400, detail="La cantidad debe ser mayor a cero")
    factor = Decimal(str(presentacion.factor_unidad_base))
    cantidad_base = (cantidad_presentacion * factor).quantize(Decimal("0.000001"))
    precio_unitario = Decimal("0") if getattr(data, "es_componente_auto", False) else crud._resolver_precio_negociado(
        data.precio_unitario,
        precio_minimo,
        f"{producto.nombre} · {presentacion.nombre}",
        validar_minimo=not is_admin(session.usuario),
    )
    return {
        "producto_id": producto.id,
        "presentacion_id": presentacion.id,
        "cantidad": cantidad_presentacion,
        "cantidad_base": cantidad_base,
        "factor_unidad_base_snapshot": factor,
        "presentacion_nombre_snapshot": presentacion.nombre,
        "costo_unitario": producto.precio_compra or Decimal("0"),
        "precio_unitario": precio_unitario,
        "subtotal": (cantidad_presentacion * precio_unitario).quantize(Decimal("0.01")),
        "nota_adicional": getattr(data, "nota_adicional", None),
        "codigo_manual": getattr(data, "codigo_manual", None),
        "cantidad_libre_litros": getattr(data, "cantidad_libre_litros", False) or False,
        "es_componente_auto": getattr(data, "es_componente_auto", False) or False,
        "producto_principal_id": producto_principal_id,
        "componente_desemparejado": getattr(data, "componente_desemparejado", False) or False,
        "line_id": getattr(data, "line_id", None),
        "ubicacion_id": getattr(data, "ubicacion_id", None),
    }


def _assert_pos_cliente(db: Session, session: models.PosSession, cliente_id: UUID | None) -> None:
    if not cliente_id:
        return
    cliente = db.query(models.Cliente).filter(models.Cliente.id == cliente_id).first()
    if not cliente or not session.sucursal or cliente.cuenta_admin_id != session.sucursal.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Cliente inválido para la cuenta de la sesión POS")


def _check_pos_version(session: models.PosSession, version: Optional[int]):
    if version is not None and version != session.version:
        raise HTTPException(status_code=409, detail="El carrito cambió en otro dispositivo. Actualiza e intenta nuevamente")


def _touch_pos_session(session: models.PosSession):
    session.version = (session.version or 0) + 1
    session.actualizado_en = utc_now()


def _get_descuento_maximo(db: Session) -> Decimal:
    row = db.query(ConfiguracionSistema).filter(
        ConfiguracionSistema.clave == "DESCUENTO_MAXIMO_PORCENTAJE"
    ).first()
    if row and row.valor:
        return Decimal(str(row.valor))
    return Decimal("0")


def _validar_descuento_maximo(descuento: Decimal, descuento_tipo: str, total_bruto: Decimal, db: Session):
    max_pct = _get_descuento_maximo(db)
    if max_pct <= 0:
        return
    if descuento <= 0:
        return
    if descuento_tipo == "%":
        if descuento > max_pct:
            raise HTTPException(status_code=400, detail=f"El descuento máximo permitido es {max_pct}%")
    else:
        if total_bruto > 0 and (descuento / total_bruto * Decimal("100")) > max_pct:
            raise HTTPException(status_code=400, detail=f"El descuento máximo permitido es {max_pct}% (Bs {total_bruto * max_pct / Decimal('100'):,.2f})")


def _validar_precio_vigente_item(
    db: Session,
    session: models.PosSession,
    item: models.PosSessionItem,
    *,
    validar_minimo: bool = True,
) -> None:
    detalle = schemas.DetalleVentaCreate(
        producto_id=item.producto_id,
        presentacion_id=item.presentacion_id,
        cantidad=item.cantidad,
        precio_unitario=item.precio_unitario,
        subtotal=item.subtotal,
    )
    producto, presentacion, _precio_vigente, minimo = crud._resolver_item_comercial(
        db, detalle, session.sucursal_id
    )
    precio_carrito = Decimal(str(item.precio_unitario or 0)).quantize(Decimal("0.01"))
    minimo_vigente = Decimal(str(minimo)).quantize(Decimal("0.01")) if minimo is not None else None
    if validar_minimo and minimo_vigente is not None and precio_carrito < minimo_vigente:
        raise HTTPException(
            status_code=409,
            detail=f"El precio mínimo de '{producto.nombre} · {presentacion.nombre}' cambió a Bs {float(minimo_vigente):,.2f}. Actualice el carrito",
        )


@router.get("/pos-session/active", response_model=schemas.PosSessionResponse)
def obtener_pos_session_activa(
    sucursal_id: UUID,
    almacen_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    if not is_admin(current_user):
        user_sucursal = require_user_sucursal(current_user)
        if str(user_sucursal) != str(sucursal_id):
            raise HTTPException(status_code=403, detail="No autorizado para esta sucursal")
    else:
        assert_sucursal_access(current_user, sucursal_id)
    assert_almacen_access(db, current_user, almacen_id)

    session = db.query(models.PosSession).options(selectinload(models.PosSession.items)).filter(
        models.PosSession.usuario_id == current_user.id,
        models.PosSession.sucursal_id == sucursal_id,
        models.PosSession.almacen_id == almacen_id,
        models.PosSession.estado == "abierta",
    ).order_by(models.PosSession.creado_en.desc()).first()

    if not session:
        session = models.PosSession(
            usuario_id=current_user.id,
            sucursal_id=sucursal_id,
            almacen_id=almacen_id,
        )
        db.add(session)
        db.commit()
        db.refresh(session)
    return session


@router.patch("/pos-session/{session_id}", response_model=schemas.PosSessionResponse)
def actualizar_pos_session(
    session_id: UUID,
    data: schemas.PosSessionUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    session = _get_pos_session(db, session_id, current_user)
    _check_pos_version(session, data.version)
    values = data.model_dump(exclude_unset=True, exclude={"version"})
    for key, value in values.items():
        setattr(session, key, value)
    if not is_admin(current_user) and session.items:
        total_bruto = sum((item.subtotal or Decimal("0")) for item in session.items)
        descuento = session.descuento or Decimal("0")
        descuento_tipo = session.descuento_tipo or "bs"
        _validar_descuento_maximo(descuento, descuento_tipo, total_bruto, db)
    _touch_pos_session(session)
    db.commit()
    db.refresh(session)
    _emit_pos_cart(background_tasks, current_user.id, session)
    return session


@router.post("/pos-session/{session_id}/items", response_model=schemas.PosSessionResponse, status_code=status.HTTP_201_CREATED)
def agregar_pos_session_item(
    session_id: UUID,
    data: schemas.PosSessionItemCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    session = _get_pos_session(db, session_id, current_user)
    values = _build_pos_item_values(db, session, data, data.producto_principal_id)
    item = models.PosSessionItem(
        session_id=session.id,
        **values,
    )
    db.add(item)
    _touch_pos_session(session)
    db.commit()
    db.refresh(session)
    _emit_pos_cart(background_tasks, current_user.id, session)
    return session


@router.patch("/pos-session/{session_id}/items/{item_id}", response_model=schemas.PosSessionResponse)
def actualizar_pos_session_item(
    session_id: UUID,
    item_id: UUID,
    data: schemas.PosSessionItemUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    session = _get_pos_session(db, session_id, current_user)
    _check_pos_version(session, data.version)
    item = db.query(models.PosSessionItem).filter(
        models.PosSessionItem.id == item_id,
        models.PosSessionItem.session_id == session.id,
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item no encontrado")
    values = data.model_dump(exclude_unset=True, exclude={"version"})
    campos_comerciales = {"cantidad", "presentacion_id", "precio_unitario", "es_componente_auto"}
    if campos_comerciales.intersection(values):
        merged = schemas.PosSessionItemCreate(
            producto_id=item.producto_id,
            presentacion_id=values.get("presentacion_id") or item.presentacion_id,
            cantidad=values.get("cantidad") if values.get("cantidad") is not None else item.cantidad,
            nota_adicional=values.get("nota_adicional", item.nota_adicional),
            codigo_manual=values.get("codigo_manual", item.codigo_manual),
            cantidad_libre_litros=values.get("cantidad_libre_litros", item.cantidad_libre_litros),
            es_componente_auto=values.get("es_componente_auto", item.es_componente_auto),
            producto_principal_id=values.get("producto_principal_id", item.producto_principal_id),
            componente_desemparejado=values.get("componente_desemparejado", item.componente_desemparejado),
            line_id=item.line_id,
            ubicacion_id=values.get("ubicacion_id", item.ubicacion_id),
            precio_unitario=values.get("precio_unitario") if values.get("precio_unitario") is not None else item.precio_unitario,
            subtotal=item.subtotal,
        )
        values.update(_build_pos_item_values(db, session, merged, merged.producto_principal_id))
    else:
        for campo_derivado in (
            "cantidad_base", "factor_unidad_base_snapshot", "presentacion_nombre_snapshot",
            "costo_unitario", "subtotal",
        ):
            values.pop(campo_derivado, None)
    values.pop("cantidad_presentacion", None)
    for key, value in values.items():
        setattr(item, key, value)
    item.actualizado_en = utc_now()
    _touch_pos_session(session)
    db.commit()
    db.refresh(session)
    _emit_pos_cart(background_tasks, current_user.id, session)
    return session


@router.delete("/pos-session/{session_id}/items/{item_id}", response_model=schemas.PosSessionResponse)
def eliminar_pos_session_item(
    session_id: UUID,
    item_id: UUID,
    background_tasks: BackgroundTasks,
    version: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    session = _get_pos_session(db, session_id, current_user)
    _check_pos_version(session, version)
    item = db.query(models.PosSessionItem).filter(
        models.PosSessionItem.id == item_id,
        models.PosSessionItem.session_id == session.id,
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item no encontrado")
    db.delete(item)
    _touch_pos_session(session)
    db.commit()
    db.refresh(session)
    _emit_pos_cart(background_tasks, current_user.id, session)
    return session


@router.post("/pos-session/{session_id}/clear", response_model=schemas.PosSessionResponse)
def limpiar_pos_session(
    session_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    session = _get_pos_session(db, session_id, current_user)
    db.query(models.PosSessionItem).filter(models.PosSessionItem.session_id == session.id).delete()
    session.cliente_id = None
    session.descuento = None
    session.descuento_tipo = "bs"
    session.metodo_pago = "efectivo"
    _touch_pos_session(session)
    db.commit()
    db.refresh(session)
    _emit_pos_cart(background_tasks, current_user.id, session)
    return session


@router.post("/pos-session/{session_id}/replace", response_model=schemas.PosSessionResponse)
def reemplazar_pos_session(
    session_id: UUID,
    data: schemas.PosSessionReplace,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    session = _get_pos_session(db, session_id, current_user)
    _check_pos_version(session, data.version)

    producto_ids = {item.producto_id for item in data.items}
    if producto_ids:
        for item in data.items:
            _build_pos_item_values(db, session, item, item.producto_principal_id)
    _assert_pos_cliente(db, session, data.cliente_id)

    if not is_admin(current_user):
        total_bruto = sum((item.subtotal or Decimal("0")) for item in data.items)
        descuento = data.descuento or Decimal("0")
        _validar_descuento_maximo(descuento, data.descuento_tipo or "bs", total_bruto, db)
        for item in data.items:
            _build_pos_item_values(db, session, item, item.producto_principal_id)

    db.query(models.PosSessionItem).filter(models.PosSessionItem.session_id == session.id).delete()
    session.cliente_id = data.cliente_id
    session.metodo_pago = data.metodo_pago or "efectivo"
    session.descuento = data.descuento
    session.descuento_tipo = data.descuento_tipo or "bs"

    for item in data.items:
        values = _build_pos_item_values(db, session, item, item.producto_principal_id)
        db.add(models.PosSessionItem(
            session_id=session.id,
            **values,
        ))

    _touch_pos_session(session)
    db.commit()
    db.refresh(session)
    _emit_pos_cart(background_tasks, current_user.id, session)
    return session


@router.post("/pos-session/{session_id}/cancel", response_model=schemas.PosSessionResponse)
def cancelar_pos_session(
    session_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    session = _get_pos_session(db, session_id, current_user)
    session.estado = "cancelada"
    _touch_pos_session(session)
    db.commit()
    db.refresh(session)
    _emit_pos_cart(background_tasks, current_user.id, session, "pos_cart_cancelled")
    return session


@router.post("/pos-session/{session_id}/checkout")
def cobrar_pos_session(
    session_id: UUID,
    data: schemas.PosSessionCheckout,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_module_action(current_user, ["cajero", "caja"], "caja_cobrar", "No autorizado: caja_cobrar")
    session = db.query(models.PosSession).options(selectinload(models.PosSession.items)).filter(
        models.PosSession.id == session_id,
        models.PosSession.usuario_id == current_user.id,
        models.PosSession.estado == "abierta",
    ).with_for_update().first()
    if not session:
        raise HTTPException(status_code=409, detail="El carrito ya fue cobrado o cancelado")
    _check_pos_version(session, data.version)
    if not session.items:
        raise HTTPException(status_code=400, detail="Carrito vacío")

    total_bruto = sum((item.subtotal or Decimal("0")) for item in session.items)
    descuento = session.descuento or Decimal("0")

    if not is_admin(current_user):
        _validar_descuento_maximo(descuento, session.descuento_tipo or "bs", total_bruto, db)
    for item in session.items:
        _assert_pos_catalog_item(db, session, item.producto_id, item.producto_principal_id)
        _validar_precio_vigente_item(
            db,
            session,
            item,
            validar_minimo=not is_admin(current_user),
        )

    total = total_bruto
    if descuento > 0:
        if session.descuento_tipo == "%":
            total = total_bruto - (total_bruto * descuento / Decimal("100"))
        else:
            total = total_bruto - descuento
    if total < 0:
        total = Decimal("0")

    pagos = data.pagos if data.pagos is not None else (
        [schemas.PagoVentaCreate(metodo_pago=session.metodo_pago or "efectivo", monto=total, monto_recibido=total)]
        if total > 0 else []
    )

    venta_data = schemas.VentaCreate(
        sucursal_id=session.sucursal_id,
        almacen_id=session.almacen_id,
        cliente_id=session.cliente_id,
        total_bruto=total_bruto,
        total=total,
        descuento=descuento,
        descuento_tipo=session.descuento_tipo or "bs",
        metodo_pago=session.metodo_pago or "efectivo",
        pagos=pagos,
        detalles=[
            schemas.DetalleVentaCreate(
                producto_id=item.producto_id,
                presentacion_id=item.presentacion_id,
                cantidad=item.cantidad,
                cantidad_presentacion=item.cantidad,
                cantidad_base=item.cantidad_base,
                factor_unidad_base_snapshot=item.factor_unidad_base_snapshot,
                presentacion_nombre_snapshot=item.presentacion_nombre_snapshot,
                costo_unitario=item.costo_unitario,
                precio_unitario=item.precio_unitario,
                subtotal=item.subtotal,
                nota_adicional=item.nota_adicional or item.codigo_manual,
                es_componente_auto=item.es_componente_auto or False,
                producto_principal_id=item.producto_principal_id,
                componente_desemparejado=item.componente_desemparejado or False,
                ubicacion_id=item.ubicacion_id,
            )
            for item in session.items
        ],
    )
    venta = crud.crear_venta(db, venta_data, current_user.id, commit=False)
    session.estado = "cobrada"
    session.venta_id = venta.id
    _touch_pos_session(session)
    db.commit()
    db.refresh(venta)
    _emit_pos_cart(background_tasks, current_user.id, session, "pos_cart_checked_out")
    background_tasks.add_task(manager.broadcast, "venta_creada", {"venta_id": str(venta.id)})
    return {
        'id': str(venta.id),
        'numero_nota': venta.numero_nota,
        'sucursal_id': str(venta.sucursal_id),
        'almacen_id': str(venta.almacen_id) if venta.almacen_id else None,
        'usuario_id': str(venta.usuario_id),
        'cobrado_por_id': str(venta.cobrado_por_id),
        'sesion_caja_id': str(venta.sesion_caja_id) if venta.sesion_caja_id else None,
        'total_bruto': float(venta.total_bruto or venta.total),
        'total': float(venta.total),
        'descuento': float(venta.descuento) if venta.descuento else 0,
        'descuento_tipo': venta.descuento_tipo or 'bs',
        'metodo_pago': venta.metodo_pago,
        'creado_en': to_local_iso(venta.creado_en),
        'anulada': False,
    }


@router.post("/pos-session/{session_id}/enviar-caja", response_model=schemas.OrdenCobroResumen)
def enviar_pos_session_a_caja(
    session_id: UUID,
    data: schemas.OrdenCobroAccionVersion,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_module_action(current_user, ["ventas"], "ventas_enviar_caja", "No autorizado: ventas_enviar_caja")
    session = cashier.enviar_a_caja(db, session_id, current_user, data.version)
    _emit_orden_cobro(background_tasks, session, "orden_cobro_enviada")
    return cashier.serializar_orden(session)


@router.get("/ordenes-cobro/mias", response_model=List[schemas.OrdenCobroResumen])
def listar_mis_ordenes_cobro(
    background_tasks: BackgroundTasks,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    vencidas = cashier.vencer_ordenes(db, usuario_id=current_user.id)
    for session in vencidas:
        _emit_orden_cobro(background_tasks, session, "orden_cobro_vencida")
    sesiones = cashier._orden_query(db).filter(
        models.PosSession.usuario_id == current_user.id,
        models.PosSession.codigo_cobro.is_not(None),
    ).order_by(models.PosSession.enviado_caja_en.desc()).limit(_clamp_limit(limit, 100)).all()
    return [cashier.serializar_orden(session) for session in sesiones]


@router.post("/ordenes-cobro/{orden_id}/cancelar", response_model=schemas.OrdenCobroResumen)
def cancelar_mi_orden_cobro(
    orden_id: UUID,
    data: schemas.OrdenCobroAccionVersion,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    session_previa = cashier.obtener_orden(db, orden_id)
    _assert_orden_scope(current_user, session_previa)
    session = cashier.cancelar_orden(db, orden_id, current_user, data.version)
    _emit_orden_cobro(background_tasks, session, "orden_cobro_cancelada")
    return cashier.serializar_orden(session)


@router.get("/cajero/pendientes", response_model=List[schemas.OrdenCobroResumen])
def listar_ordenes_pendientes_cajero(
    sucursal_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_cajero(current_user)
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_sucursal_record_access(current_user, sucursal)
    _require_caja_abierta_sucursal(db, current_user, sucursal_id)
    return [cashier.serializar_orden(session) for session in cashier.listar_pendientes(db, sucursal_id)]


@router.get("/cajero/ordenes/{orden_id}", response_model=schemas.OrdenCobroResumen)
def obtener_orden_cajero(
    orden_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_cajero(current_user)
    session = cashier.obtener_orden(db, orden_id)
    _assert_orden_scope(current_user, session)
    _require_caja_abierta_sucursal(db, current_user, session.sucursal_id)
    return cashier.serializar_orden(session)


@router.post("/cajero/ordenes/{orden_id}/tomar", response_model=schemas.OrdenCobroResumen)
def tomar_orden_cajero(
    orden_id: UUID,
    data: schemas.OrdenCobroAccionVersion,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_cajero(current_user)
    previa = cashier.obtener_orden(db, orden_id)
    _assert_orden_scope(current_user, previa)
    _require_caja_abierta_sucursal(db, current_user, previa.sucursal_id)
    session = cashier.tomar_orden(db, orden_id, current_user.id, data.version)
    _emit_orden_cobro(background_tasks, session, "orden_cobro_tomada")
    return cashier.serializar_orden(session)


@router.post("/cajero/ordenes/{orden_id}/liberar", response_model=schemas.OrdenCobroResumen)
def liberar_orden_cajero(
    orden_id: UUID,
    data: schemas.OrdenCobroAccionVersion,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_cajero(current_user)
    previa = cashier.obtener_orden(db, orden_id)
    _assert_orden_scope(current_user, previa)
    session = cashier.liberar_orden(db, orden_id, current_user.id, data.version, permitir_admin=is_admin(current_user))
    _emit_orden_cobro(background_tasks, session, "orden_cobro_liberada")
    return cashier.serializar_orden(session)


@router.post("/cajero/ordenes/{orden_id}/rechazar", response_model=schemas.OrdenCobroResumen)
def rechazar_orden_cajero(
    orden_id: UUID,
    data: schemas.OrdenCobroRechazar,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_cajero(current_user)
    previa = cashier.obtener_orden(db, orden_id)
    _assert_orden_scope(current_user, previa)
    _require_caja_abierta_sucursal(db, current_user, previa.sucursal_id)
    session = cashier.rechazar_orden(db, orden_id, current_user, data)
    _emit_orden_cobro(background_tasks, session, "orden_cobro_rechazada")
    return cashier.serializar_orden(session)


@router.post("/cajero/ordenes/{orden_id}/cobrar")
def cobrar_orden_cajero(
    orden_id: UUID,
    data: schemas.OrdenCobroCobrar,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_cajero(current_user)
    previa = cashier.obtener_orden(db, orden_id)
    _assert_orden_scope(current_user, previa)
    _require_caja_abierta_sucursal(db, current_user, previa.sucursal_id)
    venta, cobro_nuevo = cashier.cobrar_orden_con_estado(db, orden_id, current_user, data)
    session = cashier.obtener_orden(db, orden_id)
    if cobro_nuevo:
        _emit_orden_cobro(background_tasks, session, "orden_cobro_cobrada")
        background_tasks.add_task(manager.broadcast_cuenta, str(session.sucursal.cuenta_admin_id), "venta_creada", {"venta_id": str(venta.id)})
    return {
        "id": str(venta.id),
        "numero_nota": venta.numero_nota,
        "sucursal_id": str(venta.sucursal_id),
        "almacen_id": str(venta.almacen_id),
        "usuario_id": str(venta.usuario_id),
        "cobrado_por_id": str(venta.cobrado_por_id),
        "sesion_caja_id": str(venta.sesion_caja_id),
        "total_bruto": float(venta.total_bruto or venta.total),
        "total": float(venta.total),
        "descuento": float(venta.descuento or 0),
        "descuento_tipo": venta.descuento_tipo or "bs",
        "metodo_pago": venta.metodo_pago,
        "creado_en": to_local_iso(venta.creado_en),
        "anulada": False,
    }


@router.get("/cajero/cobradas")
def listar_cobros_turno(
    sucursal_id: UUID,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_cajero(current_user)
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_sucursal_record_access(current_user, sucursal)
    caja = _require_caja_abierta_sucursal(db, current_user, sucursal_id)
    ventas = db.query(models.Venta).filter(
        models.Venta.sesion_caja_id == caja.id,
        models.Venta.cobrado_por_id == current_user.id,
    ).order_by(models.Venta.creado_en.desc()).limit(_clamp_limit(limit, 200)).all()
    return [
        {
            "id": str(venta.id),
            "numero_nota": venta.numero_nota,
            "vendedor_id": str(venta.usuario_id),
            "vendedor_nombre": venta.usuario.nombre_completo or venta.usuario.nombre_usuario,
            "total": float(venta.total),
            "metodo_pago": venta.metodo_pago,
            "creado_en": to_local_iso(venta.creado_en),
        }
        for venta in ventas
    ]


@router.get("/cajero/historial")
def listar_historial_cobros(
    sucursal_id: UUID,
    fecha_inicio: date | None = None,
    fecha_fin: date | None = None,
    metodo_pago: str | None = None,
    search: str | None = None,
    skip: int = 0,
    limit: int = 30,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Historial financiero de la sucursal, independiente de la caja abierta."""
    _require_cajero(current_user)
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_sucursal_record_access(current_user, sucursal)

    hoy = utc_to_local_date(utc_now())
    inicio = fecha_inicio or hoy - timedelta(days=29)
    fin = fecha_fin or hoy
    if inicio > fin:
        raise HTTPException(status_code=400, detail="La fecha inicial no puede ser posterior a la final")
    inicio_utc, _ = local_to_utc_range(inicio)
    _, fin_utc = local_to_utc_range(fin)
    query = db.query(models.Venta).filter(
        models.Venta.sucursal_id == sucursal_id,
        models.Venta.creado_en >= inicio_utc,
        models.Venta.creado_en < fin_utc,
    )
    if not (is_admin(current_user) or is_superadmin(current_user)):
        query = query.filter(models.Venta.cobrado_por_id == current_user.id)

    if metodo_pago:
        if metodo_pago not in {"efectivo", "qr", "transferencia", "tarjeta"}:
            raise HTTPException(status_code=400, detail="Método de pago inválido")
        query = query.filter(models.Venta.pagos.any(models.PagoVenta.metodo_pago == metodo_pago))

    termino = (search or "").strip()[:100]
    if termino:
        terminos = search_terms(termino)
        filtros_por_termino = []
        for palabra in terminos:
            coincidencias = [
                models.Venta.usuario.has(or_(
                    contains_text_without_accents(Usuario.nombre_completo, palabra),
                    contains_text_without_accents(Usuario.nombre_usuario, palabra),
                )),
                models.Venta.cobrado_por.has(or_(
                    contains_text_without_accents(Usuario.nombre_completo, palabra),
                    contains_text_without_accents(Usuario.nombre_usuario, palabra),
                )),
                models.Venta.cliente.has(contains_text_without_accents(models.Cliente.nombre_completo, palabra)),
                models.Venta.id.in_(db.query(models.PosSession.venta_id).filter(
                    contains_text_without_accents(models.PosSession.codigo_cobro, palabra)
                )),
            ]
            if palabra.isdecimal() and len(palabra) <= 10:
                coincidencias.append(models.Venta.numero_nota == int(palabra))
            filtros_por_termino.append(or_(*coincidencias))
        if filtros_por_termino:
            query = query.filter(and_(*filtros_por_termino))

    total = query.count()
    ventas = query.options(
        selectinload(models.Venta.usuario),
        selectinload(models.Venta.cobrado_por),
        selectinload(models.Venta.cliente),
        selectinload(models.Venta.pagos),
    ).order_by(models.Venta.creado_en.desc(), models.Venta.id.desc()).offset(max(0, skip)).limit(_clamp_limit(limit, 100)).all()
    codigos = dict(db.query(models.PosSession.venta_id, models.PosSession.codigo_cobro).filter(
        models.PosSession.venta_id.in_([venta.id for venta in ventas])
    ).all()) if ventas else {}
    return {
        "total": total,
        "items": [
            {
                "id": str(venta.id),
                "numero_nota": venta.numero_nota,
                "codigo_cobro": codigos.get(venta.id),
                "creado_en": to_local_iso(venta.creado_en),
                "vendedor_nombre": (venta.usuario.nombre_completo or venta.usuario.nombre_usuario) if venta.usuario else None,
                "cajero_nombre": (venta.cobrado_por.nombre_completo or venta.cobrado_por.nombre_usuario) if venta.cobrado_por else None,
                "cliente_nombre": venta.cliente.nombre_completo if venta.cliente else None,
                "metodo_pago": venta.metodo_pago,
                "total": float(venta.total),
                "anulada": bool(venta.anulada),
                "pagos": [
                    {"metodo_pago": pago.metodo_pago, "monto": float(pago.monto), "referencia": pago.referencia}
                    for pago in venta.pagos
                ],
            }
            for venta in ventas
        ],
    }

@router.get("/clientes", response_model=List[schemas.Cliente])
def listar_clientes(q: Optional[str] = None, incluir_inactivos: bool = False, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas", "clientes", "personas"], "No autorizado: clientes_leer")
    query = filter_query_by_cuenta(db.query(models.Cliente), models.Cliente, current_user)
    if not incluir_inactivos:
        query = query.filter(models.Cliente.esta_activo == True)
    if q and q.strip():
        query = query.filter(contains_all_terms_without_accents([
            models.Cliente.nombre_completo, models.Cliente.nit, models.Cliente.telefono,
        ], q))
    return query.order_by(models.Cliente.nombre_completo.asc()).all()


def _pos_catalog_rows(db: Session, sucursal_id: UUID, barcode: str | None = None):
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    almacen_id = sucursal.almacen_principal_id
    if not almacen_id:
        almacen = db.query(inv_models.Almacen).filter(
            inv_models.Almacen.sucursal_id == sucursal_id,
            inv_models.Almacen.esta_activo == True,
        ).order_by(inv_models.Almacen.creado_en.asc(), inv_models.Almacen.id.asc()).first()
        almacen_id = almacen.id if almacen else None
    query = db.query(
        inv_models.Producto,
        inv_models.ProductoPresentacion,
        inv_models.SucursalPresentacionPrecio,
        inv_models.Stock.cantidad.label("stock_base"),
        inv_models.Stock.ubicacion.label("ubicacion"),
    ).options(
        selectinload(inv_models.Producto.catalogo_producto),
        selectinload(inv_models.Producto.categoria),
        selectinload(inv_models.Producto.componentes_venta).selectinload(inv_models.ProductoComponenteVenta.producto_componente),
    ).join(
        inv_models.SucursalProducto,
        inv_models.SucursalProducto.producto_id == inv_models.Producto.id,
    ).join(
        inv_models.ProductoPresentacion,
        inv_models.ProductoPresentacion.producto_id == inv_models.Producto.id,
    ).join(
        inv_models.SucursalPresentacionPrecio,
        inv_models.SucursalPresentacionPrecio.presentacion_id == inv_models.ProductoPresentacion.id,
    ).outerjoin(
        inv_models.Stock,
        (inv_models.Stock.producto_id == inv_models.Producto.id) & (inv_models.Stock.almacen_id == almacen_id),
    ).filter(
        inv_models.Producto.cuenta_admin_id == sucursal.cuenta_admin_id,
        inv_models.Producto.esta_activo == True,
        inv_models.SucursalProducto.sucursal_id == sucursal_id,
        inv_models.SucursalProducto.esta_habilitado_venta == True,
        inv_models.ProductoPresentacion.esta_activo == True,
        inv_models.ProductoPresentacion.permite_venta == True,
        inv_models.SucursalPresentacionPrecio.sucursal_id == sucursal_id,
        inv_models.SucursalPresentacionPrecio.esta_activo == True,
    )
    if barcode:
        from sqlalchemy import and_, func, or_

        normalized = normalize_barcode(barcode)
        query = query.filter(or_(
            func.btrim(inv_models.ProductoPresentacion.codigo_barras) == normalized,
            and_(
                inv_models.ProductoPresentacion.es_base == True,
                or_(
                    func.btrim(inv_models.Producto.codigo_barras) == normalized,
                    func.lower(func.btrim(inv_models.Producto.codigo)) == normalized.casefold(),
                ),
            ),
        ))
    return query.order_by(inv_models.Producto.nombre.asc(), inv_models.ProductoPresentacion.orden_visual.asc()).all()


def _format_pos_catalog(db: Session, rows, almacen_id: UUID | None):
    productos = {}
    for producto, presentacion, precio, stock_base, ubicacion in rows:
        producto_key = str(producto.id)
        entry = productos.get(producto_key)
        if entry is None:
            fisico = Decimal(str(stock_base or 0))
            reservado = stock_reservado(db, producto.id, almacen_id) if almacen_id else Decimal("0")
            disponible = max(Decimal("0"), fisico - reservado)
            catalogo = producto.catalogo_producto
            categoria = producto.categoria
            entry = {
                "id": producto_key,
                "catalogo_producto_id": str(producto.catalogo_producto_id) if producto.catalogo_producto_id else None,
                "codigo": producto.codigo,
                "codigo_barras": producto.codigo_barras,
                "nombre": catalogo.nombre if catalogo else producto.nombre,
                "marca": catalogo.marca if catalogo else None,
                "descripcion": catalogo.descripcion if catalogo else None,
                "imagen_url": catalogo.imagen_url if catalogo else producto.imagen_url,
                "categoria_id": str(producto.categoria_id) if producto.categoria_id else None,
                "categoria": categoria.nombre if categoria else "Sin categoría",
                "categoria_tipo_uso": categoria.tipo_uso if categoria else None,
                "color_pastel": categoria.color_pastel if categoria else None,
                "unidad_base": producto.unidad or "unidad",
                "ubicacion": ubicacion or None,
                "controlar_stock": bool(producto.controlar_stock),
                "equivalencia_litros": float(producto.equivalencia_litros) if producto.equivalencia_litros is not None else None,
                "usa_conversion": bool(producto.usa_conversion),
                "unidad_venta": producto.unidad_venta or producto.unidad or "unidad",
                "factor_conversion": float(producto.factor_conversion or 1),
                "componentes_venta": [
                    {
                        "producto_componente_id": str(componente.producto_componente_id),
                        "producto_componente_nombre": componente.producto_componente_nombre,
                        "producto_componente_codigo": componente.producto_componente_codigo,
                        "cantidad_por_unidad": float(componente.cantidad_por_unidad),
                        "esta_activo": bool(componente.esta_activo),
                    }
                    for componente in producto.componentes_venta
                    if componente.esta_activo
                ],
                # Compatibilidad: stock_base pasa a representar stock vendible.
                "stock_base": float(disponible),
                "stock_fisico_base": float(fisico),
                "stock_reservado_base": float(reservado),
                "stock_disponible_base": float(disponible),
                "presentaciones": [],
            }
            productos[producto_key] = entry
        entry["presentaciones"].append({
            "id": str(presentacion.id),
            "nombre": presentacion.nombre,
            "abreviatura": presentacion.abreviatura,
            "factor_unidad_base": float(presentacion.factor_unidad_base),
            "codigo_barras": presentacion.codigo_barras,
            "precio_venta": float(precio.precio_venta),
            "precio_minimo": float(precio.precio_minimo) if precio.precio_minimo is not None else None,
            "es_base": bool(presentacion.es_base),
        })
    return list(productos.values())


@router.get("/pos/categorias-ventas")
def ventas_reales_por_categoria_pos(
    sucursal_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Monto neto vendido en 90 días, por categoría actual del producto.

    Se excluyen ventas anuladas. Las líneas históricas no guardan snapshot de
    categoría, por eso la clasificación usada es la vigente al consultar.
    """
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    if not is_admin(current_user):
        user_sucursal = require_user_sucursal(current_user)
        if user_sucursal != sucursal_id:
            raise HTTPException(status_code=403, detail="No autorizado para esta sucursal")
    else:
        assert_sucursal_access(current_user, sucursal_id)

    desde = utc_now() - timedelta(days=90)
    filas = db.query(
        inv_models.Producto.categoria_id,
        func.coalesce(func.sum(case(
            (models.DetalleVenta.cantidad > 0,
             models.DetalleVenta.subtotal * (
                 models.DetalleVenta.cantidad - func.coalesce(models.DetalleVenta.cantidad_devuelta, 0)
             ) / models.DetalleVenta.cantidad),
            else_=0,
        )), 0).label("ventas_90d"),
    ).join(
        models.DetalleVenta, models.DetalleVenta.producto_id == inv_models.Producto.id,
    ).join(
        models.Venta, models.Venta.id == models.DetalleVenta.venta_id,
    ).filter(
        inv_models.Producto.cuenta_admin_id == sucursal.cuenta_admin_id,
        inv_models.Producto.categoria_id.isnot(None),
        models.Venta.sucursal_id == sucursal.id,
        models.Venta.anulada == False,
        models.Venta.creado_en >= desde,
    ).group_by(inv_models.Producto.categoria_id).all()
    return {
        "periodo_dias": 90,
        "fuente": "subtotal neto proporcional a unidades no devueltas en detalle_ventas no anuladas; categoría actual del producto",
        "categorias": [{"categoria_id": str(row[0]), "ventas_90d": float(row[1] or 0)} for row in filas],
    }


@router.get("/pos/catalogo")
def catalogo_pos(sucursal_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    if not is_admin(current_user):
        user_sucursal = require_user_sucursal(current_user)
        if str(user_sucursal) != str(sucursal_id):
            raise HTTPException(status_code=403, detail="No autorizado para esta sucursal")
    else:
        assert_sucursal_access(current_user, sucursal_id)
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
    almacen_id = sucursal.almacen_principal_id if sucursal else None
    if not almacen_id:
        almacen_id = db.query(inv_models.Almacen.id).filter(
            inv_models.Almacen.sucursal_id == sucursal_id,
            inv_models.Almacen.esta_activo == True,
        ).order_by(inv_models.Almacen.creado_en.asc(), inv_models.Almacen.id.asc()).scalar()
    return _format_pos_catalog(db, _pos_catalog_rows(db, sucursal_id), almacen_id)


@router.get("/pos/barcode/{barcode}")
def resolver_barcode_pos(barcode: str, sucursal_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    if not is_admin(current_user):
        user_sucursal = require_user_sucursal(current_user)
        if str(user_sucursal) != str(sucursal_id):
            raise HTTPException(status_code=403, detail="No autorizado para esta sucursal")
    else:
        assert_sucursal_access(current_user, sucursal_id)
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
    almacen_id = sucursal.almacen_principal_id if sucursal else None
    if not almacen_id:
        almacen_id = db.query(inv_models.Almacen.id).filter(
            inv_models.Almacen.sucursal_id == sucursal_id,
            inv_models.Almacen.esta_activo == True,
        ).order_by(inv_models.Almacen.creado_en.asc(), inv_models.Almacen.id.asc()).scalar()
    productos = _format_pos_catalog(db, _pos_catalog_rows(db, sucursal_id, barcode=barcode), almacen_id)
    if not productos:
        raise HTTPException(status_code=404, detail="Código de barras no encontrado o no habilitado en esta tienda")
    if len(productos) != 1 or len(productos[0]["presentaciones"]) != 1:
        raise HTTPException(status_code=409, detail="Código de barras ambiguo")
    return productos[0]

@router.get("/clientes/{cliente_id}", response_model=schemas.Cliente)
def obtener_cliente(cliente_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas", "clientes", "personas"], "No autorizado: clientes_leer")
    cliente = crud.get_cliente(db, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    assert_catalog_entity_access(current_user, cliente, "cliente")
    return cliente

@router.post("/clientes", response_model=schemas.Cliente, status_code=status.HTTP_201_CREATED)
def crear_cliente(data: schemas.ClienteCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    if not _has_any_perm(current_user, ["ventas"]):
        _require_module_action(current_user, ["clientes", "personas"], "editar", "No autorizado: clientes_crear")
    data.cuenta_admin_id = get_target_cuenta_admin_id(current_user, data.cuenta_admin_id)
    cliente = crud.crear_cliente(db, data)
    background_tasks.add_task(manager.broadcast, "cliente_creado", {"cliente_id": str(cliente.id), "usuario_id": str(current_user.id)})
    return cliente

@router.put("/clientes/{cliente_id}", response_model=schemas.Cliente)
def actualizar_cliente(cliente_id: UUID, data: schemas.ClienteUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["clientes", "personas"], "editar", "No autorizado: clientes_editar")
    cliente = crud.get_cliente(db, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    assert_catalog_entity_access(current_user, cliente, "cliente")
    update_data = data.model_dump(exclude_unset=True)
    update_data.pop('cuenta_admin_id', None)
    for key, value in update_data.items():
        setattr(cliente, key, value)
    db.commit()
    db.refresh(cliente)
    background_tasks.add_task(manager.broadcast, "cliente_actualizado", {"cliente_id": str(cliente.id), "usuario_id": str(current_user.id)})
    return cliente

@router.patch("/clientes/{cliente_id}/toggle-activo", response_model=schemas.Cliente)
def toggle_cliente_activo(cliente_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["clientes", "personas"], "eliminar", "No autorizado: clientes_eliminar")
    cliente = crud.get_cliente(db, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    assert_catalog_entity_access(current_user, cliente, "cliente")
    cliente.esta_activo = not cliente.esta_activo
    db.commit()
    db.refresh(cliente)
    background_tasks.add_task(manager.broadcast, "cliente_estado_actualizado", {"cliente_id": str(cliente.id), "esta_activo": cliente.esta_activo, "usuario_id": str(current_user.id)})
    return cliente

@router.delete("/clientes/{cliente_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_cliente(cliente_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["clientes", "personas"], "eliminar", "No autorizado: clientes_eliminar")
    cliente = crud.get_cliente(db, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    assert_catalog_entity_access(current_user, cliente, "cliente")
    cliente.esta_activo = False
    db.commit()
    background_tasks.add_task(manager.broadcast, "cliente_eliminado", {"cliente_id": str(cliente_id), "usuario_id": str(current_user.id)})
    return None

@router.post("/ventas", status_code=status.HTTP_201_CREATED)
def crear_venta(data: schemas.VentaCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["cajero", "caja"], "caja_cobrar", "No autorizado: caja_cobrar")
    if not is_admin(current_user):
        data.sucursal_id = require_user_sucursal(current_user)
    else:
        assert_sucursal_access(current_user, data.sucursal_id)
    if data.almacen_id:
        assert_almacen_access(db, current_user, data.almacen_id)
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == data.sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    almacen_id = data.almacen_id or sucursal.almacen_principal_id
    almacen = db.query(inv_models.Almacen).filter(inv_models.Almacen.id == almacen_id).first() if almacen_id else None
    if not almacen or almacen.cuenta_admin_id != sucursal.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Almacén inválido para la cuenta de la venta")
    if data.cliente_id:
        cliente = db.query(models.Cliente).filter(models.Cliente.id == data.cliente_id).first()
        if not cliente or cliente.cuenta_admin_id != sucursal.cuenta_admin_id:
            raise HTTPException(status_code=400, detail="Cliente inválido para la cuenta de la venta")
    for detalle in data.detalles:
        producto = db.query(inv_models.Producto).filter(inv_models.Producto.id == detalle.producto_id).first()
        if not producto or producto.cuenta_admin_id != sucursal.cuenta_admin_id:
            raise HTTPException(status_code=400, detail="Producto inválido para la cuenta de la venta")
        if detalle.producto_principal_id:
            principal = db.query(inv_models.Producto).filter(inv_models.Producto.id == detalle.producto_principal_id).first()
            if not principal or principal.cuenta_admin_id != sucursal.cuenta_admin_id:
                raise HTTPException(status_code=400, detail="Producto principal inválido para la cuenta de la venta")
    venta = crud.crear_venta(db, data, current_user.id)
    background_tasks.add_task(manager.broadcast, "venta_creada", {"venta_id": str(venta.id)})
    for n in notificar_admins(
        db=db,
        tipo="venta",
        titulo=f"Nueva Venta #{venta.numero_nota}",
        mensaje=f"Venta de Bs. {float(venta.total):.2f} creada por {current_user.nombre_completo or current_user.nombre_usuario}",
        referencia_tipo="venta",
        referencia_id=venta.id,
    ):
        background_tasks.add_task(enviar_notificacion_ws, n)
    return {
        'id': str(venta.id),
        'numero_nota': venta.numero_nota,
        'sucursal_id': str(venta.sucursal_id),
        'almacen_id': str(venta.almacen_id) if venta.almacen_id else None,
        'usuario_id': str(venta.usuario_id),
        'cobrado_por_id': str(venta.cobrado_por_id),
        'sesion_caja_id': str(venta.sesion_caja_id) if venta.sesion_caja_id else None,
        'total_bruto': float(venta.total_bruto or venta.total),
        'total': float(venta.total),
        'descuento': float(venta.descuento) if venta.descuento else 0,
        'descuento_tipo': venta.descuento_tipo or 'bs',
        'metodo_pago': venta.metodo_pago,
        'creado_en': to_local_iso(venta.creado_en),
        'anulada': False,
    }


@router.get("/ordenes-espera", response_model=List[schemas.OrdenEnEsperaResponse])
def listar_ordenes_espera(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    ordenes = db.query(models.OrdenEnEspera).filter(
        models.OrdenEnEspera.usuario_id == current_user.id
    ).order_by(models.OrdenEnEspera.creado_en.desc()).all()

    return [
        schemas.OrdenEnEsperaResponse(
            id=o.id,
            fecha=to_local_iso(o.creado_en) or "",
            cliente=json.loads(o.cliente_payload) if o.cliente_payload else None,
            items=json.loads(o.items_payload),
            total=o.total,
            descuento=o.descuento,
            descuento_tipo=o.descuento_tipo or "bs",
            metodo_pago=o.metodo_pago or "efectivo",
            sucursal_id=o.sucursal_id,
        )
        for o in ordenes
    ]


@router.post("/ordenes-espera", response_model=schemas.OrdenEnEsperaResponse, status_code=status.HTTP_201_CREATED)
def crear_orden_espera(data: schemas.OrdenEnEsperaCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    if not data.sucursal_id:
        raise HTTPException(status_code=400, detail="La proforma debe tener una sucursal asignada")
    assert_sucursal_access(current_user, data.sucursal_id)

    orden = models.OrdenEnEspera(
        usuario_id=current_user.id,
        sucursal_id=data.sucursal_id,
        cliente_payload=json.dumps(data.cliente) if data.cliente else None,
        items_payload=json.dumps(data.items, default=str),
        total=data.total,
        descuento=data.descuento,
        descuento_tipo=data.descuento_tipo,
        metodo_pago=data.metodo_pago,
    )
    db.add(orden)
    db.commit()
    db.refresh(orden)
    background_tasks.add_task(manager.broadcast, "orden_espera_creada", {"orden_id": str(orden.id), "usuario_id": str(current_user.id), "sucursal_id": str(orden.sucursal_id) if orden.sucursal_id else None})

    return schemas.OrdenEnEsperaResponse(
        id=orden.id,
        fecha=to_local_iso(orden.creado_en) or "",
        cliente=data.cliente,
        items=data.items,
        total=orden.total,
        descuento=orden.descuento,
        descuento_tipo=orden.descuento_tipo or "bs",
        metodo_pago=orden.metodo_pago or "efectivo",
        sucursal_id=orden.sucursal_id,
    )


@router.get("/ordenes-espera/destinatarios", response_model=List[schemas.OrdenEnEsperaDestinatario])
def listar_destinatarios_orden_espera(
    orden_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    orden = db.query(models.OrdenEnEspera).filter(
        models.OrdenEnEspera.id == orden_id,
        models.OrdenEnEspera.usuario_id == current_user.id,
    ).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Proforma guardada no encontrada")
    if not orden.sucursal_id:
        raise HTTPException(status_code=400, detail="La proforma no tiene una sucursal asignada")
    assert_sucursal_access(current_user, orden.sucursal_id)
    query = db.query(Usuario).options(
        selectinload(Usuario.rol).selectinload(Rol.permisos),
        selectinload(Usuario.sucursal),
    ).filter(
        Usuario.esta_activo.is_(True),
        Usuario.sucursal_id == orden.sucursal_id,
    )
    destinatarios = []
    for usuario in query.order_by(Usuario.nombre_completo.asc().nullslast(), Usuario.nombre_usuario.asc()).all():
        rol_nombre = (usuario.rol.nombre if usuario.rol else "").lower()
        tipos = []
        if rol_nombre == "admin" or rol_nombre == "vendedor" or _has_any_perm(usuario, ["ventas"]):
            tipos.append("vendedor")
        for tipo in tipos:
            destinatarios.append({
                "id": usuario.id,
                "nombre_usuario": usuario.nombre_usuario,
                "nombre_completo": usuario.nombre_completo,
                "tipo": tipo,
                "rol_nombre": usuario.rol.nombre if usuario.rol else None,
                "sucursal_id": usuario.sucursal_id,
                "sucursal_nombre": usuario.sucursal.nombre if usuario.sucursal else None,
            })
    return destinatarios


@router.post("/ordenes-espera/{orden_id}/enviar")
def enviar_orden_espera(
    orden_id: UUID,
    data: schemas.OrdenEnEsperaEnviarRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    orden = db.query(models.OrdenEnEspera).filter(
        models.OrdenEnEspera.id == orden_id,
        models.OrdenEnEspera.usuario_id == current_user.id,
    ).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Proforma guardada no encontrada")
    if not orden.sucursal_id:
        raise HTTPException(status_code=400, detail="La proforma no tiene una sucursal asignada")
    assert_sucursal_access(current_user, orden.sucursal_id)
    destino = db.query(Usuario).options(selectinload(Usuario.rol).selectinload(Rol.permisos)).filter(
        Usuario.id == data.usuario_destino_id,
        Usuario.esta_activo.is_(True),
    ).first()
    if not destino:
        raise HTTPException(status_code=404, detail="Usuario destino no encontrado")
    _assert_orden_destino_same_sucursal(orden, destino)
    tipo = (data.tipo_destino or "").lower().strip()
    if tipo == "vendedor":
        if not _has_any_perm(destino, ["ventas"]):
            raise HTTPException(status_code=400, detail="El usuario destino no tiene permiso de ventas")
        orden.usuario_id = destino.id
        db.commit()
        background_tasks.add_task(manager.broadcast, "orden_espera_enviada", {"orden_id": str(orden.id), "usuario_origen_id": str(current_user.id), "usuario_destino_id": str(destino.id), "tipo_destino": "vendedor", "sucursal_id": str(orden.sucursal_id) if orden.sucursal_id else None})
        return {"success": True, "tipo_destino": "vendedor", "orden_id": str(orden.id)}
    raise HTTPException(status_code=400, detail="Destino inválido")


@router.delete("/ordenes-espera/{orden_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_orden_espera(orden_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    orden = db.query(models.OrdenEnEspera).filter(
        models.OrdenEnEspera.id == orden_id,
        models.OrdenEnEspera.usuario_id == current_user.id,
    ).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden en espera no encontrada")
    sucursal_id = orden.sucursal_id
    db.delete(orden)
    db.commit()
    background_tasks.add_task(manager.broadcast, "orden_espera_eliminada", {"orden_id": str(orden_id), "usuario_id": str(current_user.id), "sucursal_id": str(sucursal_id) if sucursal_id else None})
    return None


@router.get("/ventas")
def listar_ventas(
    skip: int = 0, 
    limit: int = 100,
    sucursal_id: Optional[UUID] = None,
    fecha_inicio: str = None,
    fecha_fin: str = None,
    search: str = None,
    db: Session = Depends(get_db), 
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas_leer")
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        if sucursal_id:
            sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
            if not sucursal:
                raise HTTPException(status_code=404, detail="Sucursal no encontrada")
            assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    else:
        if sucursal_id and sucursal_id != current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede consultar ventas de su sucursal asignada")
        sucursal_id = require_user_sucursal(current_user)
    query = db.query(models.Venta).options(
        selectinload(models.Venta.cliente),
        selectinload(models.Venta.usuario),
        selectinload(models.Venta.cobrado_por),
        selectinload(models.Venta.detalles),
        selectinload(models.Venta.reversion),
    )
    if sucursal_id:
        query = query.filter(models.Venta.sucursal_id == sucursal_id)
    elif not is_superadmin(current_user):
        query = query.join(inv_models.Sucursal, models.Venta.sucursal_id == inv_models.Sucursal.id).filter(inv_models.Sucursal.cuenta_admin_id == require_user_cuenta_admin(current_user))
    if fecha_inicio:
        local_start, _ = local_to_utc_range(fecha_inicio)
        query = query.filter(models.Venta.creado_en >= local_start)
    if fecha_fin:
        _, local_end = local_to_utc_range(fecha_fin)
        query = query.filter(models.Venta.creado_en < local_end)
    if search and search.strip():
        terminos = search_terms(search)
        if len(terminos) == 1 and terminos[0].isdecimal() and len(terminos[0]) <= 10:
            query = query.filter(models.Venta.numero_nota == int(terminos[0]))
        elif terminos:
            query = query.outerjoin(models.Cliente).filter(and_(*[
                or_(
                    contains_text_without_accents(models.Cliente.nombre_completo, termino),
                    models.Venta.numero_nota == int(termino)
                    if termino.isdecimal() and len(termino) <= 10
                    else False,
                    models.Venta.detalles.any(or_(
                        contains_text_without_accents(models.DetalleVenta.producto_nombre_snapshot, termino),
                        contains_text_without_accents(models.DetalleVenta.producto_codigo_snapshot, termino),
                    )),
                )
                for termino in terminos
            ]))
    else:
        query = query.outerjoin(models.Cliente)
    
    total = query.count()
    limit = _clamp_limit(limit)
    ventas_raw = query.order_by(models.Venta.numero_nota.desc()).offset(skip).limit(limit).all()
    
    result_ventas = []
    for v in ventas_raw:
        item = {
            'id': str(v.id),
            'numero_nota': v.numero_nota,
            'total': float(v.total),
            'total_devuelto': sum(float(d.cantidad_devuelta or 0) * float(d.precio_unitario or 0) for d in v.detalles),
            'tiene_devolucion': any(float(d.cantidad_devuelta or 0) > 0 for d in v.detalles),
            'metodo_pago': v.metodo_pago,
            'descuento': float(v.descuento) if v.descuento else 0,
            'descuento_tipo': v.descuento_tipo or 'bs',
            'anulada': v.anulada or False,
            'creado_en': to_local_iso(v.creado_en),
            'sucursal_id': str(v.sucursal_id) if v.sucursal_id else None,
            'venta_original_id': str(v.venta_original_id) if v.venta_original_id else None,
        }
        if v.reversion:
            item['reversion'] = {
                'id': str(v.reversion.id),
                'tipo': v.reversion.tipo,
                'estado': v.reversion.estado,
                'numero_operacion': v.reversion.numero_operacion,
                'creado_en': to_local_iso(v.reversion.creado_en),
                'venta_corregida_id': str(v.reversion.venta_corregida_id) if v.reversion.venta_corregida_id else None,
            }
        elif v.venta_original_id:
            item['es_venta_corregida'] = True
        if v.cliente:
            item['cliente_nombre'] = v.cliente.nombre_completo
            item['cliente_nit'] = v.cliente.nit or ''
        if v.usuario:
            item['usuario_nombre'] = v.usuario.nombre_usuario
            item['usuario_nombre_completo'] = getattr(v.usuario, 'nombre_completo', None) or v.usuario.nombre_usuario
        if v.cobrado_por:
            item['cajero_nombre'] = v.cobrado_por.nombre_usuario
            item['cajero_nombre_completo'] = getattr(v.cobrado_por, 'nombre_completo', None) or v.cobrado_por.nombre_usuario
        result_ventas.append(item)
    
    return {
        'ventas': result_ventas,
        'total': total,
        'total_ventas': sum(float(v.total) for v in ventas_raw)
    }

@router.get("/ventas/{venta_id}/detalles", response_model=List[schemas.DetalleVenta])
def obtener_detalles_venta(venta_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas_leer")
    assert_venta_access(db, current_user, venta_id)
    return db.query(models.DetalleVenta).filter(models.DetalleVenta.venta_id == venta_id).all()

@router.get("/ventas/{venta_id}", response_model=schemas.VentaConDetalles)
def obtener_venta(venta_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas_leer")
    venta = db.query(models.Venta).options(
        selectinload(models.Venta.detalles).selectinload(models.DetalleVenta.producto),
        selectinload(models.Venta.cliente),
        selectinload(models.Venta.usuario),
        selectinload(models.Venta.cobrado_por),
    ).filter(models.Venta.id == venta_id).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    assert_venta_access(db, current_user, venta_id)
    
    result = {
        **schemas.Venta.model_validate(venta).model_dump(),
        'creado_en': to_local_iso(venta.creado_en),
        'detalles': [],
    }
    
    # Enrich detalles with product info
    for d in venta.detalles:
        detalle_dict = schemas.DetalleVenta.model_validate(d).model_dump()
        if d.producto:
            detalle_dict['producto_nombre'] = d.producto.nombre
            detalle_dict['producto_codigo'] = d.producto.codigo
        result['detalles'].append(detalle_dict)
    
    if venta.cliente:
        result['cliente_nombre'] = venta.cliente.nombre_completo
        result['cliente_nit'] = venta.cliente.nit
    
    if venta.usuario:
        result['usuario_nombre'] = venta.usuario.nombre_usuario
        result['usuario_nombre_completo'] = getattr(venta.usuario, 'nombre_completo', None) or venta.usuario.nombre_usuario
    if venta.cobrado_por:
        result['cajero_nombre'] = venta.cobrado_por.nombre_usuario
        result['cajero_nombre_completo'] = getattr(venta.cobrado_por, 'nombre_completo', None) or venta.cobrado_por.nombre_usuario
    
    result['subtotal'] = float(sum((d.subtotal or Decimal("0")) for d in venta.detalles))
    
    result['venta_original_id'] = str(venta.venta_original_id) if venta.venta_original_id else None
    if venta.reversion:
        result['reversion'] = {
            'id': str(venta.reversion.id),
            'tipo': venta.reversion.tipo,
            'estado': venta.reversion.estado,
            'numero_operacion': venta.reversion.numero_operacion,
            'motivo': venta.reversion.motivo,
            'creado_en': to_local_iso(venta.reversion.creado_en),
            'usuario_nombre': venta.reversion.usuario.nombre_usuario if venta.reversion.usuario else None,
            'venta_corregida_id': str(venta.reversion.venta_corregida_id) if venta.reversion.venta_corregida_id else None,
            'venta_corregida_numero_nota': venta.reversion.venta_corregida.numero_nota if venta.reversion.venta_corregida else None,
        }
    elif venta.venta_original_id:
        result['es_venta_corregida'] = True

    return result

@router.post("/ventas/{venta_id}/anular")
def anular_venta(
    venta_id: UUID,
    body: schemas.AnularVentaRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    venta = assert_venta_access(db, current_user, venta_id)
    _require_module_action(current_user, ["caja", "cajero"], "caja_cobrar", "No autorizado: caja_cobrar")
    solicitud = None
    if _has_any_perm(current_user, ["ventas"]) and _has_any_perm(current_user, ["ventas_anular"]):
        if body.solicitud_id:
            solicitud = _get_approved_sale_request(db, current_user, body.solicitud_id, venta_id, ["anulacion_venta", "correccion_venta"])
    else:
        solicitud = _get_approved_sale_request(db, current_user, body.solicitud_id, venta_id, ["anulacion_venta", "correccion_venta"])

    if venta.anulada:
        raise HTTPException(status_code=400, detail="La venta ya está anulada")

    if venta.venta_original_id:
        raise HTTPException(status_code=400, detail="No se puede anular una venta corregida; procese la anulación sobre la venta original")

    if venta.sesion_caja_id:
        sesion = db.query(models.SesionCaja).filter(models.SesionCaja.id == venta.sesion_caja_id).first()
        tiene_efectivo = any((p.metodo_pago or "").lower() == "efectivo" for p in venta.pagos)
        if sesion and sesion.estado == "cerrada" and tiene_efectivo:
            # La política de reversión registra un egreso compensatorio en la sesión abierta actual.
            sesion_abierta = crud._sesion_caja_abierta(db, venta.sucursal_id, current_user.id)
            if not sesion_abierta:
                raise HTTPException(
                    status_code=400,
                    detail="No se puede anular esta venta porque el turno de caja donde se realizó ya fue cerrado y afectó efectivo. Debe abrir la caja (iniciar turno) para registrar la reversión."
                )

    reversion = crud.reversar_venta(
        db,
        venta_id=venta_id,
        tipo="anulacion",
        motivo=body.motivo,
        usuario_id=current_user.id,
        solicitud_id=solicitud.id if solicitud else None,
    )
    _mark_request_executed(solicitud, current_user, background_tasks)

    for n in notificar_admins(
        db=db,
        tipo="venta_anulada",
        titulo=f"Venta #{venta.numero_nota} Anulada",
        mensaje=f"Venta de Bs. {float(venta.total):.2f} anulada por {current_user.nombre_completo or current_user.nombre_usuario}. Motivo: {body.motivo}",
        referencia_tipo="venta",
        referencia_id=venta.id,
    ):
        background_tasks.add_task(enviar_notificacion_ws, n)

    background_tasks.add_task(manager.broadcast, "venta_anulada", {"venta_id": str(venta.id), "sucursal_id": str(venta.sucursal_id), "almacen_id": str(venta.almacen_id)})
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "venta_anulada", "venta_id": str(venta.id)})

    return {"success": True, "mensaje": f"Venta #{venta.numero_nota} anulada correctamente", "reversion_id": str(reversion.id), "numero_operacion": reversion.numero_operacion}


@router.post("/ventas/{venta_id}/corregir")
def corregir_venta(
    venta_id: UUID,
    body: schemas.CorregirVentaRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["caja", "cajero"], "caja_cobrar", "No autorizado: caja_cobrar")
    venta = assert_venta_access(db, current_user, venta_id)
    solicitud = None
    if _has_any_perm(current_user, ["ventas"]) and _has_any_perm(current_user, ["ventas_anular"]):
        if body.solicitud_id:
            solicitud = _get_approved_sale_request(db, current_user, body.solicitud_id, venta_id, ["correccion_venta"])
    else:
        solicitud = _get_approved_sale_request(db, current_user, body.solicitud_id, venta_id, ["correccion_venta"])

    if venta.anulada:
        raise HTTPException(status_code=400, detail="La venta ya está anulada")
    if venta.venta_original_id:
        raise HTTPException(status_code=400, detail="No se puede corregir una venta corregida; procese la corrección sobre la venta original")

    # Validaciones de la nueva venta (misma sucursal/almacén de la original, caja abierta).
    if body.venta.sucursal_id != venta.sucursal_id:
        raise HTTPException(status_code=400, detail="La venta corregida debe pertenecer a la misma sucursal")
    sesion_abierta = crud._sesion_caja_abierta(db, venta.sucursal_id, current_user.id)
    if not sesion_abierta:
        raise HTTPException(
            status_code=400,
            detail="Debe abrir la caja (iniciar turno) antes de procesar la corrección de la venta."
        )
    body.venta.almacen_id = venta.almacen_id

    reversion, nueva_venta = crud.corregir_venta(
        db,
        venta_id=venta_id,
        motivo=body.motivo,
        data=body.venta,
        usuario_id=current_user.id,
        solicitud_id=solicitud.id if solicitud else None,
    )
    _mark_request_executed(solicitud, current_user, background_tasks)

    for n in notificar_admins(
        db=db,
        tipo="venta_corregida",
        titulo=f"Venta #{venta.numero_nota} Corregida",
        mensaje=f"Venta de Bs. {float(venta.total):.2f} corregida por {current_user.nombre_completo or current_user.nombre_usuario}; nueva venta N° {nueva_venta.numero_nota}. Motivo: {body.motivo}",
        referencia_tipo="venta",
        referencia_id=venta.id,
    ):
        background_tasks.add_task(enviar_notificacion_ws, n)

    background_tasks.add_task(manager.broadcast, "venta_anulada", {"venta_id": str(venta.id), "sucursal_id": str(venta.sucursal_id), "almacen_id": str(venta.almacen_id)})
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "venta_anulada", "venta_id": str(venta.id)})

    return {
        "success": True,
        "mensaje": f"Venta #{venta.numero_nota} corregida; nueva venta #{nueva_venta.numero_nota}",
        "reversion_id": str(reversion.id),
        "venta_corregida_id": str(nueva_venta.id),
        "venta_corregida_numero_nota": nueva_venta.numero_nota,
    }


@router.post("/ventas/{venta_id}/intercambio")
def crear_intercambio_venta(
    venta_id: UUID,
    body: schemas.IntercambioVentaRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["caja", "cajero"], "caja_cobrar", "No autorizado: caja_cobrar")
    venta = assert_venta_access(db, current_user, venta_id)
    solicitud = None
    if _has_any_perm(current_user, ["ventas"]) and _has_any_perm(current_user, ["ventas_devolucion"]):
        if body.solicitud_id:
            solicitud = _get_approved_sale_request(db, current_user, body.solicitud_id, venta_id, ["devolucion_venta"])
    else:
        solicitud = _get_approved_sale_request(db, current_user, body.solicitud_id, venta_id, ["devolucion_venta"])

    if venta.anulada:
        raise HTTPException(status_code=400, detail="No se puede procesar un intercambio sobre una venta anulada")

    if body.venta_nueva.sucursal_id != venta.sucursal_id:
        raise HTTPException(status_code=400, detail="La venta de reemplazo debe pertenecer a la misma sucursal")
    sesion_abierta = crud._sesion_caja_abierta(db, venta.sucursal_id, current_user.id)
    if not sesion_abierta:
        raise HTTPException(
            status_code=400,
            detail="Debe abrir la caja (iniciar turno) antes de procesar el intercambio."
        )
    body.venta_nueva.almacen_id = venta.almacen_id
    body.devolucion.venta_id = venta_id
    body.devolucion.sucursal_id = venta.sucursal_id

    devolucion, venta_nueva, sobrante = crud.crear_intercambio(
        db,
        motivo=body.motivo,
        devolucion_data=body.devolucion,
        venta_nueva_data=body.venta_nueva,
        usuario_id=current_user.id,
        solicitud_id=solicitud.id if solicitud else None,
    )
    _mark_request_executed(solicitud, current_user, background_tasks)

    for n in notificar_admins(
        db=db,
        tipo="venta_intercambio",
        titulo=f"Intercambio sobre venta #{venta.numero_nota}",
        mensaje=f"Devolución #{devolucion.numero_nota} (Bs. {float(devolucion.total):.2f}) e intercambio por venta nueva #{venta_nueva.numero_nota} (Bs. {float(venta_nueva.total):.2f}), procesado por {current_user.nombre_completo or current_user.nombre_usuario}. Motivo: {body.motivo}",
        referencia_tipo="venta",
        referencia_id=venta.id,
    ):
        background_tasks.add_task(enviar_notificacion_ws, n)

    background_tasks.add_task(manager.broadcast, "devolucion_creada", {"devolucion_id": str(devolucion.id)})
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "intercambio", "venta_id": str(venta.id)})

    return {
        "success": True,
        "mensaje": f"Intercambio procesado: devolución #{devolucion.numero_nota}, venta #{venta_nueva.numero_nota}",
        "devolucion_id": str(devolucion.id),
        "venta_intercambio_id": str(venta_nueva.id),
        "venta_intercambio_numero_nota": venta_nueva.numero_nota,
        "credito_aplicado": float(venta_nueva.credito_intercambio_aplicado or 0),
        "diferencia_devuelta_efectivo": float(sobrante) if sobrante > 0 else 0,
    }

# === SESIONES DE CAJA ===
@router.post("/sesiones-caja", response_model=schemas.SesionCajaSchema, status_code=status.HTTP_201_CREATED)
def abrir_caja(data: schemas.SesionCajaCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["caja"], "caja_abrir", "No autorizado: caja_abrir")
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == data.sucursal_id).first()
        if not sucursal:
            raise HTTPException(status_code=404, detail="Sucursal no encontrada")
        assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    else:
        if not current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="El usuario no tiene sucursal asignada")
        if current_user.sucursal_id != data.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede abrir caja en su sucursal asignada")
    existe = crud.get_sesion_caja_abierta(db, data.sucursal_id, current_user.id)
    if existe:
        raise HTTPException(status_code=400, detail="Ya tiene una sesión de caja abierta en esta sucursal")
    
    sesion = crud.abrir_sesion_caja(db, data, current_user.id)
    background_tasks.add_task(manager.broadcast, "caja_abierta", {"sesion_id": str(sesion.id), "sucursal_id": str(sesion.sucursal_id), "usuario_id": str(sesion.usuario_id)})
    return {
        "id": sesion.id,
        "usuario_id": sesion.usuario_id,
        "sucursal_id": sesion.sucursal_id,
        "apertura_en": to_local_iso(sesion.apertura_en),
        "cierre_en": None,
        "monto_apertura": float(sesion.monto_apertura),
        "monto_real": None,
        "estado": sesion.estado,
        "nota_cierre": None,
        "sucursal_nombre": None,
        "usuario_nombre": current_user.nombre_usuario
    }

@router.get("/sesiones-caja/activa", response_model=schemas.SesionCajaSchema | None)
def sesion_activa(sucursal_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    assert_sucursal_access(current_user, sucursal_id)
    sesion = crud.get_sesion_caja_abierta(db, sucursal_id, current_user.id)
    if not sesion:
        return None
    return {
        "id": sesion.id,
        "usuario_id": sesion.usuario_id,
        "sucursal_id": sesion.sucursal_id,
        "apertura_en": to_local_iso(sesion.apertura_en),
        "cierre_en": None,
        "monto_apertura": float(sesion.monto_apertura),
        "monto_real": None,
        "estado": sesion.estado,
        "nota_cierre": None,
        "sucursal_nombre": sesion.sucursal.nombre if sesion.sucursal else None,
        "usuario_nombre": sesion.usuario.nombre_usuario if sesion.usuario else None,
        "usuario_nombre_completo": getattr(sesion.usuario, 'nombre_completo', None) or (sesion.usuario.nombre_usuario if sesion.usuario else None),
    }

@router.get("/sesiones-caja/activas", response_model=List[schemas.SesionCajaSchema])
def sesiones_activas(sucursal_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    assert_sucursal_access(current_user, sucursal_id)
    sesiones = crud.get_sesiones_caja_abiertas(db, sucursal_id)
    resultado = []
    for sesion in sesiones:
        resultado.append({
            "id": sesion.id,
            "usuario_id": sesion.usuario_id,
            "sucursal_id": sesion.sucursal_id,
            "apertura_en": to_local_iso(sesion.apertura_en),
            "cierre_en": None,
            "monto_apertura": float(sesion.monto_apertura),
            "monto_real": None,
            "estado": sesion.estado,
            "nota_cierre": None,
            "sucursal_nombre": sesion.sucursal.nombre if sesion.sucursal else None,
            "usuario_nombre": sesion.usuario.nombre_usuario if sesion.usuario else None,
            "usuario_nombre_completo": getattr(sesion.usuario, 'nombre_completo', None) or (sesion.usuario.nombre_usuario if sesion.usuario else None),
        })
    return resultado

def _calcular_resumen_caja(db: Session, sesion_id: UUID) -> dict:
    por_metodo = crud.calcular_ingresos_por_metodo(db, sesion_id)
    total_ventas = db.query(models.Venta).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False
    ).count()
    movimientos = db.query(models.MovimientoCaja).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).all()
    total_egresos = sum(m.monto for m in movimientos if m.tipo == 'egreso')
    ingresos_manuales = sum(m.monto for m in movimientos if m.tipo == 'ingreso')
    return {
        "ingresos_efectivo": float(por_metodo.get('efectivo', Decimal("0")) + ingresos_manuales),
        "ingresos_transferencia": float(por_metodo.get('transferencia', Decimal("0"))),
        "ingresos_qr": float(por_metodo.get('qr', Decimal("0"))),
        "ingresos_tarjeta": float(por_metodo.get('tarjeta', Decimal("0"))),
        "egresos": float(total_egresos),
        "total_ventas": total_ventas,
    }

@router.get("/sesiones-caja/activas-resumen", response_model=List[schemas.SesionCajaConResumen])
def sesiones_activas_con_resumen(sucursal_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    assert_sucursal_access(current_user, sucursal_id)
    sesiones = crud.get_sesiones_caja_abiertas(db, sucursal_id)
    resultado = []
    for sesion in sesiones:
        resumen_data = _calcular_resumen_caja(db, sesion.id)
        apertura = float(sesion.monto_apertura)
        efectivo_esperado = apertura + resumen_data["ingresos_efectivo"] - resumen_data["egresos"]
        resultado.append({
            "id": sesion.id,
            "usuario_id": sesion.usuario_id,
            "sucursal_id": sesion.sucursal_id,
            "apertura_en": to_local_iso(sesion.apertura_en),
            "cierre_en": None,
            "monto_apertura": apertura,
            "monto_real": None,
            "estado": sesion.estado,
            "nota_cierre": None,
            "sucursal_nombre": sesion.sucursal.nombre if sesion.sucursal else None,
            "usuario_nombre": sesion.usuario.nombre_usuario if sesion.usuario else None,
            "usuario_nombre_completo": getattr(sesion.usuario, 'nombre_completo', None) or (sesion.usuario.nombre_usuario if sesion.usuario else None),
            "resumen": {
                "monto_apertura": apertura,
                "ingresos_efectivo": resumen_data["ingresos_efectivo"],
                "ingresos_transferencia": resumen_data["ingresos_transferencia"],
                "ingresos_qr": resumen_data["ingresos_qr"],
                "ingresos_tarjeta": resumen_data["ingresos_tarjeta"],
                "egresos": resumen_data["egresos"],
                "efectivo_esperado": efectivo_esperado,
                "total_ventas": resumen_data["total_ventas"],
            },
        })
    return resultado

@router.post("/sesiones-caja/{sesion_id}/cerrar", response_model=schemas.SesionCajaSchema)
def cerrar_caja(sesion_id: UUID, data: schemas.CierreCajaSchema, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["caja"], "caja_cerrar", "No autorizado: caja_cerrar")
    assert_sesion_caja_access(db, current_user, sesion_id)
    sesion_abierta = db.query(models.SesionCaja).filter(models.SesionCaja.id == sesion_id).first()
    if not sesion_abierta or sesion_abierta.estado != "abierta":
        raise HTTPException(status_code=400, detail="Sesión de caja no encontrada o ya está cerrada")
    resumen_data = _calcular_resumen_caja(db, sesion_id)
    efectivo_esperado = (
        Decimal(str(sesion_abierta.monto_apertura))
        + Decimal(str(resumen_data["ingresos_efectivo"]))
        - Decimal(str(resumen_data["egresos"]))
    ).quantize(Decimal("0.01"))
    arqueo = data.arqueo.model_dump() if data.arqueo else None
    sesion = crud.cerrar_sesion_caja(
        db,
        sesion_id,
        Decimal(str(data.monto_real)),
        data.nota,
        arqueo=arqueo,
        efectivo_esperado=efectivo_esperado,
        usuario_arqueo_id=current_user.id,
    )
    if not sesion:
        raise HTTPException(status_code=400, detail="Sesión de caja no encontrada o ya está cerrada")
    
    background_tasks.add_task(manager.broadcast, "caja_cerrada", {"sesion_id": str(sesion.id), "sucursal_id": str(sesion.sucursal_id), "usuario_id": str(sesion.usuario_id)})
    return {
        "id": sesion.id,
        "usuario_id": sesion.usuario_id,
        "sucursal_id": sesion.sucursal_id,
        "apertura_en": to_local_iso(sesion.apertura_en),
        "cierre_en": to_local_iso(sesion.cierre_en),
        "monto_apertura": float(sesion.monto_apertura),
        "monto_real": float(sesion.monto_real) if sesion.monto_real else None,
        "estado": sesion.estado,
        "nota_cierre": sesion.nota_cierre,
        "sucursal_nombre": sesion.sucursal.nombre if sesion.sucursal else None,
        "usuario_nombre": sesion.usuario.nombre_usuario if sesion.usuario else None,
        "usuario_nombre_completo": getattr(sesion.usuario, 'nombre_completo', None) or (sesion.usuario.nombre_usuario if sesion.usuario else None),
    }

# === MOVIMIENTOS DE CAJA ===
@router.post("/movimientos-caja", response_model=schemas.MovimientoCaja, status_code=status.HTTP_201_CREATED)
def crear_movimiento(data: schemas.MovimientoCajaCreate, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["caja"], "caja_abrir", "No autorizado: caja_abrir")
    sesion = db.query(models.SesionCaja).filter(
        models.SesionCaja.id == data.sesion_caja_id,
        models.SesionCaja.estado == "abierta"
    ).first()
    if not sesion:
        raise HTTPException(status_code=400, detail="Sesión de caja no encontrada o cerrada")
    assert_sucursal_access(current_user, sesion.sucursal_id)
    
    movimiento = models.MovimientoCaja(
        sesion_caja_id=data.sesion_caja_id,
        tipo=data.tipo,
        monto=data.monto,
        concepto=data.concepto,
        comprobante=data.comprobante,
        usuario_id=current_user.id
    )
    db.add(movimiento)
    db.commit()
    db.refresh(movimiento)
    return movimiento


def _require_cash_movement_editor(user: Usuario) -> None:
    # Editar un asiento afecta el arqueo, por eso no basta el permiso operativo
    # que permite registrar ingresos/egresos: se limita a roles administradores.
    if not (is_admin(user) or is_superadmin(user)):
        raise HTTPException(status_code=403, detail="Solo administradores autorizados pueden corregir movimientos de caja")
    _require_module_action(user, ["caja"], "caja_abrir", "No autorizado: caja_abrir")


def _movimiento_caja_response(movimiento: models.MovimientoCaja) -> dict:
    auditorias = sorted(movimiento.auditorias or [], key=lambda row: row.creado_en)
    return {
        "id": movimiento.id,
        "sesion_caja_id": movimiento.sesion_caja_id,
        "tipo": movimiento.tipo,
        "monto": movimiento.monto,
        "concepto": movimiento.concepto,
        "comprobante": movimiento.comprobante,
        "usuario_id": movimiento.usuario_id,
        "usuario_nombre": (movimiento.usuario.nombre_completo or movimiento.usuario.nombre_usuario) if movimiento.usuario else None,
        "created_at": movimiento.created_at,
        "auditorias": [{
            "id": row.id,
            "usuario_id": row.usuario_id,
            "usuario_nombre": (row.usuario.nombre_completo or row.usuario.nombre_usuario) if row.usuario else None,
            "motivo": row.motivo,
            "valores_anteriores": row.valores_anteriores,
            "valores_nuevos": row.valores_nuevos,
            "creado_en": row.creado_en,
        } for row in auditorias],
    }


def _resumir_flujo_movimientos_caja(movimientos: list[models.MovimientoCaja]) -> dict[str, Decimal]:
    ingresos = sum((Decimal(str(m.monto)) for m in movimientos if m.tipo == "ingreso"), Decimal("0"))
    egresos = sum((Decimal(str(m.monto)) for m in movimientos if m.tipo == "egreso"), Decimal("0"))
    return {"ingresos_manuales": ingresos, "egresos": egresos, "flujo_neto_manual": ingresos - egresos}


def _calcular_resumen_financiero_z(
    total_ventas: Decimal,
    total_devoluciones: Decimal,
    pagos_por_metodo: dict[str, Decimal],
    movimientos: list[models.MovimientoCaja],
    monto_apertura: Decimal,
) -> dict:
    flujo = _resumir_flujo_movimientos_caja(movimientos)
    ingresos_efectivo = Decimal(str(pagos_por_metodo.get("efectivo", 0)))
    return {
        "total_ventas": total_ventas,
        "total_devoluciones": total_devoluciones,
        "total_neto": max(Decimal("0"), total_ventas - total_devoluciones),
        "flujo_movimientos": flujo,
        # El reembolso efectivo ya figura como egreso del turno donde se pagó.
        "efectivo_esperado": monto_apertura + ingresos_efectivo + flujo["ingresos_manuales"] - flujo["egresos"],
    }


@router.put("/movimientos-caja/{movimiento_id}", response_model=schemas.MovimientoCaja)
def corregir_movimiento_caja(
    movimiento_id: UUID,
    data: schemas.MovimientoCajaUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_cash_movement_editor(current_user)
    movimiento = db.query(models.MovimientoCaja).filter(
        models.MovimientoCaja.id == movimiento_id,
    ).with_for_update().first()
    if not movimiento:
        raise HTTPException(status_code=404, detail="Movimiento de caja no encontrado")
    assert_sesion_caja_access(db, current_user, movimiento.sesion_caja_id)
    db.query(models.SesionCaja).filter(
        models.SesionCaja.id == movimiento.sesion_caja_id,
    ).with_for_update().one()

    motivo = data.motivo.strip()
    concepto = data.concepto.strip()
    comprobante = data.comprobante.strip() if data.comprobante else None
    monto = Decimal(str(data.monto)).quantize(Decimal("0.01"))
    if len(motivo) < 3 or not concepto or monto <= 0:
        raise HTTPException(status_code=400, detail="Indique un motivo, concepto y monto válidos")

    anteriores = {
        "tipo": movimiento.tipo,
        "monto": str(Decimal(str(movimiento.monto)).quantize(Decimal("0.01"))),
        "concepto": movimiento.concepto,
        "comprobante": movimiento.comprobante,
    }
    nuevos = {
        "tipo": data.tipo,
        "monto": str(monto),
        "concepto": concepto,
        "comprobante": comprobante,
    }
    if anteriores == nuevos:
        raise HTTPException(status_code=400, detail="No hay cambios para guardar")

    movimiento.tipo = data.tipo
    movimiento.monto = monto
    movimiento.concepto = concepto
    movimiento.comprobante = comprobante
    db.add(models.MovimientoCajaAuditoria(
        movimiento_caja_id=movimiento.id,
        usuario_id=current_user.id,
        motivo=motivo,
        valores_anteriores=anteriores,
        valores_nuevos=nuevos,
    ))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    movimiento = db.query(models.MovimientoCaja).options(
        selectinload(models.MovimientoCaja.auditorias).selectinload(models.MovimientoCajaAuditoria.usuario),
    ).filter(models.MovimientoCaja.id == movimiento.id).one()
    return _movimiento_caja_response(movimiento)

@router.get("/movimientos-caja/{sesion_id}", response_model=List[schemas.MovimientoCaja])
def listar_movimientos(sesion_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    assert_sesion_caja_access(db, current_user, sesion_id)
    rows = db.query(models.MovimientoCaja).options(
        selectinload(models.MovimientoCaja.auditorias).selectinload(models.MovimientoCajaAuditoria.usuario),
    ).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).order_by(models.MovimientoCaja.created_at.desc()).all()
    return [_movimiento_caja_response(row) for row in rows]


# === REPORTE Z / CIERRE DE CAJA ===
@router.get("/sesiones-caja/{sesion_id}/reporte-z", response_model=schemas.ReporteZResponse)
def obtener_reporte_z(sesion_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    sesion = assert_sesion_caja_access(db, current_user, sesion_id)

    # Obtener ventas de la sesión con detalles
    ventas = db.query(models.Venta).options(
        selectinload(models.Venta.detalles).selectinload(models.DetalleVenta.producto),
        selectinload(models.Venta.usuario),
        selectinload(models.Venta.cobrado_por),
    ).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False
    ).order_by(models.Venta.numero_nota.asc()).all()

    # Obtener movimientos manuales
    movimientos = db.query(models.MovimientoCaja).options(
        selectinload(models.MovimientoCaja.usuario),
        selectinload(models.MovimientoCaja.auditorias).selectinload(models.MovimientoCajaAuditoria.usuario),
    ).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).order_by(models.MovimientoCaja.created_at.asc()).all()

    # Calcular resumen de ventas (por pago real, no por venta completa)
    por_metodo = crud.calcular_ingresos_por_metodo(db, sesion_id)
    ingresos_efectivo = por_metodo.get('efectivo', Decimal("0"))
    ingresos_qr = por_metodo.get('qr', Decimal("0"))
    ingresos_transferencia = por_metodo.get('transferencia', Decimal("0"))
    ingresos_tarjeta = por_metodo.get('tarjeta', Decimal("0"))
    total_general = sum((Decimal(str(v.total)) for v in ventas), Decimal("0"))

    # Net product totals are calculated below after applying partial returns.

    devoluciones = db.query(models.Devolucion).options(
        selectinload(models.Devolucion.venta),
        selectinload(models.Devolucion.usuario),
        selectinload(models.Devolucion.pagos),
        selectinload(models.Devolucion.detalles),
    ).join(
        models.Venta, models.Venta.id == models.Devolucion.venta_id,
    ).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Devolucion.anulada == False,
    ).order_by(models.Devolucion.creado_en.asc()).all()
    devoluciones_por_metodo: dict[str, Decimal] = {}
    total_devoluciones = Decimal("0")
    devoluciones_linea: dict[UUID, tuple[Decimal, Decimal]] = {}
    for devolucion in devoluciones:
        total_devoluciones += Decimal(str(devolucion.total or 0))
        for pago in devolucion.pagos:
            metodo = (pago.metodo_pago or "otro").lower()
            devoluciones_por_metodo[metodo] = devoluciones_por_metodo.get(metodo, Decimal("0")) + Decimal(str(pago.monto or 0))
        for detalle_dev in devolucion.detalles:
            cantidad, monto = devoluciones_linea.get(detalle_dev.detalle_venta_id, (Decimal("0"), Decimal("0")))
            devoluciones_linea[detalle_dev.detalle_venta_id] = (
                cantidad + Decimal(str(detalle_dev.cantidad or 0)),
                monto + Decimal(str(detalle_dev.subtotal or 0)),
            )

    productos_por_id: dict[UUID, dict] = {}
    for venta in ventas:
        for detalle in venta.detalles:
            cantidad = Decimal(str(detalle.cantidad or 0))
            devuelta, monto_devuelto = devoluciones_linea.get(detalle.id, (Decimal("0"), Decimal("0")))
            devuelta = min(cantidad, max(Decimal("0"), devuelta))
            subtotal = Decimal(str(detalle.subtotal or 0))
            monto_devuelto = min(subtotal, max(Decimal("0"), monto_devuelto))
            fila = productos_por_id.setdefault(detalle.producto_id, {
                "nombre": detalle.producto.nombre if detalle.producto else (detalle.producto_nombre_snapshot or "N/A"),
                "cantidad": Decimal("0"), "subtotal": Decimal("0"),
            })
            fila["cantidad"] += cantidad - devuelta
            fila["subtotal"] += subtotal - monto_devuelto
    productos_consolidados = [
        schemas.ProductoConsolidadoSchema(
            producto_nombre=fila["nombre"],
            cantidad_total=float(fila["cantidad"]),
            subtotal_total=float(fila["subtotal"]),
        )
        for fila in sorted(productos_por_id.values(), key=lambda row: row["subtotal"], reverse=True)
        if fila["cantidad"] > 0 or fila["subtotal"] > 0
    ]

    # Convertir ventas a tickets CON detalles anidados
    tickets = []
    for v in ventas:
        ticket_detalles = []
        total_devuelto_ticket = Decimal("0")
        for detalle in v.detalles:
            cantidad_devuelta, monto_devuelto = devoluciones_linea.get(detalle.id, (Decimal("0"), Decimal("0")))
            cantidad_devuelta = min(Decimal(str(detalle.cantidad or 0)), cantidad_devuelta)
            monto_devuelto = min(Decimal(str(detalle.subtotal or 0)), monto_devuelto)
            total_devuelto_ticket += monto_devuelto
            ticket_detalles.append(schemas.DetalleTicketVenta(
                producto_nombre=detalle.producto.nombre if detalle.producto else (detalle.producto_nombre_snapshot or 'N/A'),
                nota_adicional=detalle.nota_adicional,
                cantidad=float(detalle.cantidad),
                subtotal=float(detalle.subtotal),
                cantidad_devuelta=float(cantidad_devuelta),
                monto_devuelto=float(monto_devuelto),
            ))

        tickets.append(schemas.TicketVentaSchema(
            numero_nota=v.numero_nota,
            creado_en=to_local_iso(v.creado_en),
            metodo_pago=v.metodo_pago,
            total=float(v.total),
            total_devuelto=float(total_devuelto_ticket),
            total_neto=float(max(Decimal("0"), Decimal(str(v.total)) - total_devuelto_ticket)),
            vendedor_nombre=(v.usuario.nombre_completo or v.usuario.nombre_usuario) if v.usuario else None,
            cajero_nombre=(v.cobrado_por.nombre_completo or v.cobrado_por.nombre_usuario) if v.cobrado_por else None,
            detalles=ticket_detalles
        ))

    # Convertir movimientos
    movs = [schemas.MovimientoCajaSchema(**_movimiento_caja_response(m)) for m in movimientos]

    anulaciones_raw = db.query(models.VentaReversion).options(
        selectinload(models.VentaReversion.venta),
        selectinload(models.VentaReversion.venta_corregida),
        selectinload(models.VentaReversion.usuario),
    ).join(
        models.Venta, models.Venta.id == models.VentaReversion.venta_id,
    ).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.VentaReversion.estado == "completada",
    ).order_by(models.VentaReversion.creado_en.asc()).all()
    anulaciones = [{
        "numero_nota": row.venta.numero_nota if row.venta else None,
        "tipo": row.tipo,
        "motivo": row.motivo,
        "monto": float(row.venta.total) if row.venta else 0,
        "numero_nota_corregida": row.venta_corregida.numero_nota if row.venta_corregida else None,
        "usuario_nombre": (row.usuario.nombre_completo or row.usuario.nombre_usuario) if row.usuario else None,
        "creado_en": to_local_iso(row.completado_en or row.creado_en),
    } for row in anulaciones_raw]
    resumen_financiero = _calcular_resumen_financiero_z(
        total_general,
        total_devoluciones,
        por_metodo,
        movimientos,
        Decimal(str(sesion.monto_apertura or 0)),
    )
    flujo_caja = resumen_financiero["flujo_movimientos"]
    ingresos_manuales = flujo_caja["ingresos_manuales"]
    egresos_caja = flujo_caja["egresos"]
    print(f"[REPORTE-Z] sesion={sesion_id} ventas={len(ventas)} movimientos={len(movs)}")

    return schemas.ReporteZResponse(
        sesion_id=sesion.id,
        apertura_en=to_local_iso(sesion.apertura_en),
        cierre_en=to_local_iso(sesion.cierre_en) if sesion.cierre_en else None,
        monto_apertura=float(sesion.monto_apertura),
        monto_real=float(sesion.monto_real) if sesion.monto_real else None,
        estado=sesion.estado,
        usuario_apertura=sesion.usuario.nombre_usuario if sesion.usuario else None,
        resumen_ventas={
            "efectivo": float(ingresos_efectivo),
            "qr": float(ingresos_qr),
            "transferencia": float(ingresos_transferencia),
            "tarjeta": float(ingresos_tarjeta),
            "total_general": float(total_general),
            "total_neto_despues_devoluciones": float(resumen_financiero["total_neto"]),
            "total_ventas": len(ventas)
        },
        resumen_devoluciones={
            "total": float(total_devoluciones),
            "cantidad": len(devoluciones),
            "por_metodo": {metodo: float(monto) for metodo, monto in devoluciones_por_metodo.items()},
            "atribucion": "Sesión de la venta original; el egreso efectivo queda una sola vez en movimientos del turno donde se entregó.",
        },
        devoluciones=[{
            "numero_nota": row.numero_nota,
            "numero_venta_original": row.venta.numero_nota if row.venta else None,
            "total": float(row.total),
            "tipo_reembolso": row.tipo_reembolso,
            "motivo": row.motivo,
            "usuario_nombre": (row.usuario.nombre_completo or row.usuario.nombre_usuario) if row.usuario else None,
            "creado_en": to_local_iso(row.creado_en),
        } for row in devoluciones],
        anulaciones=anulaciones,
        resumen_movimientos_caja={
            "ingresos_manuales": float(ingresos_manuales),
            "egresos": float(egresos_caja),
            "flujo_neto_manual": float(ingresos_manuales - egresos_caja),
        },
        efectivo_esperado=float(resumen_financiero["efectivo_esperado"]),
        productos_vendidos=productos_consolidados,
        ventas=tickets,
        movimientos=movs
    )

# === RESUMEN DE CAJA ===
@router.get("/caja/{sesion_id}/resumen", response_model=schemas.ResumenCaja)
def obtener_resumen_caja(sesion_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    sesion = assert_sesion_caja_access(db, current_user, sesion_id)
    
    # Ventas NO anuladas de la sesión
    ventas = db.query(models.Venta).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False
    ).all()
    
    por_metodo = crud.calcular_ingresos_por_metodo(db, sesion_id)
    ingresos_efectivo = por_metodo.get('efectivo', Decimal("0"))
    ingresos_transferencia = por_metodo.get('transferencia', Decimal("0"))
    ingresos_qr = por_metodo.get('qr', Decimal("0"))
    ingresos_tarjeta = por_metodo.get('tarjeta', Decimal("0"))

    # Egresos e ingresos de movimientos manuales
    movimientos = db.query(models.MovimientoCaja).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).all()
    
    total_egresos = sum(m.monto for m in movimientos if m.tipo == 'egreso')
    ingresos_manuales = sum(m.monto for m in movimientos if m.tipo == 'ingreso')
    
    return schemas.ResumenCaja(
        monto_apertura=float(sesion.monto_apertura),
        ingresos_efectivo=float(ingresos_efectivo + ingresos_manuales),
        ingresos_transferencia=float(ingresos_transferencia),
        ingresos_qr=float(ingresos_qr),
        ingresos_tarjeta=float(ingresos_tarjeta),
        egresos=float(total_egresos),
        efectivo_esperado=float(sesion.monto_apertura + ingresos_efectivo + ingresos_manuales - total_egresos),
        total_ventas=len(ventas)
    )

# === HISTORIAL DE SESIONES (PARA ADMIN) ===
@router.get("/reportes/ventas-diarias", response_model=List[schemas.ReporteVentasDiarias])
def obtener_reporte_ventas_diarias(
    fecha_inicio: date,
    fecha_fin: date,
    sucursal_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["reportes", "ventas"], "No autorizado: reportes")
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        if sucursal_id:
            sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
            if not sucursal:
                raise HTTPException(status_code=404, detail="Sucursal no encontrada")
            assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    else:
        if sucursal_id and sucursal_id != current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede consultar reportes de su sucursal asignada")
        sucursal_id = require_user_sucursal(current_user)
    # Validate date range
    if fecha_inicio > fecha_fin:
        raise HTTPException(status_code=400, detail="La fecha de inicio no puede ser mayor que la fecha de fin")
    
    # Build base query joining necessary tables
    query = db.query(
        models.Venta,
        models.DetalleVenta,
        models.Producto,
        models.Almacen,
        models.Sucursal
    ).join(
        models.DetalleVenta, models.Venta.id == models.DetalleVenta.venta_id
    ).join(
        models.Producto, models.DetalleVenta.producto_id == models.Producto.id
    ).join(
        models.Almacen, models.Venta.almacen_id == models.Almacen.id
    ).join(
        models.Sucursal, models.Almacen.sucursal_id == models.Sucursal.id
    ).filter(
        models.Venta.anulada == False  # Exclude anulled sales
    )
    
    # Apply timezone-aware date filters
    local_start, _ = local_to_utc_range(fecha_inicio.isoformat())
    query = query.filter(models.Venta.creado_en >= local_start)
    _, local_end = local_to_utc_range(fecha_fin.isoformat())
    query = query.filter(models.Venta.creado_en < local_end)
    
    # Apply sucursal filter if provided
    if sucursal_id:
        query = query.filter(models.Sucursal.id == sucursal_id)
    elif not is_superadmin(current_user):
        query = query.filter(models.Sucursal.cuenta_admin_id == require_user_cuenta_admin(current_user))
    
    # Execute query and get results
    results = query.all()
    
    # Group results by date and sucursal
    grouped_data = {}
    for venta, detalle, producto, almacen, sucursal in results:
        fecha_key = utc_to_local_date(venta.creado_en)
        sucursal_key = sucursal.id
        group_key = (fecha_key, sucursal_key)
        
        if group_key not in grouped_data:
            grouped_data[group_key] = {
                'fecha': fecha_key,
                'sucursal_id': sucursal.id,
                'sucursal_nombre': sucursal.nombre,
                'ventas': {},
                'total_ventas': 0,
                'monto_total': Decimal("0")
            }
        
        # Initialize venta data if not exists
        if venta.id not in grouped_data[group_key]['ventas']:
            grouped_data[group_key]['ventas'][venta.id] = {
                'venta_id': venta.id,
                'numero_nota': venta.numero_nota,
                'creado_en': to_local_iso(venta.creado_en),
                'cliente_nombre': venta.cliente.nombre_completo if venta.cliente else None,
                'cliente_nit': venta.cliente.nit if venta.cliente else None,
                'metodo_pago': venta.metodo_pago,
                'total': venta.total,
                'productos': []
            }
            grouped_data[group_key]['total_ventas'] += 1
            grouped_data[group_key]['monto_total'] += venta.total
        
        # Add product to venta
        grouped_data[group_key]['ventas'][venta.id]['productos'].append({
            'producto_id': producto.id,
            'producto_codigo': producto.codigo,
            'producto_nombre': producto.nombre,
            'cantidad': detalle.cantidad,
            'precio_unitario': detalle.precio_unitario,
            'subtotal': detalle.subtotal
        })
    
    # Convert grouped data to response format
    response = []
    for group_key, group_data in grouped_data.items():
        ventas_detalladas = []
        for venta_data in group_data['ventas'].values():
            productos_detalle = [
                schemas.ProductoVentaDetalle(**producto) 
                for producto in venta_data['productos']
            ]
            venta_detallada = schemas.VentaDetallada(
                venta_id=venta_data['venta_id'],
                numero_nota=venta_data['numero_nota'],
                creado_en=venta_data['creado_en'],
                cliente_nombre=venta_data['cliente_nombre'],
                cliente_nit=venta_data['cliente_nit'],
                metodo_pago=venta_data['metodo_pago'],
                total=venta_data['total'],
                productos=productos_detalle
            )
            ventas_detalladas.append(venta_detallada)
        
        reporte_diario = schemas.ReporteVentasDiarias(
            fecha=group_data['fecha'],
            sucursal_id=group_data['sucursal_id'],
            sucursal_nombre=group_data['sucursal_nombre'],
            ventas=ventas_detalladas,
            total_ventas=group_data['total_ventas'],
            monto_total=group_data['monto_total']
        )
        response.append(reporte_diario)
    
    # Sort by date and sucursal name for consistent output
    response.sort(key=lambda x: (x.fecha, x.sucursal_nombre))
    
    return response

@router.get("/historial-caja", response_model=List[schemas.SesionCajaCompleta])
def historial_cajas(skip: int = 0, limit: int = 100, sucursal_id: Optional[UUID] = None,
    fecha_desde: str = None, fecha_hasta: str = None,
    db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    from app.modules.inventory.models import Sucursal

    es_admin = is_admin(current_user) or is_superadmin(current_user)
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        if sucursal_id:
            sucursal = db.query(Sucursal).filter(Sucursal.id == sucursal_id).first()
            if not sucursal:
                raise HTTPException(status_code=404, detail="Sucursal no encontrada")
            assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    else:
        if sucursal_id and sucursal_id != current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede consultar historial de caja de su sucursal asignada")
        sucursal_id = require_user_sucursal(current_user)
    
    query = db.query(models.SesionCaja).outerjoin(Usuario, models.SesionCaja.usuario_id == Usuario.id).outerjoin(Sucursal, models.SesionCaja.sucursal_id == Sucursal.id)
    if not es_admin:
        query = query.filter(models.SesionCaja.usuario_id == current_user.id)
    if sucursal_id:
        query = query.filter(models.SesionCaja.sucursal_id == sucursal_id)
    elif not is_superadmin(current_user):
        query = query.filter(Sucursal.cuenta_admin_id == require_user_cuenta_admin(current_user))
    if fecha_desde:
        s, _ = local_to_utc_range(fecha_desde)
        query = query.filter(models.SesionCaja.apertura_en >= s)
    if fecha_hasta:
        _, e = local_to_utc_range(fecha_hasta)
        query = query.filter(models.SesionCaja.apertura_en < e)
    
    limit = _clamp_limit(limit)
    sesiones = query.order_by(models.SesionCaja.apertura_en.desc()).offset(skip).limit(limit).all()
    
    resultado = []
    for sesion in sesiones:
        resultado.append({
            "id": sesion.id,
            "usuario_id": sesion.usuario_id,
            "sucursal_id": sesion.sucursal_id,
            "apertura_en": to_local_iso(sesion.apertura_en),
            "cierre_en": to_local_iso(sesion.cierre_en),
            "monto_apertura": sesion.monto_apertura,
            "monto_real": sesion.monto_real,
            "estado": sesion.estado,
            "nota_cierre": sesion.nota_cierre,
            "sucursal_nombre": sesion.sucursal.nombre if sesion.sucursal else None,
            "usuario_nombre": sesion.usuario.nombre_usuario if sesion.usuario else None
        })
    return resultado


# === DEVOLUCIONES ===
@router.post("/devoluciones", status_code=status.HTTP_201_CREATED)
def crear_devolucion(data: schemas.DevolucionCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["caja", "cajero"], "caja_cobrar", "No autorizado: caja_cobrar")
    assert_venta_access(db, current_user, data.venta_id)
    solicitud = None
    if _has_any_perm(current_user, ["ventas"]) and _has_any_perm(current_user, ["ventas_devolucion"]):
        if data.solicitud_id:
            solicitud = _get_approved_sale_request(db, current_user, data.solicitud_id, data.venta_id, ["devolucion_venta"])
    else:
        solicitud = _get_approved_sale_request(db, current_user, data.solicitud_id, data.venta_id, ["devolucion_venta"])

    if not is_admin(current_user):
        data.sucursal_id = require_user_sucursal(current_user)
    else:
        assert_sucursal_access(current_user, data.sucursal_id)

    _mark_request_executed(solicitud, current_user, background_tasks)
    devolucion = crud.crear_devolucion(db, data, current_user.id)

    background_tasks.add_task(manager.broadcast, "devolucion_creada", {"devolucion_id": str(devolucion.id)})
    for n in notificar_admins(
        db=db,
        tipo="devolucion",
        titulo=f"Devolución #{devolucion.numero_nota}",
        mensaje=f"Devolución de Bs. {float(devolucion.total):.2f} procesada por {current_user.nombre_completo or current_user.nombre_usuario}",
        referencia_tipo="devolucion",
        referencia_id=devolucion.id,
    ):
        background_tasks.add_task(enviar_notificacion_ws, n)

    return {
        'id': str(devolucion.id),
        'numero_nota': devolucion.numero_nota,
        'venta_id': str(devolucion.venta_id),
        'total': float(devolucion.total),
        'tipo_reembolso': devolucion.tipo_reembolso,
        'creado_en': to_local_iso(devolucion.creado_en),
    }


@router.get("/devoluciones")
def listar_devoluciones(
    skip: int = 0,
    limit: int = 100,
    sucursal_id: Optional[UUID] = None,
    fecha_inicio: str = None,
    fecha_fin: str = None,
    venta_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    cuenta_admin_id = None
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        cuenta_admin_id = require_user_cuenta_admin(current_user)
        if sucursal_id:
            sucursal = db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == sucursal_id).first()
            if not sucursal:
                raise HTTPException(status_code=404, detail="Sucursal no encontrada")
            assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    else:
        if sucursal_id and sucursal_id != current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede consultar devoluciones de su sucursal asignada")
        sucursal_id = require_user_sucursal(current_user)

    limit = _clamp_limit(limit)
    devoluciones = crud.get_devoluciones(
        db,
        sucursal_id=sucursal_id,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        skip=skip,
        limit=limit,
        venta_id=venta_id,
        cuenta_admin_id=cuenta_admin_id,
    )

    result = []
    for d in devoluciones:
        item = {
            'id': str(d.id),
            'numero_nota': d.numero_nota,
            'venta_id': str(d.venta_id),
            'venta_numero_nota': d.venta.numero_nota if d.venta else None,
            'sucursal_id': str(d.sucursal_id),
            'total': float(d.total),
            'motivo': d.motivo,
            'tipo_reembolso': d.tipo_reembolso,
            'anulada': d.anulada or False,
            'venta_intercambio_id': str(d.venta_intercambio_id) if d.venta_intercambio_id else None,
            'venta_intercambio_numero_nota': d.venta_intercambio.numero_nota if d.venta_intercambio else None,
            'creado_en': to_local_iso(d.creado_en),
            'usuario_nombre': d.usuario.nombre_usuario if d.usuario else None,
        }
        result.append(item)

    return {
        'devoluciones': result,
        'total': len(result),
    }


@router.get("/devoluciones/{devolucion_id}")
def obtener_devolucion(devolucion_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    d = db.query(models.Devolucion).options(
        selectinload(models.Devolucion.detalles).selectinload(models.DetalleDevolucion.producto),
        selectinload(models.Devolucion.venta),
        selectinload(models.Devolucion.usuario),
        selectinload(models.Devolucion.venta_intercambio),
    ).filter(models.Devolucion.id == devolucion_id).first()

    if not d:
        raise HTTPException(status_code=404, detail="Devolución no encontrada")
    assert_cuenta_admin_access(current_user, d.sucursal.cuenta_admin_id if d.sucursal else None)
    assert_sucursal_access(current_user, d.sucursal_id)

    detalles = []
    for det in d.detalles:
        det_dict = schemas.DetalleDevolucionResponse.model_validate(det).model_dump()
        if det.producto:
            det_dict['producto_nombre'] = det.producto.nombre
            det_dict['producto_codigo'] = det.producto.codigo
        detalles.append(det_dict)

    return {
        'id': str(d.id),
        'numero_nota': d.numero_nota,
        'venta_id': str(d.venta_id),
        'venta_numero_nota': d.venta.numero_nota if d.venta else None,
        'sucursal_id': str(d.sucursal_id),
        'usuario_id': str(d.usuario_id),
        'total': float(d.total),
        'motivo': d.motivo,
        'tipo_reembolso': d.tipo_reembolso,
        'anulada': d.anulada or False,
        'venta_intercambio_id': str(d.venta_intercambio_id) if d.venta_intercambio_id else None,
        'venta_intercambio_numero_nota': d.venta_intercambio.numero_nota if d.venta_intercambio else None,
        'creado_en': to_local_iso(d.creado_en),
        'usuario_nombre': d.usuario.nombre_usuario if d.usuario else None,
        'detalles': detalles,
    }


@router.get("/ventas/{venta_id}/devoluciones")
def listar_devoluciones_por_venta(venta_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    assert_venta_access(db, current_user, venta_id)
    devoluciones = crud.get_devoluciones(db, venta_id=venta_id, limit=100000)

    result = []
    for d in devoluciones:
        item = {
            'id': str(d.id),
            'numero_nota': d.numero_nota,
            'total': float(d.total),
            'motivo': d.motivo,
            'tipo_reembolso': d.tipo_reembolso,
            'anulada': d.anulada or False,
            'creado_en': to_local_iso(d.creado_en),
            'detalles': [
                {
                    'producto_id': str(det.producto_id),
                    'producto_nombre': det.producto.nombre if det.producto else None,
                    'cantidad': float(det.cantidad),
                    'subtotal': float(det.subtotal),
                }
                for det in d.detalles
            ],
        }
        result.append(item)

    return result


@router.post("/devoluciones/{devolucion_id}/anular")
def anular_devolucion(
    devolucion_id: UUID,
    body: schemas.AnularDevolucionRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["caja", "cajero"], "caja_cobrar", "No autorizado: caja_cobrar")
    _require_module_action(current_user, ["ventas"], "ventas_devolucion", "No autorizado: ventas_devolucion")

    d = db.query(models.Devolucion).filter(models.Devolucion.id == devolucion_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Devolución no encontrada")
    assert_sucursal_access(current_user, d.sucursal_id)

    devolucion = crud.anular_devolucion(db, devolucion_id, current_user.id, body.motivo)

    background_tasks.add_task(manager.broadcast, "devolucion_anulada", {"devolucion_id": str(devolucion_id)})
    for n in notificar_admins(
        db=db,
        tipo="devolucion_anulada",
        titulo=f"Devolución #{devolucion.numero_nota} Anulada",
        mensaje=f"Devolución de Bs. {float(devolucion.total):.2f} anulada por {current_user.nombre_completo or current_user.nombre_usuario}. Motivo: {body.motivo}",
        referencia_tipo="devolucion",
        referencia_id=devolucion.id,
    ):
        background_tasks.add_task(enviar_notificacion_ws, n)

    return {"success": True, "mensaje": f"Devolución #{devolucion.numero_nota} anulada correctamente"}
