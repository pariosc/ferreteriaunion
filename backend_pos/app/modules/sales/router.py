from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session, selectinload, aliased
from typing import List, Optional
from uuid import UUID
from decimal import Decimal
from datetime import datetime, date
import json

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_almacen_access, assert_sesion_caja_access, assert_sucursal_access, assert_venta_access, is_admin, require_user_sucursal
from app.core.timezone import local_day_to_utc_range as local_to_utc_range, utc_now, utc_to_local_date, utc_to_local_iso as to_local_iso
from app.core.websocket_manager import manager
from app.modules.sales import models, schemas
from app.modules.sales.crud import (
    get_sesion_caja, get_ventas_por_sesion, get_movimientos_por_sesion
)
from app.modules.auth.models import Rol, Usuario
from app.modules.sales import models, schemas, crud
from app.modules.delivery import models as delivery_models
from app.modules.inventory import models as inv_models
from app.modules.inventory.models import Lote, LoteItem
from app.modules.inventory import crud as inventory_crud
from app.modules.notifications.helpers import notificar_admins, enviar_notificacion_ws
from app.modules.prepared_orders.models import OrdenPreparado, AnticipoPreparado, AplicacionAnticipoPreparado
from app.modules.requests.models import Solicitud
from app.modules.config.models import ConfiguracionSistema

router = APIRouter(prefix="/sales", tags=["Sales"])


def _clamp_limit(limit: int, max_limit: int = 500) -> int:
    return max(1, min(limit, max_limit))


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


def _check_pos_version(session: models.PosSession, version: Optional[int]):
    if version is not None and version != session.version:
        raise HTTPException(status_code=409, detail="El carrito cambió en otro dispositivo. Actualiza e intenta nuevamente")


def _touch_pos_session(session: models.PosSession):
    session.version = (session.version or 0) + 1
    session.actualizado_en = utc_now()


def _get_precio_minimo_efectivo(producto: inv_models.Producto, db: Session) -> Decimal:
    minimo_via_margen = Decimal("0")
    if producto.margen_minimo_porcentaje and producto.margen_minimo_porcentaje > 0:
        minimo_via_margen = (Decimal(str(producto.precio_compra)) * (Decimal("1") + Decimal(str(producto.margen_minimo_porcentaje)) / Decimal("100"))).quantize(Decimal("0.01"))
    else:
        global_margen = db.query(ConfiguracionSistema).filter(
            ConfiguracionSistema.clave == "MARGEN_MINIMO_GLOBAL_PORCENTAJE"
        ).first()
        if global_margen and global_margen.valor:
            pct = Decimal(str(global_margen.valor))
            if pct > 0:
                minimo_via_margen = (Decimal(str(producto.precio_compra)) * (Decimal("1") + pct / Decimal("100"))).quantize(Decimal("0.01"))

    minimo_manual = producto.precio_venta_minimo or Decimal("0")
    if minimo_via_margen > minimo_manual:
        return minimo_via_margen
    return minimo_manual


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


def _validar_precio_minimo_item(producto: inv_models.Producto, precio_unitario: Decimal, db: Session):
    minimo = _get_precio_minimo_efectivo(producto, db)
    if minimo <= 0:
        return
    if precio_unitario < minimo:
        raise HTTPException(
            status_code=400,
            detail=f"El precio de '{producto.nombre}' no puede ser menor a Bs {float(minimo):,.2f} (precio mínimo permitido)"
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
    producto = db.query(inv_models.Producto).filter(inv_models.Producto.id == data.producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    if not is_admin(current_user):
        _validar_precio_minimo_item(producto, data.precio_unitario, db)
    item = models.PosSessionItem(
        session_id=session.id,
        producto_id=data.producto_id,
        cantidad=data.cantidad,
        costo_unitario=data.costo_unitario or Decimal("0"),
        precio_unitario=data.precio_unitario,
        subtotal=data.subtotal,
        nota_adicional=data.nota_adicional,
        codigo_manual=data.codigo_manual,
        cantidad_libre_litros=data.cantidad_libre_litros or False,
        es_componente_auto=data.es_componente_auto or False,
        producto_principal_id=data.producto_principal_id,
        componente_desemparejado=data.componente_desemparejado or False,
        line_id=data.line_id,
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
    if "precio_unitario" in values and not is_admin(current_user):
        producto = db.query(inv_models.Producto).filter(inv_models.Producto.id == item.producto_id).first()
        if producto:
            _validar_precio_minimo_item(producto, values["precio_unitario"], db)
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
        existentes = {
            p.id for p in db.query(inv_models.Producto.id).filter(inv_models.Producto.id.in_(producto_ids)).all()
        }
        faltantes = producto_ids - existentes
        if faltantes:
            raise HTTPException(status_code=404, detail="Uno o más productos no existen")

    if not is_admin(current_user):
        total_bruto = sum((item.subtotal or Decimal("0")) for item in data.items)
        descuento = data.descuento or Decimal("0")
        _validar_descuento_maximo(descuento, data.descuento_tipo or "bs", total_bruto, db)
        productos_map = {p.id: p for p in db.query(inv_models.Producto).filter(inv_models.Producto.id.in_(producto_ids)).all()}
        for item in data.items:
            producto = productos_map.get(item.producto_id)
            if producto:
                _validar_precio_minimo_item(producto, item.precio_unitario, db)

    db.query(models.PosSessionItem).filter(models.PosSessionItem.session_id == session.id).delete()
    session.cliente_id = data.cliente_id
    session.metodo_pago = data.metodo_pago or "efectivo"
    session.descuento = data.descuento
    session.descuento_tipo = data.descuento_tipo or "bs"

    for item in data.items:
        db.add(models.PosSessionItem(
            session_id=session.id,
            producto_id=item.producto_id,
            cantidad=item.cantidad,
            costo_unitario=item.costo_unitario or Decimal("0"),
            precio_unitario=item.precio_unitario,
            subtotal=item.subtotal,
            nota_adicional=item.nota_adicional,
            codigo_manual=item.codigo_manual,
            cantidad_libre_litros=item.cantidad_libre_litros or False,
            es_componente_auto=item.es_componente_auto or False,
            producto_principal_id=item.producto_principal_id,
            componente_desemparejado=item.componente_desemparejado or False,
            line_id=item.line_id,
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
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas_crear")
    session = _get_pos_session(db, session_id, current_user)
    _check_pos_version(session, data.version)
    if not session.items:
        raise HTTPException(status_code=400, detail="Carrito vacío")

    total_bruto = sum((item.subtotal or Decimal("0")) for item in session.items)
    descuento = session.descuento or Decimal("0")

    if not is_admin(current_user):
        _validar_descuento_maximo(descuento, session.descuento_tipo or "bs", total_bruto, db)
        for item in session.items:
            producto = db.query(inv_models.Producto).filter(inv_models.Producto.id == item.producto_id).first()
            if producto:
                _validar_precio_minimo_item(producto, item.precio_unitario, db)

    total = total_bruto
    if descuento > 0:
        if session.descuento_tipo == "%":
            total = total_bruto - (total_bruto * descuento / Decimal("100"))
        else:
            total = total_bruto - descuento
    if total < 0:
        total = Decimal("0")

    venta_data = schemas.VentaCreate(
        sucursal_id=session.sucursal_id,
        almacen_id=session.almacen_id,
        cliente_id=session.cliente_id,
        total_bruto=total_bruto,
        total=total,
        descuento=descuento,
        descuento_tipo=session.descuento_tipo or "bs",
        metodo_pago=session.metodo_pago or "efectivo",
        detalles=[
            schemas.DetalleVentaCreate(
                producto_id=item.producto_id,
                cantidad=item.cantidad,
                costo_unitario=item.costo_unitario,
                precio_unitario=item.precio_unitario,
                subtotal=item.subtotal,
                nota_adicional=item.nota_adicional or item.codigo_manual,
                es_componente_auto=item.es_componente_auto or False,
                producto_principal_id=item.producto_principal_id,
                componente_desemparejado=item.componente_desemparejado or False,
            )
            for item in session.items
        ],
    )
    venta = crud.crear_venta(db, venta_data, current_user.id)
    session.estado = "cobrada"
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
        'sesion_caja_id': str(venta.sesion_caja_id) if venta.sesion_caja_id else None,
        'total_bruto': float(venta.total_bruto or venta.total),
        'total': float(venta.total),
        'descuento': float(venta.descuento) if venta.descuento else 0,
        'descuento_tipo': venta.descuento_tipo or 'bs',
        'metodo_pago': venta.metodo_pago,
        'creado_en': to_local_iso(venta.creado_en),
        'anulada': False,
    }

@router.get("/clientes", response_model=List[schemas.Cliente])
def listar_clientes(q: Optional[str] = None, incluir_inactivos: bool = False, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas", "clientes", "personas"], "No autorizado: clientes_leer")
    query = db.query(models.Cliente)
    if not incluir_inactivos:
        query = query.filter(models.Cliente.esta_activo == True)
    if q and q.strip():
        query = query.filter(
            models.Cliente.nombre_completo.ilike(f"%{q.strip()}%")
        )
    return query.order_by(models.Cliente.nombre_completo.asc()).all()

@router.get("/clientes/{cliente_id}", response_model=schemas.Cliente)
def obtener_cliente(cliente_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas", "clientes", "personas"], "No autorizado: clientes_leer")
    cliente = crud.get_cliente(db, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    return cliente

@router.post("/clientes", response_model=schemas.Cliente, status_code=status.HTTP_201_CREATED)
def crear_cliente(data: schemas.ClienteCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    if not _has_any_perm(current_user, ["ventas"]):
        _require_module_action(current_user, ["clientes", "personas"], "editar", "No autorizado: clientes_crear")
    cliente = crud.crear_cliente(db, data)
    background_tasks.add_task(manager.broadcast, "cliente_creado", {"cliente_id": str(cliente.id), "usuario_id": str(current_user.id)})
    return cliente

@router.put("/clientes/{cliente_id}", response_model=schemas.Cliente)
def actualizar_cliente(cliente_id: UUID, data: schemas.ClienteUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["clientes", "personas"], "editar", "No autorizado: clientes_editar")
    cliente = crud.get_cliente(db, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    for key, value in data.model_dump(exclude_unset=True).items():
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
    cliente.esta_activo = False
    db.commit()
    background_tasks.add_task(manager.broadcast, "cliente_eliminado", {"cliente_id": str(cliente_id), "usuario_id": str(current_user.id)})
    return None

@router.post("/ventas", status_code=status.HTTP_201_CREATED)
def crear_venta(data: schemas.VentaCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas_crear")
    if not is_admin(current_user):
        data.sucursal_id = require_user_sucursal(current_user)
    else:
        assert_sucursal_access(current_user, data.sucursal_id)
    if data.almacen_id:
        assert_almacen_access(db, current_user, data.almacen_id)
    orden_ids_pre = data.orden_preparado_ids or ([data.orden_preparado_id] if data.orden_preparado_id else [])
    acuenta_pre = Decimal(str(data.acuenta_aplicado or 0)).quantize(Decimal("0.01"))
    if orden_ids_pre and acuenta_pre > 0:
        if not data.cliente_id:
            raise HTTPException(status_code=400, detail="Para aplicar a cuenta debes seleccionar el cliente")
        disponible_pre = db.query(AnticipoPreparado).filter(
            AnticipoPreparado.cliente_id == data.cliente_id,
            AnticipoPreparado.sucursal_id == data.sucursal_id,
            AnticipoPreparado.monto_disponible > 0,
            AnticipoPreparado.estado.in_(["disponible", "parcial"]),
        ).all()
        total_disponible = sum((a.monto_disponible or Decimal("0")) for a in disponible_pre)
        if total_disponible < acuenta_pre:
            raise HTTPException(status_code=400, detail="El a cuenta aplicado supera el saldo disponible del cliente")
    venta = crud.crear_venta(db, data, current_user.id)
    orden_ids = data.orden_preparado_ids or ([data.orden_preparado_id] if data.orden_preparado_id else [])
    if orden_ids:
        ordenes = db.query(OrdenPreparado).filter(OrdenPreparado.id.in_(orden_ids)).all()
        for orden in ordenes:
            orden.cobrado = True
            orden.cobrado_en = utc_now()
            orden.venta_id = venta.id
            orden.monto_a_cuenta = orden.total
            orden.saldo = Decimal("0")
            orden.pagado = True

        restante = Decimal(str(data.acuenta_aplicado or 0)).quantize(Decimal("0.01"))
        if restante > 0:
            if not data.cliente_id:
                raise HTTPException(status_code=400, detail="Para aplicar a cuenta debes seleccionar el cliente")
            anticipos = db.query(AnticipoPreparado).filter(
                AnticipoPreparado.cliente_id == data.cliente_id,
                AnticipoPreparado.sucursal_id == data.sucursal_id,
                AnticipoPreparado.monto_disponible > 0,
                AnticipoPreparado.estado.in_(["disponible", "parcial"]),
            ).order_by(AnticipoPreparado.creado_en.asc()).with_for_update().all()
            disponible = sum((a.monto_disponible or Decimal("0")) for a in anticipos)
            if disponible < restante:
                raise HTTPException(status_code=400, detail="El a cuenta aplicado supera el saldo disponible del cliente")
            for anticipo in anticipos:
                if restante <= 0:
                    break
                tomar = min(Decimal(str(anticipo.monto_disponible)), restante).quantize(Decimal("0.01"))
                anticipo.monto_disponible = (Decimal(str(anticipo.monto_disponible)) - tomar).quantize(Decimal("0.01"))
                anticipo.estado = "aplicado" if anticipo.monto_disponible <= 0 else "parcial"
                db.add(AplicacionAnticipoPreparado(
                    anticipo_id=anticipo.id,
                    venta_id=venta.id,
                    orden_preparado_id=anticipo.orden_preparado_id,
                    monto_aplicado=tomar,
                ))
                restante -= tomar
        db.commit()
        db.refresh(venta)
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
        'sesion_caja_id': str(venta.sesion_caja_id) if venta.sesion_caja_id else None,
        'orden_preparado_id': str(venta.orden_preparado_id) if venta.orden_preparado_id else None,
        'acuenta_aplicado': float(venta.acuenta_aplicado or 0),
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
def listar_destinatarios_orden_espera(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    query = db.query(Usuario).options(
        selectinload(Usuario.rol).selectinload(Rol.permisos),
        selectinload(Usuario.sucursal),
    ).filter(Usuario.esta_activo.is_(True))
    if not is_admin(current_user):
        query = query.filter(Usuario.sucursal_id == require_user_sucursal(current_user))
    destinatarios = []
    for usuario in query.order_by(Usuario.nombre_completo.asc().nullslast(), Usuario.nombre_usuario.asc()).all():
        rol_nombre = (usuario.rol.nombre if usuario.rol else "").lower()
        tipos = []
        if rol_nombre == "delivery":
            if _has_any_perm(usuario, ["delivery", "delivery_proformas"]):
                tipos.append("delivery")
        elif rol_nombre == "admin" or rol_nombre == "vendedor" or _has_any_perm(usuario, ["ventas"]):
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
    destino = db.query(Usuario).options(selectinload(Usuario.rol).selectinload(Rol.permisos)).filter(
        Usuario.id == data.usuario_destino_id,
        Usuario.esta_activo.is_(True),
    ).first()
    if not destino:
        raise HTTPException(status_code=404, detail="Usuario destino no encontrado")
    if not is_admin(current_user) and destino.sucursal_id != require_user_sucursal(current_user):
        raise HTTPException(status_code=403, detail="No autorizado para enviar a este usuario")
    tipo = (data.tipo_destino or "").lower().strip()
    if tipo == "vendedor":
        if not _has_any_perm(destino, ["ventas"]):
            raise HTTPException(status_code=400, detail="El usuario destino no tiene permiso de ventas")
        orden.usuario_id = destino.id
        db.commit()
        background_tasks.add_task(manager.broadcast, "orden_espera_enviada", {"orden_id": str(orden.id), "usuario_origen_id": str(current_user.id), "usuario_destino_id": str(destino.id), "tipo_destino": "vendedor", "sucursal_id": str(orden.sucursal_id) if orden.sucursal_id else None})
        return {"success": True, "tipo_destino": "vendedor", "orden_id": str(orden.id)}
    if tipo != "delivery":
        raise HTTPException(status_code=400, detail="Destino inválido")
    if not _has_any_perm(destino, ["delivery", "delivery_proformas"]):
        raise HTTPException(status_code=400, detail="El usuario destino no tiene permiso de delivery")
    if not data.almacen_id:
        raise HTTPException(status_code=400, detail="Seleccione almacén para enviar a delivery")
    assert_almacen_access(db, current_user, data.almacen_id)
    items = json.loads(orden.items_payload)
    if not items:
        raise HTTPException(status_code=400, detail="La proforma no tiene items")
    cliente = json.loads(orden.cliente_payload) if orden.cliente_payload else None
    nombre = (cliente or {}).get("nombre_completo") or "Consumidor Final"
    cliente_id = (cliente or {}).get("id") or None
    proforma = delivery_models.DeliveryProforma(
        offline_id=f"pos-{orden.id}",
        usuario_id=current_user.id,
        sucursal_id=orden.sucursal_id or current_user.sucursal_id or destino.sucursal_id,
        almacen_id=data.almacen_id,
        nombre_referencial=nombre,
        cliente_id=cliente_id,
        cliente_nombre=(cliente or {}).get("nombre_completo"),
        cliente_telefono=(cliente or {}).get("telefono"),
        total_bruto=orden.total,
        descuento=orden.descuento or Decimal("0"),
        descuento_tipo=orden.descuento_tipo or "bs",
        total=orden.total,
        metodo_pago=orden.metodo_pago or "efectivo",
        estado="sincronizada",
        delivery_asignado_id=destino.id,
        fecha_entrega=data.fecha_entrega,
        prioridad=data.prioridad or "normal",
        direccion_referencia=data.direccion_referencia,
        lugar_nombre=data.lugar_nombre or data.direccion_referencia,
        estado_delivery="asignada",
        monto_a_cobrar=orden.total,
        creado_en=utc_now(),
    )
    db.add(proforma)
    db.flush()
    for item in items:
        producto = item.get("producto") or {}
        db.add(delivery_models.DeliveryProformaDetalle(
            proforma_id=proforma.id,
            producto_id=producto.get("id"),
            cantidad=item.get("cantidad") or Decimal("0"),
            costo_unitario=item.get("costoUnitario") or producto.get("costo") or producto.get("precio_compra") or Decimal("0"),
            precio_unitario=item.get("precioUnitario") or Decimal("0"),
            subtotal=item.get("subtotal") or Decimal("0"),
            nota_adicional=item.get("nota_adicional") or item.get("codigo_manual"),
            es_componente_auto=item.get("esComponenteAuto") or False,
            producto_principal_id=item.get("productoPrincipalId"),
            componente_desemparejado=item.get("componenteDesemparejado") or False,
        ))
    db.delete(orden)
    db.commit()
    background_tasks.add_task(manager.broadcast, "orden_espera_enviada", {"orden_id": str(orden_id), "proforma_id": str(proforma.id), "usuario_origen_id": str(current_user.id), "usuario_destino_id": str(destino.id), "tipo_destino": "delivery", "sucursal_id": str(proforma.sucursal_id)})
    background_tasks.add_task(
        manager.broadcast_delivery_update,
        "delivery_proforma_asignada",
        {"event_action": "asignada", "proforma_id": str(proforma.id), "sucursal_id": str(proforma.sucursal_id), "usuario_id": str(current_user.id), "delivery_asignado_id": str(destino.id), "estado": proforma.estado, "estado_delivery": proforma.estado_delivery},
        str(proforma.sucursal_id),
        [str(current_user.id), str(destino.id)],
    )
    return {"success": True, "tipo_destino": "delivery", "proforma_id": str(proforma.id)}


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
    es_admin = bool(current_user.rol and (current_user.rol.nombre or '').lower() == 'admin')
    if not es_admin:
        if sucursal_id and sucursal_id != current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede consultar ventas de su sucursal asignada")
        sucursal_id = require_user_sucursal(current_user)
    query = db.query(models.Venta).options(
        selectinload(models.Venta.cliente),
        selectinload(models.Venta.usuario),
        selectinload(models.Venta.detalles),
    )
    if sucursal_id:
        query = query.filter(models.Venta.sucursal_id == sucursal_id)
    if fecha_inicio:
        local_start, _ = local_to_utc_range(fecha_inicio)
        query = query.filter(models.Venta.creado_en >= local_start)
    if fecha_fin:
        _, local_end = local_to_utc_range(fecha_fin)
        query = query.filter(models.Venta.creado_en < local_end)
    if search and search.strip():
        search_pattern = f"%{search.strip()}%"
        try:
            num_search = int(search.strip())
            query = query.filter(models.Venta.numero_nota == num_search)
        except ValueError:
            query = query.outerjoin(models.Cliente).filter(
                models.Cliente.nombre_completo.ilike(search_pattern)
            )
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
        }
        if v.cliente:
            item['cliente_nombre'] = v.cliente.nombre_completo
            item['cliente_nit'] = v.cliente.nit or ''
        if v.usuario:
            item['usuario_nombre'] = v.usuario.nombre_usuario
            item['usuario_nombre_completo'] = getattr(v.usuario, 'nombre_completo', None) or v.usuario.nombre_usuario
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
    ).filter(models.Venta.id == venta_id).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    assert_sucursal_access(current_user, venta.sucursal_id)
    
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
    
    result['subtotal'] = float(sum((d.subtotal or Decimal("0")) for d in venta.detalles))
    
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
    solicitud = None
    if _has_any_perm(current_user, ["ventas"]) and _has_any_perm(current_user, ["ventas_anular"]):
        if body.solicitud_id:
            solicitud = _get_approved_sale_request(db, current_user, body.solicitud_id, venta_id, ["anulacion_venta", "correccion_venta"])
    else:
        solicitud = _get_approved_sale_request(db, current_user, body.solicitud_id, venta_id, ["anulacion_venta", "correccion_venta"])
    
    if venta.anulada:
        raise HTTPException(status_code=400, detail="La venta ya está anulada")
    
    if venta.sesion_caja_id:
        sesion = db.query(models.SesionCaja).filter(models.SesionCaja.id == venta.sesion_caja_id).first()
        if sesion and sesion.estado == "cerrada":
            raise HTTPException(status_code=400, detail="No se puede anular esta venta porque el turno de caja donde se realizó ya fue cerrado. Debe procesar una Devolución.")
    
    # Revertir stock y lotes: crear movimiento de entrada por cada producto
    for detalle in venta.detalles:
        producto = db.query(inv_models.Producto).filter(inv_models.Producto.id == detalle.producto_id).first()
        # Buscar stock
        stock = db.query(inv_models.Stock).filter(
            inv_models.Stock.producto_id == detalle.producto_id,
            inv_models.Stock.almacen_id == venta.almacen_id
        ).with_for_update().first()

        stock_antes = float(stock.cantidad) if stock else 0

        cantidad_stock = crud._cantidad_stock_desde_venta(producto, Decimal(str(detalle.cantidad)))

        if producto and producto.controlar_stock and stock:
            stock.cantidad = Decimal(str(stock_antes + float(cantidad_stock)))

            # Restaurar cantidad_restante de cada lote consumido en esta venta
            lotes_consumidos = db.query(models.DetalleVentaLote).filter(
                models.DetalleVentaLote.detalle_venta_id == detalle.id
            ).all()
            for dvl in lotes_consumidos:
                item = db.query(LoteItem).with_for_update().get(dvl.lote_item_id)
                if item:
                    item.cantidad_restante += dvl.cantidad

        stock_despues = float(stock.cantidad) if stock else stock_antes
        
        # Crear movimiento de entrada en inventario
        mov = inv_models.MovimientoStock(
            producto_id=detalle.producto_id,
            almacen_id=venta.almacen_id,
            cantidad=cantidad_stock,
            tipo="entrada",
            nota=f"Anulación Venta N° {venta.numero_nota}",
            numero_operacion=f"VTA-{venta.numero_nota}",
            usuario_id=current_user.id,
            stock_antes=stock_antes,
            stock_despues=stock_despues,
        )
        db.add(mov)
    
    # Marcar venta como anulada
    venta.anulada = True
    venta.anulada_en = utc_now()
    venta.anulada_por = current_user.id
    venta.anulada_motivo = body.motivo
    _mark_request_executed(solicitud, current_user, background_tasks)
    
    db.commit()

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

    return {"success": True, "mensaje": f"Venta #{venta.numero_nota} anulada correctamente"}

# === SESIONES DE CAJA ===
@router.post("/sesiones-caja", response_model=schemas.SesionCajaSchema, status_code=status.HTTP_201_CREATED)
def abrir_caja(data: schemas.SesionCajaCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["caja"], "caja_abrir", "No autorizado: caja_abrir")
    es_admin = bool(current_user.rol and (current_user.rol.nombre or '').lower() == 'admin')
    if not es_admin:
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
    ventas = db.query(models.Venta).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False
    ).all()
    ingresos_efectivo = sum(v.total for v in ventas if v.metodo_pago == 'efectivo')
    ingresos_transferencia = sum(v.total for v in ventas if v.metodo_pago == 'transferencia')
    ingresos_qr = sum(v.total for v in ventas if v.metodo_pago == 'qr')
    ingresos_tarjeta = sum(v.total for v in ventas if v.metodo_pago == 'tarjeta')
    movimientos = db.query(models.MovimientoCaja).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).all()
    total_egresos = sum(m.monto for m in movimientos if m.tipo == 'egreso')
    ingresos_manuales = sum(m.monto for m in movimientos if m.tipo == 'ingreso')
    return {
        "ingresos_efectivo": float(ingresos_efectivo + ingresos_manuales),
        "ingresos_transferencia": float(ingresos_transferencia),
        "ingresos_qr": float(ingresos_qr),
        "ingresos_tarjeta": float(ingresos_tarjeta),
        "egresos": float(total_egresos),
        "total_ventas": len(ventas),
    }

@router.get("/sesiones-caja/activas-resumen", response_model=List[schemas.SesionCajaConResumen])
def sesiones_activas_con_resumen(sucursal_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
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
    sesion = crud.cerrar_sesion_caja(db, sesion_id, Decimal(str(data.monto_real)), data.nota)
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

@router.get("/movimientos-caja/{sesion_id}", response_model=List[schemas.MovimientoCaja])
def listar_movimientos(sesion_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    assert_sesion_caja_access(db, current_user, sesion_id)
    return db.query(models.MovimientoCaja).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).order_by(models.MovimientoCaja.created_at.desc()).all()


@router.get("/caja/preparados", response_model=schemas.CajaPreparadosResponse)
def caja_preparados(
    sucursal_id: UUID,
    fecha_desde: Optional[date] = None,
    fecha_hasta: Optional[date] = None,
    sesion_caja_id: Optional[UUID] = None,
    estado_anticipo: Optional[str] = None,
    estado_preparado: Optional[str] = None,
    q: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    assert_sucursal_access(current_user, sucursal_id)

    Registrador = aliased(Usuario)
    Receptor = aliased(Usuario)

    query = db.query(AnticipoPreparado, OrdenPreparado, models.SesionCaja, Receptor, Registrador).join(
        models.SesionCaja, models.SesionCaja.id == AnticipoPreparado.sesion_caja_id
    ).outerjoin(
        OrdenPreparado, OrdenPreparado.id == AnticipoPreparado.orden_preparado_id
    ).join(
        Receptor, Receptor.id == AnticipoPreparado.usuario_id
    ).outerjoin(
        Registrador, Registrador.id == OrdenPreparado.creado_por
    ).filter(
        AnticipoPreparado.sucursal_id == sucursal_id
    )

    if fecha_desde:
        start, _ = local_to_utc_range(fecha_desde)
        query = query.filter(AnticipoPreparado.creado_en >= start)
    if fecha_hasta:
        _, end = local_to_utc_range(fecha_hasta)
        query = query.filter(AnticipoPreparado.creado_en <= end)
    if sesion_caja_id:
        query = query.filter(AnticipoPreparado.sesion_caja_id == sesion_caja_id)
    if estado_anticipo:
        query = query.filter(AnticipoPreparado.estado == estado_anticipo)
    if estado_preparado:
        query = query.filter(OrdenPreparado.estado == estado_preparado)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(
            (OrdenPreparado.cliente_nombre.ilike(term)) |
            (OrdenPreparado.descripcion_preparado.ilike(term)) |
            (OrdenPreparado.codigo_color.ilike(term))
        )

    rows = query.order_by(AnticipoPreparado.creado_en.desc()).limit(500).all()
    anticipo_ids = [anticipo.id for anticipo, *_ in rows]
    aplicado_por_anticipo: dict[UUID, Decimal] = {}
    venta_por_anticipo: dict[UUID, UUID] = {}
    if anticipo_ids:
        aplicaciones = db.query(AplicacionAnticipoPreparado).filter(
            AplicacionAnticipoPreparado.anticipo_id.in_(anticipo_ids)
        ).all()
        for app in aplicaciones:
            aplicado_por_anticipo[app.anticipo_id] = (
                aplicado_por_anticipo.get(app.anticipo_id, Decimal("0")) + Decimal(str(app.monto_aplicado or 0))
            ).quantize(Decimal("0.01"))
            if app.venta_id and app.anticipo_id not in venta_por_anticipo:
                venta_por_anticipo[app.anticipo_id] = app.venta_id

    items = []
    ordenes_con_saldo: set[UUID] = set()
    ordenes_cobradas: set[UUID] = set()
    monto_recibido = Decimal("0")
    monto_disponible = Decimal("0")
    monto_aplicado = Decimal("0")

    for anticipo, orden, sesion, receptor, registrador in rows:
        original = Decimal(str(anticipo.monto_original or 0))
        disponible = Decimal(str(anticipo.monto_disponible or 0))
        aplicado = aplicado_por_anticipo.get(anticipo.id, max(Decimal("0"), original - disponible))
        monto_recibido += original
        monto_disponible += disponible
        monto_aplicado += aplicado

        if orden and Decimal(str(orden.saldo or 0)) > 0:
            ordenes_con_saldo.add(orden.id)
        if orden and orden.cobrado:
            ordenes_cobradas.add(orden.id)

        registrado_por_id = getattr(orden, "creado_por", None) if orden else None
        recibido_por_otro = bool(registrado_por_id and registrado_por_id != anticipo.usuario_id)
        venta_id = venta_por_anticipo.get(anticipo.id) or (orden.venta_id if orden else None)

        items.append(schemas.CajaPreparadoAnticipoItem(
            anticipo_id=anticipo.id,
            orden_preparado_id=orden.id if orden else anticipo.orden_preparado_id,
            numero_preparado=orden.numero_preparado if orden else None,
            cliente_id=anticipo.cliente_id,
            cliente_nombre=(orden.cliente_nombre if orden else (anticipo.cliente.nombre_completo if anticipo.cliente else "Cliente")),
            descripcion_preparado=orden.descripcion_preparado if orden else None,
            total_preparado=float(orden.total or 0) if orden else 0.0,
            monto_a_cuenta=float(orden.monto_a_cuenta or 0) if orden else 0.0,
            saldo_preparado=float(orden.saldo or 0) if orden else 0.0,
            monto_original=float(original),
            monto_disponible=float(disponible),
            monto_aplicado=float(aplicado),
            metodo_pago=anticipo.metodo_pago,
            estado_anticipo=anticipo.estado,
            estado_preparado=orden.estado if orden else None,
            cobrado=bool(orden.cobrado) if orden else False,
            venta_id=venta_id,
            sesion_caja_id=anticipo.sesion_caja_id,
            caja_estado=sesion.estado,
            caja_abierta_en=to_local_iso(sesion.apertura_en),
            caja_cerrada_en=to_local_iso(sesion.cierre_en),
            recibido_por_id=anticipo.usuario_id,
            recibido_por=getattr(receptor, "nombre_completo", None) or receptor.nombre_usuario,
            registrado_por_id=registrado_por_id,
            registrado_por=(getattr(registrador, "nombre_completo", None) or registrador.nombre_usuario) if registrador else None,
            recibido_por_otro_usuario=recibido_por_otro,
            creado_en=to_local_iso(anticipo.creado_en),
        ))

    return schemas.CajaPreparadosResponse(
        resumen=schemas.CajaPreparadosResumen(
            total_anticipos=len(items),
            monto_recibido=float(monto_recibido),
            monto_disponible=float(monto_disponible),
            monto_aplicado=float(monto_aplicado),
            preparados_con_saldo=len(ordenes_con_saldo),
            preparados_cobrados=len(ordenes_cobradas),
        ),
        items=items,
    )

# === REPORTE Z / CIERRE DE CAJA ===
@router.get("/sesiones-caja/{sesion_id}/reporte-z", response_model=schemas.ReporteZResponse)
def obtener_reporte_z(sesion_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    sesion = assert_sesion_caja_access(db, current_user, sesion_id)

    # Obtener ventas de la sesión con detalles
    ventas = db.query(models.Venta).options(
        selectinload(models.Venta.detalles).selectinload(models.DetalleVenta.producto),
    ).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False
    ).order_by(models.Venta.numero_nota.asc()).all()

    # Obtener movimientos manuales
    movimientos = db.query(models.MovimientoCaja).options(
        selectinload(models.MovimientoCaja.usuario),
    ).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).order_by(models.MovimientoCaja.created_at.asc()).all()

    # Calcular resumen de ventas
    ingresos_efectivo = sum(v.total for v in ventas if v.metodo_pago == 'efectivo')
    ingresos_qr = sum(v.total for v in ventas if v.metodo_pago == 'qr')
    ingresos_transferencia = sum(v.total for v in ventas if v.metodo_pago == 'transferencia')
    ingresos_tarjeta = sum(v.total for v in ventas if v.metodo_pago == 'tarjeta')
    total_general = sum(v.total for v in ventas)

    # Consolidado GROUP BY producto
    from sqlalchemy import func as sql_func
    productos_vendidos = db.query(
        models.DetalleVenta.producto_id,
        models.Producto.nombre,
        sql_func.sum(models.DetalleVenta.cantidad).label('cantidad_total'),
        sql_func.sum(models.DetalleVenta.subtotal).label('subtotal_total')
    ).join(
        models.Producto, models.DetalleVenta.producto_id == models.Producto.id
    ).join(
        models.Venta, models.DetalleVenta.venta_id == models.Venta.id
    ).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False
    ).group_by(
        models.DetalleVenta.producto_id,
        models.Producto.nombre
    ).order_by(
        sql_func.sum(models.DetalleVenta.subtotal).desc()
    ).all()

    productos_consolidados = [
        schemas.ProductoConsolidadoSchema(
            producto_nombre=p.nombre,
            cantidad_total=float(p.cantidad_total),
            subtotal_total=float(p.subtotal_total)
        )
        for p in productos_vendidos
    ]

    # Convertir ventas a tickets CON detalles anidados
    tickets = []
    for v in ventas:
        ticket_detalles = [
            schemas.DetalleTicketVenta(
                producto_nombre=d.producto.nombre if d.producto else 'N/A',
                nota_adicional=d.nota_adicional,
                cantidad=float(d.cantidad),
                subtotal=float(d.subtotal)
            )
            for d in v.detalles
        ]

        tickets.append(schemas.TicketVentaSchema(
            numero_nota=v.numero_nota,
            creado_en=to_local_iso(v.creado_en),
            metodo_pago=v.metodo_pago,
            total=float(v.total),
            detalles=ticket_detalles
        ))

    # Convertir movimientos
    movs = [
        schemas.MovimientoCajaSchema(
            id=m.id,
            tipo=m.tipo,
            monto=float(m.monto),
            concepto=m.concepto,
            comprobante=m.comprobante,
            usuario_nombre=m.usuario.nombre_usuario if m.usuario else None,
            created_at=to_local_iso(m.created_at)
        )
        for m in movimientos
    ]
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
            "total_ventas": len(ventas)
        },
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
    
    ingresos_efectivo = sum(v.total for v in ventas if v.metodo_pago == 'efectivo')
    ingresos_transferencia = sum(v.total for v in ventas if v.metodo_pago == 'transferencia')
    ingresos_qr = sum(v.total for v in ventas if v.metodo_pago == 'qr')
    ingresos_tarjeta = sum(v.total for v in ventas if v.metodo_pago == 'tarjeta')
    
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
    if not is_admin(current_user):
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

    es_admin = bool(current_user.rol and (current_user.rol.nombre or '').lower() == 'admin')
    if not es_admin:
        if sucursal_id and sucursal_id != current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede consultar historial de caja de su sucursal asignada")
        sucursal_id = require_user_sucursal(current_user)
    
    query = db.query(models.SesionCaja).outerjoin(Usuario, models.SesionCaja.usuario_id == Usuario.id).outerjoin(Sucursal, models.SesionCaja.sucursal_id == Sucursal.id)
    if not es_admin:
        query = query.filter(models.SesionCaja.usuario_id == current_user.id)
    if sucursal_id:
        query = query.filter(models.SesionCaja.sucursal_id == sucursal_id)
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
    es_admin = bool(current_user.rol and (current_user.rol.nombre or '').lower() == 'admin')
    if not es_admin:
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
    ).filter(models.Devolucion.id == devolucion_id).first()

    if not d:
        raise HTTPException(status_code=404, detail="Devolución no encontrada")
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
