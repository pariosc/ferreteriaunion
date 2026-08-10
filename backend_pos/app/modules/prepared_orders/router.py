from datetime import datetime, date
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import or_, text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_sucursal_access, is_admin, require_user_sucursal
from app.core.timezone import local_day_to_utc_range, utc_to_local_iso
from app.core.websocket_manager import manager
from app.modules.auth.models import Usuario
from app.modules.inventory.models import Categoria, Producto
from app.modules.prepared_orders import models, schemas
from app.modules.sales.models import MovimientoCaja, SesionCaja, Venta
from app.modules.sales import models as sales_models
from app.modules.whatsapp.service import enviar_preparado_listo, ultimo_estado_preparado_listo, registrar_manual_abierto

router = APIRouter(prefix="/prepared-orders", tags=["Prepared Orders"])

ESTADOS = {"pendiente", "en_preparacion", "listo", "recogido", "anulado"}
URGENCIAS = {"normal", "urgente", "muy_urgente"}


def _user_permissions(user: Usuario) -> set[str]:
    rol = getattr(user, "rol", None)
    permisos = getattr(rol, "permisos", []) or []
    return {p.codigo for p in permisos}


def _require_preparados(user: Usuario):
    if is_admin(user):
        return
    if "preparados" not in _user_permissions(user):
        raise HTTPException(status_code=403, detail="No autorizado: preparados")


def _scope_sucursal(user: Usuario, sucursal_id: Optional[UUID]) -> Optional[UUID]:
    if is_admin(user):
        if sucursal_id:
            assert_sucursal_access(user, sucursal_id)
        return sucursal_id
    assigned = require_user_sucursal(user)
    if sucursal_id and sucursal_id != assigned:
        raise HTTPException(status_code=403, detail="Solo puede operar en su sucursal asignada")
    return assigned


def _to_response(o: models.OrdenPreparado) -> schemas.OrdenPreparadoResponse:
    ultimo_whatsapp = getattr(o, '_ultimo_whatsapp', None)
    return schemas.OrdenPreparadoResponse(
        id=o.id,
        sucursal_id=o.sucursal_id,
        numero_preparado=o.numero_preparado,
        cliente_id=o.cliente_id,
        producto_id=o.producto_id,
        producto_nombre=o.producto.nombre if o.producto else None,
        producto_codigo=o.producto.codigo if o.producto else None,
        categoria_id=o.categoria_id,
        encargado_id=o.encargado_id,
        encargado_nombre=(o.encargado.nombre_completo or o.encargado.nombre_usuario) if o.encargado else None,
        categoria_nombre=o.categoria.nombre if o.categoria else None,
        categoria_color=o.categoria.color_pastel if o.categoria else None,
        cliente_nombre=o.cliente_nombre,
        cliente_telefono=o.cliente_telefono,
        descripcion_preparado=o.descripcion_preparado,
        codigo_color=o.codigo_color,
        cantidad=o.cantidad,
        unidad=o.unidad,
        estado=o.estado,
        urgencia=o.urgencia,
        total=o.total,
        monto_a_cuenta=o.monto_a_cuenta,
        saldo=o.saldo,
        pagado=bool(o.pagado),
        cobrado=bool(o.cobrado),
        metodo_pago_adelanto=o.metodo_pago_adelanto,
        hora_recogida_estimada=utc_to_local_iso(o.hora_recogida_estimada),
        nota=o.nota,
        venta_id=o.venta_id,
        creado_en=utc_to_local_iso(o.creado_en),
        preparado_en=utc_to_local_iso(o.preparado_en),
        listo_en=utc_to_local_iso(o.listo_en),
        recogido_en=utc_to_local_iso(o.recogido_en),
        cobrado_en=utc_to_local_iso(o.cobrado_en),
        motivo_anulacion=o.motivo_anulacion,
        whatsapp_estado=ultimo_whatsapp.estado if ultimo_whatsapp else None,
        whatsapp_error=ultimo_whatsapp.error if ultimo_whatsapp else None,
        whatsapp_enviado_en=utc_to_local_iso(ultimo_whatsapp.enviado_en) if ultimo_whatsapp else None,
    )


def _prepared_event_payload(orden: models.OrdenPreparado, action: str) -> dict:
    return {
        "event_action": action,
        "orden_id": str(orden.id),
        "sucursal_id": str(orden.sucursal_id),
        "estado": orden.estado,
        "encargado_id": str(orden.encargado_id) if orden.encargado_id else None,
        "cliente_id": str(orden.cliente_id) if orden.cliente_id else None,
    }


def _attach_whatsapp(db: Session, orden: models.OrdenPreparado) -> models.OrdenPreparado:
    orden._ultimo_whatsapp = ultimo_estado_preparado_listo(db, orden.id)
    return orden


def _sesion_abierta(db: Session, sucursal_id: UUID, usuario_id: UUID) -> SesionCaja:
    sesion = db.query(SesionCaja).filter(
        SesionCaja.sucursal_id == sucursal_id,
        SesionCaja.usuario_id == usuario_id,
        SesionCaja.estado == "abierta",
    ).first()
    if not sesion:
        raise HTTPException(status_code=400, detail="Debe abrir caja antes de registrar pagos de preparados")
    return sesion


def _registrar_movimiento_caja(db: Session, orden: models.OrdenPreparado, user: Usuario, monto: Decimal, metodo: str, concepto: str):
    if monto <= 0:
        return None
    sesion = _sesion_abierta(db, orden.sucursal_id, user.id)
    mov = MovimientoCaja(
        sesion_caja_id=sesion.id,
        tipo="ingreso",
        monto=monto,
        concepto=concepto,
        comprobante=f"Preparado #{orden.numero_preparado} ({metodo})",
        usuario_id=user.id,
    )
    db.add(mov)
    return sesion


def _crear_anticipo(db: Session, orden: models.OrdenPreparado, user: Usuario, monto: Decimal, metodo: str, sesion: SesionCaja):
    if not orden.cliente_id:
        raise HTTPException(status_code=400, detail="Para registrar adelantos de preparados debes seleccionar un cliente registrado")
    db.add(models.AnticipoPreparado(
        cliente_id=orden.cliente_id,
        sucursal_id=orden.sucursal_id,
        orden_preparado_id=orden.id,
        sesion_caja_id=sesion.id,
        usuario_id=user.id,
        monto_original=monto,
        monto_disponible=monto,
        metodo_pago=metodo,
        estado="disponible",
    ))


def _recalcular_pago(orden: models.OrdenPreparado):
    total = Decimal(str(orden.total or 0))
    acuenta = Decimal(str(orden.monto_a_cuenta or 0))
    if acuenta < 0:
        acuenta = Decimal("0")
    if acuenta > total:
        acuenta = total
    orden.monto_a_cuenta = acuenta.quantize(Decimal("0.01"))
    orden.saldo = max(Decimal("0"), total - acuenta).quantize(Decimal("0.01"))
    orden.pagado = orden.saldo <= 0


def _validar_producto_preparado(db: Session, producto_id: Optional[UUID]) -> Optional[Producto]:
    if not producto_id:
        return None
    producto = db.query(Producto).filter(Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Color/producto general no encontrado")
    if not producto.esta_activo:
        raise HTTPException(status_code=400, detail="El color/producto general está inactivo")
    if not producto.categoria or producto.categoria.tipo_uso != "preparado":
        raise HTTPException(status_code=400, detail="El color/producto general debe pertenecer a una categoría de preparados")
    return producto


def _validar_categoria_preparado(db: Session, categoria_id: Optional[UUID]) -> Optional[Categoria]:
    if not categoria_id:
        return None
    categoria = db.query(Categoria).filter(Categoria.id == categoria_id).first()
    if not categoria:
        raise HTTPException(status_code=404, detail="Tipo de pintura no encontrado")
    if categoria.tipo_uso != "preparado":
        raise HTTPException(status_code=400, detail="El tipo de pintura debe ser una categoría de preparados")
    return categoria


def _validar_tipo_y_producto(db: Session, categoria_id: Optional[UUID], producto_id: Optional[UUID]) -> tuple[Optional[Categoria], Optional[Producto]]:
    categoria = _validar_categoria_preparado(db, categoria_id)
    producto = _validar_producto_preparado(db, producto_id)
    if categoria and producto and producto.categoria_id != categoria.id:
        raise HTTPException(status_code=400, detail="El color/producto general no pertenece al tipo de pintura seleccionado")
    return categoria, producto


def _descripcion_preparado(data_descripcion: Optional[str], producto: Optional[Producto], categoria: Optional[Categoria]) -> str:
    descripcion = (data_descripcion or "").strip()
    if descripcion:
        return descripcion
    if producto:
        return producto.nombre
    if categoria:
        return categoria.nombre
    return "Preparado"


def _validar_encargado(db: Session, encargado_id: Optional[UUID], sucursal_id: UUID) -> Optional[Usuario]:
    if not encargado_id:
        return None
    encargado = db.query(Usuario).filter(Usuario.id == encargado_id).first()
    if not encargado:
        raise HTTPException(status_code=404, detail="Encargado no encontrado")
    if not encargado.esta_activo:
        raise HTTPException(status_code=400, detail="El encargado está inactivo")
    if not encargado.sucursal_id or encargado.sucursal_id != sucursal_id:
        raise HTTPException(status_code=400, detail="El encargado debe pertenecer a la misma sucursal de la orden")
    return encargado


@router.get("", response_model=schemas.OrdenesPreparadoListResponse)
def listar_ordenes(
    estado: Optional[str] = None,
    urgencia: Optional[str] = None,
    sucursal_id: Optional[UUID] = None,
    fecha_desde: Optional[str] = None,
    fecha_hasta: Optional[str] = None,
    q: Optional[str] = None,
    con_saldo: bool = False,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_preparados(current_user)
    scoped_sucursal = _scope_sucursal(current_user, sucursal_id)
    query = db.query(models.OrdenPreparado)
    if scoped_sucursal:
        query = query.filter(models.OrdenPreparado.sucursal_id == scoped_sucursal)
    if estado and estado != "todos":
        query = query.filter(models.OrdenPreparado.estado == estado)
    if urgencia and urgencia != "todas":
        query = query.filter(models.OrdenPreparado.urgencia == urgencia)
    if fecha_desde:
        start, _ = local_day_to_utc_range(fecha_desde)
        query = query.filter(models.OrdenPreparado.creado_en >= start)
    if fecha_hasta:
        _, end = local_day_to_utc_range(fecha_hasta)
        query = query.filter(models.OrdenPreparado.creado_en < end)
    if con_saldo:
        query = query.filter(models.OrdenPreparado.saldo > 0, models.OrdenPreparado.estado != "anulado")
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(or_(
            models.OrdenPreparado.cliente_nombre.ilike(term),
            models.OrdenPreparado.cliente_telefono.ilike(term),
            models.OrdenPreparado.descripcion_preparado.ilike(term),
            models.OrdenPreparado.codigo_color.ilike(term),
        ))
    ordenes = query.order_by(
        models.OrdenPreparado.estado.asc(),
        models.OrdenPreparado.urgencia.desc(),
        models.OrdenPreparado.numero_preparado.desc(),
    ).limit(500).all()

    today_start, today_end = local_day_to_utc_range(date.today())
    base = db.query(models.OrdenPreparado)
    if scoped_sucursal:
        base = base.filter(models.OrdenPreparado.sucursal_id == scoped_sucursal)
    all_rows = base.all()
    resumen = schemas.OrdenesPreparadoResumen(
        total=len(all_rows),
        pendientes=sum(1 for o in all_rows if o.estado == "pendiente"),
        urgentes=sum(1 for o in all_rows if o.estado != "anulado" and o.urgencia in {"urgente", "muy_urgente"}),
        en_preparacion=sum(1 for o in all_rows if o.estado == "en_preparacion"),
        listos=sum(1 for o in all_rows if o.estado == "listo"),
        recogidos_hoy=sum(1 for o in all_rows if o.recogido_en and today_start <= o.recogido_en < today_end),
        saldos_pendientes=float(sum((o.saldo or Decimal("0")) for o in all_rows if o.estado != "anulado")),
    )
    return schemas.OrdenesPreparadoListResponse(ordenes=[_to_response(_attach_whatsapp(db, o)) for o in ordenes], resumen=resumen)


@router.post("", response_model=schemas.OrdenPreparadoResponse, status_code=status.HTTP_201_CREATED)
def crear_orden(data: schemas.OrdenPreparadoCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_preparados(current_user)
    sucursal_id = _scope_sucursal(current_user, data.sucursal_id)
    if not sucursal_id:
        raise HTTPException(status_code=400, detail="Selecciona una sucursal")
    if data.urgencia not in URGENCIAS:
        raise HTTPException(status_code=400, detail="Urgencia inválida")
    _validar_encargado(db, data.encargado_id, sucursal_id)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"orden-preparado-{sucursal_id}"})
    numero = (db.query(models.OrdenPreparado.numero_preparado)
        .filter(models.OrdenPreparado.sucursal_id == sucursal_id)
        .order_by(models.OrdenPreparado.numero_preparado.desc())
        .limit(1).scalar() or 0) + 1
    cliente_nombre = data.cliente_nombre.strip()
    cliente_telefono = data.cliente_telefono
    if data.cliente_id:
        cliente = db.query(sales_models.Cliente).filter(sales_models.Cliente.id == data.cliente_id).first()
        if not cliente:
            raise HTTPException(status_code=404, detail="Cliente no encontrado")
        cliente_nombre = cliente.nombre_completo
        cliente_telefono = cliente.telefono or cliente_telefono

    categoria, producto = _validar_tipo_y_producto(db, data.categoria_id, data.producto_id)

    orden = models.OrdenPreparado(
        sucursal_id=sucursal_id,
        numero_preparado=numero,
        cliente_id=data.cliente_id,
        producto_id=data.producto_id,
        categoria_id=(categoria.id if categoria else (producto.categoria_id if producto else None)),
        encargado_id=data.encargado_id,
        cliente_nombre=cliente_nombre,
        cliente_telefono=cliente_telefono,
        descripcion_preparado=_descripcion_preparado(data.descripcion_preparado, producto, categoria),
        codigo_color=data.codigo_color,
        cantidad=data.cantidad,
        unidad=data.unidad,
        urgencia=data.urgencia,
        total=data.total,
        monto_a_cuenta=data.monto_a_cuenta or Decimal("0"),
        metodo_pago_adelanto=data.metodo_pago_adelanto,
        hora_recogida_estimada=data.hora_recogida_estimada,
        nota=data.nota,
        creado_por=current_user.id,
    )
    _recalcular_pago(orden)
    db.add(orden)
    db.flush()
    if orden.monto_a_cuenta > 0:
        sesion = _registrar_movimiento_caja(db, orden, current_user, orden.monto_a_cuenta, orden.metodo_pago_adelanto or "efectivo", f"Adelanto preparado #{orden.numero_preparado}")
        _crear_anticipo(db, orden, current_user, orden.monto_a_cuenta, orden.metodo_pago_adelanto or "efectivo", sesion)
    db.commit()
    db.refresh(orden)
    background_tasks.add_task(manager.broadcast, "preparado_creado", _prepared_event_payload(orden, "creado"))
    if orden.monto_a_cuenta and orden.monto_a_cuenta > 0:
        background_tasks.add_task(manager.broadcast, "caja_movimiento_creado", {"sucursal_id": str(orden.sucursal_id), "orden_id": str(orden.id), "tipo": "adelanto_preparado"})
    return _to_response(_attach_whatsapp(db, orden))


def _get_orden(db: Session, user: Usuario, orden_id: UUID) -> models.OrdenPreparado:
    orden = db.query(models.OrdenPreparado).filter(models.OrdenPreparado.id == orden_id).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden de preparado no encontrada")
    _scope_sucursal(user, orden.sucursal_id)
    return orden


@router.get("/cliente/{cliente_id}", response_model=schemas.PreparadosClienteResponse)
def listar_por_cliente(
    cliente_id: UUID,
    sucursal_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_preparados(current_user)
    scoped_sucursal = _scope_sucursal(current_user, sucursal_id)
    query = db.query(models.OrdenPreparado).filter(
        models.OrdenPreparado.cliente_id == cliente_id,
        models.OrdenPreparado.estado != "anulado",
        models.OrdenPreparado.cobrado == False,
    )
    if scoped_sucursal:
        query = query.filter(models.OrdenPreparado.sucursal_id == scoped_sucursal)
    ordenes = query.order_by(models.OrdenPreparado.numero_preparado.asc()).all()
    ant_query = db.query(models.AnticipoPreparado).filter(
        models.AnticipoPreparado.cliente_id == cliente_id,
        models.AnticipoPreparado.monto_disponible > 0,
        models.AnticipoPreparado.estado.in_(["disponible", "parcial"]),
    )
    if scoped_sucursal:
        ant_query = ant_query.filter(models.AnticipoPreparado.sucursal_id == scoped_sucursal)
    disponible = sum((a.monto_disponible or Decimal("0")) for a in ant_query.all())
    return schemas.PreparadosClienteResponse(
        ordenes=[_to_response(_attach_whatsapp(db, o)) for o in ordenes],
        anticipo_disponible=float(disponible),
    )


@router.patch("/{orden_id}", response_model=schemas.OrdenPreparadoResponse)
def actualizar_orden(orden_id: UUID, data: schemas.OrdenPreparadoUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_preparados(current_user)
    orden = _get_orden(db, current_user, orden_id)
    if orden.estado == "anulado":
        raise HTTPException(status_code=400, detail="No se puede editar una orden anulada")
    before_total = Decimal(str(orden.total or 0))
    for key, value in data.model_dump(exclude_unset=True).items():
        if key == "urgencia" and value not in URGENCIAS:
            raise HTTPException(status_code=400, detail="Urgencia inválida")
        if key == "producto_id":
            categoria_id = data.categoria_id if data.categoria_id is not None else orden.categoria_id
            _, producto = _validar_tipo_y_producto(db, categoria_id, value)
            orden.producto_id = value
            if producto and not orden.categoria_id:
                orden.categoria_id = producto.categoria_id
            continue
        if key == "categoria_id":
            _validar_tipo_y_producto(db, value, orden.producto_id)
            orden.categoria_id = value
            continue
        if key == "encargado_id":
            _validar_encargado(db, value, orden.sucursal_id)
            orden.encargado_id = value
            continue
        if key == "cliente_id" and value:
            cliente = db.query(sales_models.Cliente).filter(sales_models.Cliente.id == value).first()
            if not cliente:
                raise HTTPException(status_code=404, detail="Cliente no encontrado")
            orden.cliente_nombre = cliente.nombre_completo
            orden.cliente_telefono = cliente.telefono or orden.cliente_telefono
        setattr(orden, key, value)
    if Decimal(str(orden.total or 0)) != before_total:
        _recalcular_pago(orden)
    if not (orden.descripcion_preparado or "").strip():
        producto = db.query(Producto).filter(Producto.id == orden.producto_id).first() if orden.producto_id else None
        categoria = db.query(Categoria).filter(Categoria.id == orden.categoria_id).first() if orden.categoria_id else None
        orden.descripcion_preparado = _descripcion_preparado(None, producto, categoria)
    db.commit()
    db.refresh(orden)
    background_tasks.add_task(manager.broadcast, "preparado_actualizado", _prepared_event_payload(orden, "actualizado"))
    return _to_response(_attach_whatsapp(db, orden))


@router.post("/{orden_id}/estado/{estado}", response_model=schemas.OrdenPreparadoResponse)
def cambiar_estado(orden_id: UUID, estado: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_preparados(current_user)
    if estado not in ESTADOS or estado == "anulado":
        raise HTTPException(status_code=400, detail="Estado inválido")
    orden = _get_orden(db, current_user, orden_id)
    if orden.estado == "anulado":
        raise HTTPException(status_code=400, detail="No se puede cambiar una orden anulada")
    now = datetime.utcnow()
    orden.estado = estado
    if estado == "en_preparacion":
        orden.preparado_por = current_user.id
        orden.preparado_en = orden.preparado_en or now
    elif estado == "listo":
        orden.preparado_por = orden.preparado_por or current_user.id
        orden.listo_en = orden.listo_en or now
    elif estado == "recogido":
        orden.recogido_en = orden.recogido_en or now
    db.commit()
    db.refresh(orden)
    if estado == "listo":
        enviar_preparado_listo(db, orden, force=False)
        db.refresh(orden)
    background_tasks.add_task(manager.broadcast, "preparado_estado_actualizado", _prepared_event_payload(orden, "estado_actualizado"))
    return _to_response(_attach_whatsapp(db, orden))


@router.post("/{orden_id}/pago", response_model=schemas.OrdenPreparadoResponse)
def registrar_pago(orden_id: UUID, data: schemas.PagoPreparadoRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_preparados(current_user)
    orden = _get_orden(db, current_user, orden_id)
    if orden.estado == "anulado":
        raise HTTPException(status_code=400, detail="No se puede pagar una orden anulada")
    monto = Decimal(str(data.monto or 0)).quantize(Decimal("0.01"))
    if monto <= 0:
        raise HTTPException(status_code=400, detail="El monto debe ser mayor a cero")
    if monto > Decimal(str(orden.saldo or 0)):
        monto = Decimal(str(orden.saldo or 0)).quantize(Decimal("0.01"))
    sesion = _registrar_movimiento_caja(db, orden, current_user, monto, data.metodo_pago, f"Pago preparado #{orden.numero_preparado}")
    _crear_anticipo(db, orden, current_user, monto, data.metodo_pago, sesion)
    orden.monto_a_cuenta = (Decimal(str(orden.monto_a_cuenta or 0)) + monto).quantize(Decimal("0.01"))
    orden.metodo_pago_adelanto = data.metodo_pago
    _recalcular_pago(orden)
    db.commit()
    db.refresh(orden)
    background_tasks.add_task(manager.broadcast, "preparado_pago_actualizado", _prepared_event_payload(orden, "pago_actualizado"))
    background_tasks.add_task(manager.broadcast, "caja_movimiento_creado", {"sucursal_id": str(orden.sucursal_id), "orden_id": str(orden.id), "tipo": "pago_preparado"})
    return _to_response(_attach_whatsapp(db, orden))


@router.post("/{orden_id}/cobrado", response_model=schemas.OrdenPreparadoResponse)
def marcar_cobrado(orden_id: UUID, data: schemas.CerrarPreparadoRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_preparados(current_user)
    orden = _get_orden(db, current_user, orden_id)
    if orden.estado == "anulado":
        raise HTTPException(status_code=400, detail="No se puede cobrar una orden anulada")
    orden.cobrado = True
    orden.cobrado_en = orden.cobrado_en or datetime.utcnow()
    if data.venta_id:
        venta = db.query(Venta).filter(Venta.id == data.venta_id).first()
        if venta:
            orden.venta_id = venta.id
            venta.orden_preparado_id = orden.id
    db.commit()
    db.refresh(orden)
    background_tasks.add_task(manager.broadcast, "preparado_actualizado", _prepared_event_payload(orden, "cobrado"))
    return _to_response(_attach_whatsapp(db, orden))


@router.post("/{orden_id}/anular", response_model=schemas.OrdenPreparadoResponse)
def anular_orden(orden_id: UUID, data: schemas.AnularPreparadoRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_preparados(current_user)
    orden = _get_orden(db, current_user, orden_id)
    if orden.estado == "anulado":
        return _to_response(_attach_whatsapp(db, orden))
    orden.estado = "anulado"
    orden.anulado_en = datetime.utcnow()
    orden.anulado_por = current_user.id
    orden.motivo_anulacion = data.motivo
    db.commit()
    db.refresh(orden)
    background_tasks.add_task(manager.broadcast, "preparado_anulado", _prepared_event_payload(orden, "anulado"))
    return _to_response(_attach_whatsapp(db, orden))


@router.post("/{orden_id}/whatsapp/listo", response_model=schemas.OrdenPreparadoResponse)
def reenviar_whatsapp_listo(orden_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_preparados(current_user)
    orden = _get_orden(db, current_user, orden_id)
    if orden.estado == "anulado":
        raise HTTPException(status_code=400, detail="No se puede enviar WhatsApp de una orden anulada")
    enviar_preparado_listo(db, orden, force=True)
    db.refresh(orden)
    return _to_response(_attach_whatsapp(db, orden))


@router.post("/{orden_id}/whatsapp/manual-abierto", response_model=schemas.OrdenPreparadoResponse)
def registrar_whatsapp_manual_abierto(orden_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_preparados(current_user)
    orden = _get_orden(db, current_user, orden_id)
    if orden.estado == "anulado":
        raise HTTPException(status_code=400, detail="No se puede enviar WhatsApp de una orden anulada")
    registrar_manual_abierto(db, orden)
    db.refresh(orden)
    return _to_response(_attach_whatsapp(db, orden))
