from uuid import UUID
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_admin, is_admin, is_superadmin, require_user_cuenta_admin
from app.modules.auth.models import Usuario, CuentaAdmin
from app.modules.notifications.helpers import crear_notificacion, enviar_notificacion_ws
from app.modules.interadmin import schemas, crud
from app.modules.interadmin.models import TransferenciaInteradmin, TransferenciaInteradminItem, ProductoEquivalencia
from app.modules.interadmin.reservas import stock_reservado
from app.modules.inventory.models import Almacen, Producto

router = APIRouter(prefix="/inventory/interadmin", tags=["Interadmin Transferencias"])


def _notificar_admins_cuenta(db: Session, cuenta_admin_id: UUID, tipo: str, titulo: str, mensaje: str, referencia_tipo: str, referencia_id: UUID, background_tasks: BackgroundTasks):
    admins = db.query(Usuario).filter(
        Usuario.cuenta_admin_id == cuenta_admin_id,
        Usuario.esta_activo == True,
    ).all()
    for admin in admins:
        n = crear_notificacion(
            db=db,
            usuario_id=admin.id,
            tipo=tipo,
            titulo=titulo,
            mensaje=mensaje,
            referencia_tipo=referencia_tipo,
            referencia_id=referencia_id,
        )
        if n:
            background_tasks.add_task(enviar_notificacion_ws, n)


@router.get("/cuentas-disponibles", response_model=list[schemas.CuentaAdminSimple])
def listar_cuentas_disponibles(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    user_cuenta_id = None if is_superadmin(current_user) else require_user_cuenta_admin(current_user)
    if is_superadmin(current_user):
        cuentas = db.query(CuentaAdmin).filter(CuentaAdmin.esta_activo == True).all()
    else:
        cuentas = db.query(CuentaAdmin).filter(
            CuentaAdmin.esta_activo == True,
            CuentaAdmin.id != user_cuenta_id,
        ).all()
    return [
        schemas.CuentaAdminSimple(id=c.id, nombre=c.nombre, codigo=c.codigo)
        for c in cuentas
    ]


@router.get("/cuentas/{cuenta_id}/stock", response_model=list[schemas.StockAjenoItem])
def ver_stock_cuenta_ajena(
    cuenta_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    cuenta = db.query(CuentaAdmin).filter(CuentaAdmin.id == cuenta_id, CuentaAdmin.esta_activo == True).first()
    if not cuenta:
        raise HTTPException(status_code=404, detail="Cuenta administradora no encontrada")
    if not is_superadmin(current_user):
        user_cuenta_id = require_user_cuenta_admin(current_user)
        if cuenta_id == user_cuenta_id:
            raise HTTPException(status_code=400, detail="No aplica ver el stock de tu propia cuenta por esta vía")
    return crud.stock_cuenta_ajena(db, cuenta_id)


@router.post("/transferencias", response_model=schemas.TransferenciaInteradminResponse, status_code=status.HTTP_201_CREATED)
def crear_transferencia_interadmin(
    body: schemas.TransferenciaInteradminCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)

    items_dict = []
    for item in body.items:
        items_dict.append({
            "producto_origen_id": str(item.producto_origen_id),
            "presentacion_origen_id": str(item.presentacion_origen_id) if item.presentacion_origen_id else None,
            "cantidad_presentacion": Decimal(str(item.cantidad_presentacion)) if item.cantidad_presentacion is not None else None,
            "costo_transferencia_presentacion": Decimal(str(item.costo_transferencia_presentacion)) if item.costo_transferencia_presentacion is not None else None,
        })

    transferencia = crud.crear_transferencia(
        db=db,
        cuenta_destino_id=body.cuenta_destino_id,
        almacen_origen_id=body.almacen_origen_id,
        items_data=items_dict,
        usuario_id=current_user.id,
        observacion=body.observacion,
    )
    db.commit()
    return _build_response(transferencia, current_user, db)


@router.post("/transferencias/{transferencia_id}/enviar", response_model=schemas.TransferenciaInteradminResponse)
def enviar_transferencia_interadmin(
    transferencia_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    transferencia = crud.enviar_transferencia(db, transferencia_id, current_user.id)

    cuenta_origen = db.query(CuentaAdmin).filter(CuentaAdmin.id == transferencia.cuenta_origen_id).first()
    cuenta_destino = db.query(CuentaAdmin).filter(CuentaAdmin.id == transferencia.cuenta_destino_id).first()
    _notificar_admins_cuenta(
        db=db,
        cuenta_admin_id=transferencia.cuenta_destino_id,
        tipo="transferencia",
        titulo=f"Transferencia interadmin {transferencia.numero}",
        mensaje=f"{cuenta_origen.nombre if cuenta_origen else 'Admin'} te envió mercadería. Revisa y acepta o rechaza.",
        referencia_tipo="interadmin_transferencia",
        referencia_id=transferencia.id,
        background_tasks=background_tasks,
    )
    return _build_response(transferencia, current_user, db)


@router.post("/transferencias/{transferencia_id}/cancelar", response_model=schemas.TransferenciaInteradminResponse)
def cancelar_transferencia_interadmin(
    transferencia_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    transferencia = crud.cancelar_transferencia(db, transferencia_id, current_user.id)

    cuenta_origen = db.query(CuentaAdmin).filter(CuentaAdmin.id == transferencia.cuenta_origen_id).first()
    cuenta_destino = db.query(CuentaAdmin).filter(CuentaAdmin.id == transferencia.cuenta_destino_id).first()
    _notificar_admins_cuenta(
        db=db,
        cuenta_admin_id=transferencia.cuenta_destino_id,
        tipo="transferencia",
        titulo=f"Transferencia {transferencia.numero} cancelada",
        mensaje=f"La transferencia de {cuenta_origen.nombre if cuenta_origen else 'Admin'} fue cancelada.",
        referencia_tipo="interadmin_transferencia",
        referencia_id=transferencia.id,
        background_tasks=background_tasks,
    )
    return _build_response(transferencia, current_user, db)


@router.post("/transferencias/{transferencia_id}/rechazar", response_model=schemas.TransferenciaInteradminResponse)
def rechazar_transferencia_interadmin(
    transferencia_id: UUID,
    body: schemas.TransferenciaInteradminRechazarRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    transferencia = crud.rechazar_transferencia(
        db, transferencia_id, current_user.id, body.motivo_rechazo
    )

    cuenta_origen = db.query(CuentaAdmin).filter(CuentaAdmin.id == transferencia.cuenta_origen_id).first()
    _notificar_admins_cuenta(
        db=db,
        cuenta_admin_id=transferencia.cuenta_origen_id,
        tipo="transferencia",
        titulo=f"Transferencia {transferencia.numero} rechazada",
        mensaje=f"Tu transferencia fue rechazada. Motivo: {body.motivo_rechazo}",
        referencia_tipo="interadmin_transferencia",
        referencia_id=transferencia.id,
        background_tasks=background_tasks,
    )
    return _build_response(transferencia, current_user, db)


@router.post("/transferencias/{transferencia_id}/items/{item_id}/mapear", response_model=schemas.TransferenciaInteradminItemResponse)
def mapear_item_transferencia(
    transferencia_id: UUID,
    item_id: UUID,
    body: schemas.TransferenciaInteradminItemMapRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    item = crud.mapear_item(
        db=db,
        transferencia_id=transferencia_id,
        item_id=item_id,
        usuario_id=current_user.id,
        producto_destino_id=body.producto_destino_id,
        crear_producto=body.crear_producto,
    )
    return _item_response(item)


@router.post("/transferencias/{transferencia_id}/aceptar", response_model=schemas.TransferenciaInteradminResponse)
def aceptar_transferencia_interadmin(
    transferencia_id: UUID,
    body: schemas.TransferenciaInteradminAceptarRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    transferencia = crud.aceptar_transferencia(
        db=db,
        transferencia_id=transferencia_id,
        usuario_id=current_user.id,
        almacen_destino_id=body.almacen_destino_id,
    )

    cuenta_origen = db.query(CuentaAdmin).filter(CuentaAdmin.id == transferencia.cuenta_origen_id).first()
    _notificar_admins_cuenta(
        db=db,
        cuenta_admin_id=transferencia.cuenta_origen_id,
        tipo="transferencia",
        titulo=f"Transferencia {transferencia.numero} aceptada",
        mensaje=f"Tu transferencia fue aceptada por {current_user.nombre_completo or current_user.nombre_usuario}.",
        referencia_tipo="interadmin_transferencia",
        referencia_id=transferencia.id,
        background_tasks=background_tasks,
    )
    return _build_response(transferencia, current_user, db)


@router.get("/transferencias", response_model=list[schemas.TransferenciaInteradminResponse])
def listar_transferencias_interadmin(
    direccion: str = None,
    estado: str = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    user_cuenta_id = None if is_superadmin(current_user) else require_user_cuenta_admin(current_user)

    query = db.query(TransferenciaInteradmin)
    if is_superadmin(current_user):
        pass
    elif direccion == "origen":
        query = query.filter(TransferenciaInteradmin.cuenta_origen_id == user_cuenta_id)
    elif direccion == "destino":
        query = query.filter(TransferenciaInteradmin.cuenta_destino_id == user_cuenta_id)
    else:
        query = query.filter(
            (TransferenciaInteradmin.cuenta_origen_id == user_cuenta_id) |
            (TransferenciaInteradmin.cuenta_destino_id == user_cuenta_id)
        )

    if estado:
        query = query.filter(TransferenciaInteradmin.estado == estado)

    transferencias = query.order_by(TransferenciaInteradmin.creado_en.desc()).offset(skip).limit(limit).all()
    return [_build_response(t, current_user, db) for t in transferencias]


@router.get("/transferencias/{transferencia_id}", response_model=schemas.TransferenciaInteradminResponse)
def obtener_transferencia_interadmin(
    transferencia_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    transferencia = db.query(TransferenciaInteradmin).filter(
        TransferenciaInteradmin.id == transferencia_id
    ).first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if not is_superadmin(current_user):
        user_cuenta_id = require_user_cuenta_admin(current_user)
        if transferencia.cuenta_origen_id != user_cuenta_id and transferencia.cuenta_destino_id != user_cuenta_id:
            raise HTTPException(status_code=403, detail="No autorizado para ver esta transferencia")
    return _build_response(transferencia, current_user, db)


@router.get("/transferencias/{transferencia_id}/disponibilidad/{producto_id}")
def disponibilidad_producto_interadmin(
    transferencia_id: UUID,
    producto_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    transferencia = db.query(TransferenciaInteradmin).filter(
        TransferenciaInteradmin.id == transferencia_id
    ).first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if not is_superadmin(current_user):
        user_cuenta_id = require_user_cuenta_admin(current_user)
        if transferencia.cuenta_origen_id != user_cuenta_id and transferencia.cuenta_destino_id != user_cuenta_id:
            raise HTTPException(status_code=403, detail="No autorizado para ver esta transferencia")
    info = crud.stock_disponible_interadmin(db, producto_id, transferencia.almacen_origen_id)
    return info


def _build_response(t: TransferenciaInteradmin, user: Usuario, db: Session) -> schemas.TransferenciaInteradminResponse:
    cuenta_origen = db.query(CuentaAdmin).filter(CuentaAdmin.id == t.cuenta_origen_id).first()
    cuenta_destino = db.query(CuentaAdmin).filter(CuentaAdmin.id == t.cuenta_destino_id).first()
    almacen_origen = db.query(Almacen).filter(Almacen.id == t.almacen_origen_id).first()
    user_cuenta_id = db.query(Usuario.cuenta_admin_id).filter(Usuario.id == user.id).scalar()

    direccion = "superadmin" if is_superadmin(user) else ("origen" if t.cuenta_origen_id == user_cuenta_id else "destino")

    items = []
    for item in t.items:
        producto_destino_nombre = None
        if item.producto_destino_id:
            pd = db.query(Producto).filter(Producto.id == item.producto_destino_id).first()
            if pd:
                producto_destino_nombre = pd.nombre
        almacen_destino_nombre = None
        if item.almacen_destino_id:
            ad = db.query(Almacen).filter(Almacen.id == item.almacen_destino_id).first()
            if ad:
                almacen_destino_nombre = ad.nombre
        items.append(schemas.TransferenciaInteradminItemResponse(
            id=item.id,
            producto_origen_id=item.producto_origen_id,
            producto_destino_id=item.producto_destino_id,
            presentacion_origen_id=item.presentacion_origen_id,
            cantidad_presentacion=item.cantidad_presentacion,
            factor_unidad_base_snapshot=item.factor_unidad_base_snapshot,
            cantidad_base=item.cantidad_base,
            costo_transferencia_presentacion=item.costo_transferencia_presentacion,
            costo_transferencia_base=item.costo_transferencia_base,
            producto_origen_nombre_snapshot=item.producto_origen_nombre_snapshot,
            producto_origen_codigo_snapshot=item.producto_origen_codigo_snapshot,
            presentacion_origen_nombre_snapshot=item.presentacion_origen_nombre_snapshot,
            producto_destino_nombre=producto_destino_nombre,
            almacen_destino_id=item.almacen_destino_id,
            almacen_destino_nombre=almacen_destino_nombre,
            created_at=item.creado_en,
        ))

    return schemas.TransferenciaInteradminResponse(
        id=t.id,
        numero=t.numero,
        cuenta_origen_id=t.cuenta_origen_id if direccion in {"origen", "superadmin"} else None,
        cuenta_destino_id=t.cuenta_destino_id,
        almacen_origen_id=t.almacen_origen_id if direccion in {"origen", "superadmin"} else None,
        estado=t.estado,
        creado_por=t.creado_por,
        observacion=t.observacion,
        motivo_rechazo=t.motivo_rechazo,
        enviado_en=t.enviado_en,
        aceptado_en=t.aceptado_en,
        rechazado_en=t.rechazado_en,
        cancelado_en=t.cancelado_en,
        creado_en=t.creado_en,
        cuenta_origen_nombre=cuenta_origen.nombre if cuenta_origen else None,
        cuenta_destino_nombre=cuenta_destino.nombre if cuenta_destino else None,
        almacen_origen_nombre=almacen_origen.nombre if almacen_origen and direccion in {"origen", "superadmin"} else None,
        items=items,
        direccion=direccion,
    )


def _item_response(item: TransferenciaInteradminItem) -> schemas.TransferenciaInteradminItemResponse:
    return schemas.TransferenciaInteradminItemResponse(
        id=item.id,
        producto_origen_id=item.producto_origen_id,
        producto_destino_id=item.producto_destino_id,
        presentacion_origen_id=item.presentacion_origen_id,
        cantidad_presentacion=item.cantidad_presentacion,
        factor_unidad_base_snapshot=item.factor_unidad_base_snapshot,
        cantidad_base=item.cantidad_base,
        costo_transferencia_presentacion=item.costo_transferencia_presentacion,
        costo_transferencia_base=item.costo_transferencia_base,
        producto_origen_nombre_snapshot=item.producto_origen_nombre_snapshot,
        producto_origen_codigo_snapshot=item.producto_origen_codigo_snapshot,
        presentacion_origen_nombre_snapshot=item.presentacion_origen_nombre_snapshot,
        producto_destino_nombre=None,
        almacen_destino_id=item.almacen_destino_id,
        almacen_destino_nombre=None,
        created_at=item.creado_en,
    )
