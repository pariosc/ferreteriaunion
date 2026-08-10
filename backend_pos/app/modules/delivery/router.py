from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_almacen_access, assert_sucursal_access, is_admin, require_user_sucursal
from app.core.timezone import utc_to_local_iso
from app.core.websocket_manager import manager
from app.modules.auth.models import Usuario
from app.modules.delivery import models, schemas
from app.modules.sales import crud as sales_crud
from app.modules.sales import schemas as sales_schemas


router = APIRouter(prefix="/delivery", tags=["Delivery"])


def _permisos(user: Usuario) -> set[str]:
    if is_admin(user):
        return {"*"}
    return {p.codigo for p in (getattr(getattr(user, "rol", None), "permisos", []) or [])}


def _has_any(user: Usuario, required: list[str]) -> bool:
    if is_admin(user):
        return True
    permisos = _permisos(user)
    return any(p in permisos for p in required)


def _require_any(user: Usuario, required: list[str], detail: str):
    if not _has_any(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _serialize(proforma: models.DeliveryProforma) -> dict:
    return {
        "id": proforma.id,
        "offline_id": proforma.offline_id,
        "usuario_id": proforma.usuario_id,
        "usuario_nombre": (proforma.usuario.nombre_completo or proforma.usuario.nombre_usuario) if proforma.usuario else None,
        "sucursal_id": proforma.sucursal_id,
        "sucursal_nombre": proforma.sucursal.nombre if proforma.sucursal else None,
        "almacen_id": proforma.almacen_id,
        "almacen_nombre": proforma.almacen.nombre if proforma.almacen else None,
        "nombre_referencial": proforma.nombre_referencial,
        "cliente_id": proforma.cliente_id,
        "cliente_nombre": proforma.cliente_nombre,
        "cliente_telefono": proforma.cliente_telefono,
        "total_bruto": proforma.total_bruto,
        "descuento": proforma.descuento or Decimal("0"),
        "descuento_tipo": proforma.descuento_tipo or "bs",
        "total": proforma.total,
        "metodo_pago": proforma.metodo_pago or "efectivo",
        "estado": proforma.estado,
        "latitud": proforma.latitud,
        "longitud": proforma.longitud,
        "accuracy": proforma.accuracy,
        "ubicacion_registrada_en": utc_to_local_iso(proforma.ubicacion_registrada_en),
        "nota_ubicacion": proforma.nota_ubicacion,
        "delivery_asignado_id": proforma.delivery_asignado_id,
        "delivery_asignado_nombre": (proforma.delivery_asignado.nombre_completo or proforma.delivery_asignado.nombre_usuario) if proforma.delivery_asignado else None,
        "fecha_entrega": utc_to_local_iso(proforma.fecha_entrega),
        "prioridad": proforma.prioridad or "normal",
        "direccion_referencia": proforma.direccion_referencia,
        "lugar_nombre": proforma.lugar_nombre,
        "estado_delivery": proforma.estado_delivery or "pendiente",
        "monto_a_cobrar": proforma.monto_a_cobrar,
        "monto_cobrado": proforma.monto_cobrado or Decimal("0"),
        "resultado_visita": proforma.resultado_visita,
        "nota_delivery": proforma.nota_delivery,
        "entregado_en": utc_to_local_iso(proforma.entregado_en),
        "cobrado_en": utc_to_local_iso(proforma.cobrado_en),
        "venta_id": proforma.venta_id,
        "creado_en": utc_to_local_iso(proforma.creado_en),
        "sincronizado_en": utc_to_local_iso(proforma.sincronizado_en),
        "detalles": [
            {
                "id": d.id,
                "proforma_id": d.proforma_id,
                "producto_id": d.producto_id,
                "cantidad": d.cantidad,
                "costo_unitario": d.costo_unitario,
                "precio_unitario": d.precio_unitario,
                "subtotal": d.subtotal,
                "nota_adicional": d.nota_adicional,
                "es_componente_auto": d.es_componente_auto or False,
                "producto_principal_id": d.producto_principal_id,
                "componente_desemparejado": d.componente_desemparejado or False,
                "producto_nombre": d.producto.nombre if d.producto else None,
                "producto_codigo": d.producto.codigo if d.producto else None,
            }
            for d in proforma.detalles
        ],
    }


def _serialize_ubicacion(ubicacion: models.DeliveryUbicacionRegistro) -> dict:
    return {
        "id": ubicacion.id,
        "offline_id": ubicacion.offline_id,
        "usuario_id": ubicacion.usuario_id,
        "usuario_nombre": (ubicacion.usuario.nombre_completo or ubicacion.usuario.nombre_usuario) if ubicacion.usuario else None,
        "sucursal_id": ubicacion.sucursal_id,
        "sucursal_nombre": ubicacion.sucursal.nombre if ubicacion.sucursal else None,
        "latitud": ubicacion.latitud,
        "longitud": ubicacion.longitud,
        "accuracy": ubicacion.accuracy,
        "registrada_en": utc_to_local_iso(ubicacion.registrada_en),
        "lugar_nombre": ubicacion.lugar_nombre,
        "tipo_visita": ubicacion.tipo_visita,
        "resultado": ubicacion.resultado,
        "nota": ubicacion.nota,
        "sincronizado_en": utc_to_local_iso(ubicacion.sincronizado_en),
    }


def _event_payload(proforma: models.DeliveryProforma, action: str, delivery_anterior_id: UUID | None = None) -> dict:
    return {
        "event_action": action,
        "proforma_id": str(proforma.id),
        "sucursal_id": str(proforma.sucursal_id),
        "usuario_id": str(proforma.usuario_id) if proforma.usuario_id else None,
        "delivery_asignado_id": str(proforma.delivery_asignado_id) if proforma.delivery_asignado_id else None,
        "delivery_anterior_id": str(delivery_anterior_id) if delivery_anterior_id else None,
        "estado": proforma.estado,
        "estado_delivery": proforma.estado_delivery,
        "sincronizado_en": utc_to_local_iso(proforma.sincronizado_en),
    }


def _related_delivery_users(proforma: models.DeliveryProforma, *extra_ids: UUID | None) -> list[str]:
    ids = [proforma.usuario_id, proforma.delivery_asignado_id, *extra_ids]
    return [str(uid) for uid in ids if uid]


def _get_proforma(db: Session, proforma_id: UUID, user: Usuario) -> models.DeliveryProforma:
    proforma = db.query(models.DeliveryProforma).options(
        selectinload(models.DeliveryProforma.detalles).selectinload(models.DeliveryProformaDetalle.producto),
        selectinload(models.DeliveryProforma.usuario),
        selectinload(models.DeliveryProforma.delivery_asignado),
        selectinload(models.DeliveryProforma.sucursal),
        selectinload(models.DeliveryProforma.almacen),
    ).filter(models.DeliveryProforma.id == proforma_id).first()
    if not proforma:
        raise HTTPException(status_code=404, detail="Proforma delivery no encontrada")
    if is_admin(user):
        return proforma
    if _has_any(user, ["ventas"]):
        if proforma.sucursal_id != require_user_sucursal(user):
            raise HTTPException(status_code=403, detail="No autorizado para esta sucursal")
    elif proforma.usuario_id != user.id and proforma.delivery_asignado_id != user.id:
        raise HTTPException(status_code=403, detail="No autorizado")
    return proforma


@router.post("/proformas/sync", response_model=schemas.DeliveryProformaSyncResponse, status_code=status.HTTP_201_CREATED)
def sincronizar_proformas(
    data: schemas.DeliveryProformaSyncRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any(current_user, ["delivery", "delivery_proformas", "ventas"], "No autorizado: delivery")
    result = []
    for item in data.proformas:
        if not item.detalles:
            raise HTTPException(status_code=400, detail="La proforma debe tener al menos un detalle")
        existente = db.query(models.DeliveryProforma).filter(models.DeliveryProforma.offline_id == item.offline_id).first()
        if existente:
            result.append({"offline_id": item.offline_id, "id": existente.id, "estado": existente.estado, "duplicada": True})
            continue
        if not is_admin(current_user):
            user_sucursal = require_user_sucursal(current_user)
            if user_sucursal != item.sucursal_id:
                raise HTTPException(status_code=403, detail="No autorizado para esta sucursal")
        else:
            assert_sucursal_access(current_user, item.sucursal_id)
        assert_almacen_access(db, current_user, item.almacen_id)
        proforma = models.DeliveryProforma(
            offline_id=item.offline_id,
            usuario_id=current_user.id,
            sucursal_id=item.sucursal_id,
            almacen_id=item.almacen_id,
            nombre_referencial=item.nombre_referencial.strip(),
            total_bruto=item.total_bruto,
            descuento=item.descuento or Decimal("0"),
            descuento_tipo=item.descuento_tipo or "bs",
            total=item.total,
            metodo_pago=item.metodo_pago or "efectivo",
            estado="sincronizada",
            prioridad=item.prioridad or "normal",
            direccion_referencia=item.direccion_referencia,
            lugar_nombre=item.lugar_nombre,
            monto_a_cobrar=item.monto_a_cobrar,
            creado_en=item.creado_en or datetime.utcnow(),
        )
        if item.ubicacion:
            proforma.latitud = item.ubicacion.latitud
            proforma.longitud = item.ubicacion.longitud
            proforma.accuracy = item.ubicacion.accuracy
            proforma.ubicacion_registrada_en = item.ubicacion.registrada_en or datetime.utcnow()
            proforma.nota_ubicacion = item.ubicacion.nota
        db.add(proforma)
        db.flush()
        for detalle in item.detalles:
            db.add(models.DeliveryProformaDetalle(
                proforma_id=proforma.id,
                producto_id=detalle.producto_id,
                cantidad=detalle.cantidad,
                costo_unitario=detalle.costo_unitario or Decimal("0"),
                precio_unitario=detalle.precio_unitario,
                subtotal=detalle.subtotal,
                nota_adicional=detalle.nota_adicional,
                es_componente_auto=detalle.es_componente_auto or False,
                producto_principal_id=detalle.producto_principal_id,
                componente_desemparejado=detalle.componente_desemparejado or False,
            ))
        result.append({"offline_id": item.offline_id, "id": proforma.id, "estado": proforma.estado, "duplicada": False})
        background_tasks.add_task(
            manager.broadcast_delivery_update,
            "delivery_proforma_creada",
            _event_payload(proforma, "creada"),
            str(proforma.sucursal_id),
            _related_delivery_users(proforma),
        )
    db.commit()
    return {"sincronizadas": result}


@router.get("/proformas", response_model=list[schemas.DeliveryProformaResponse])
def listar_proformas(
    estado: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any(current_user, ["delivery", "delivery_proformas", "ventas"], "No autorizado: delivery")
    query = db.query(models.DeliveryProforma).options(
        selectinload(models.DeliveryProforma.detalles).selectinload(models.DeliveryProformaDetalle.producto),
        selectinload(models.DeliveryProforma.usuario),
        selectinload(models.DeliveryProforma.delivery_asignado),
        selectinload(models.DeliveryProforma.sucursal),
        selectinload(models.DeliveryProforma.almacen),
    )
    if estado:
        query = query.filter(models.DeliveryProforma.estado == estado)
    if not is_admin(current_user):
        if _has_any(current_user, ["ventas"]):
            query = query.filter(models.DeliveryProforma.sucursal_id == require_user_sucursal(current_user))
        else:
            query = query.filter(models.DeliveryProforma.usuario_id == current_user.id)
    return [_serialize(p) for p in query.order_by(models.DeliveryProforma.creado_en.desc()).limit(500).all()]


@router.get("/proformas/{proforma_id}", response_model=schemas.DeliveryProformaResponse)
def obtener_proforma(proforma_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any(current_user, ["delivery", "delivery_proformas", "ventas"], "No autorizado: delivery")
    return _serialize(_get_proforma(db, proforma_id, current_user))


@router.get("/repartidores", response_model=list[schemas.DeliveryRepartidorResponse])
def listar_repartidores(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any(current_user, ["ventas"], "No autorizado: delivery admin")
    query = db.query(Usuario).options(
        selectinload(Usuario.rol),
        selectinload(Usuario.sucursal),
    ).filter(Usuario.esta_activo.is_(True))
    if not is_admin(current_user):
        query = query.filter(Usuario.sucursal_id == require_user_sucursal(current_user))
    repartidores = [u for u in query.order_by(Usuario.nombre_completo.asc().nullslast(), Usuario.nombre_usuario.asc()).all() if _has_any(u, ["delivery", "delivery_proformas"])]
    return [
        {
            "id": u.id,
            "nombre_usuario": u.nombre_usuario,
            "nombre_completo": u.nombre_completo,
            "sucursal_id": u.sucursal_id,
            "sucursal_nombre": u.sucursal.nombre if u.sucursal else None,
        }
        for u in repartidores
    ]


@router.post("/proformas/{proforma_id}/asignar", response_model=schemas.DeliveryProformaResponse)
def asignar_proforma(
    proforma_id: UUID,
    data: schemas.DeliveryAsignarRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any(current_user, ["ventas"], "No autorizado: delivery admin")
    proforma = _get_proforma(db, proforma_id, current_user)
    delivery_asignado = None
    if data.delivery_asignado_id:
        delivery_asignado = db.query(Usuario).filter(Usuario.id == data.delivery_asignado_id).first()
        if not delivery_asignado:
            raise HTTPException(status_code=404, detail="Delivery no encontrado")
        if not is_admin(current_user) and delivery_asignado.sucursal_id != require_user_sucursal(current_user):
            raise HTTPException(status_code=403, detail="No autorizado para asignar este delivery")
        if not _has_any(delivery_asignado, ["delivery", "delivery_proformas"]):
            raise HTTPException(status_code=400, detail="El usuario no tiene permisos de delivery")
    delivery_anterior_id = proforma.delivery_asignado_id
    proforma.delivery_asignado_id = data.delivery_asignado_id
    proforma.fecha_entrega = data.fecha_entrega
    proforma.prioridad = data.prioridad or "normal"
    proforma.direccion_referencia = data.direccion_referencia
    proforma.lugar_nombre = data.lugar_nombre
    proforma.monto_a_cobrar = data.monto_a_cobrar
    proforma.nota_delivery = data.nota_delivery
    proforma.estado_delivery = "asignada" if data.delivery_asignado_id else "pendiente"
    db.commit()
    proforma = _get_proforma(db, proforma_id, current_user)
    background_tasks.add_task(
        manager.broadcast_delivery_update,
        "delivery_proforma_asignada",
        _event_payload(proforma, "asignada", delivery_anterior_id),
        str(proforma.sucursal_id),
        _related_delivery_users(proforma, delivery_anterior_id),
    )
    return _serialize(proforma)


@router.get("/entregas/mias", response_model=list[schemas.DeliveryProformaResponse])
def listar_mis_entregas(
    estado_delivery: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any(current_user, ["delivery", "delivery_proformas"], "No autorizado: delivery")
    query = db.query(models.DeliveryProforma).options(
        selectinload(models.DeliveryProforma.detalles).selectinload(models.DeliveryProformaDetalle.producto),
        selectinload(models.DeliveryProforma.usuario),
        selectinload(models.DeliveryProforma.delivery_asignado),
        selectinload(models.DeliveryProforma.sucursal),
        selectinload(models.DeliveryProforma.almacen),
    ).filter(models.DeliveryProforma.delivery_asignado_id == current_user.id)
    if estado_delivery:
        query = query.filter(models.DeliveryProforma.estado_delivery == estado_delivery)
    return [_serialize(p) for p in query.order_by(models.DeliveryProforma.fecha_entrega.asc().nullslast(), models.DeliveryProforma.creado_en.desc()).limit(300).all()]


@router.post("/proformas/{proforma_id}/estado-delivery", response_model=schemas.DeliveryProformaResponse)
def actualizar_estado_delivery(
    proforma_id: UUID,
    data: schemas.DeliveryEstadoRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any(current_user, ["delivery", "delivery_proformas"], "No autorizado: delivery")
    proforma = _get_proforma(db, proforma_id, current_user)
    if proforma.delivery_asignado_id != current_user.id and not is_admin(current_user):
        raise HTTPException(status_code=403, detail="Solo el delivery asignado puede actualizar esta entrega")
    estados_validos = {"asignada", "en_ruta", "visitada", "entregada", "cobrada", "fallida", "cancelada"}
    if data.estado_delivery not in estados_validos:
        raise HTTPException(status_code=400, detail="Estado delivery inválido")
    now = datetime.utcnow()
    proforma.estado_delivery = data.estado_delivery
    proforma.resultado_visita = data.resultado_visita
    if data.monto_cobrado is not None:
        proforma.monto_cobrado = data.monto_cobrado
    proforma.nota_delivery = data.nota_delivery
    if data.estado_delivery == "entregada" and not proforma.entregado_en:
        proforma.entregado_en = now
    if data.estado_delivery == "cobrada" and not proforma.cobrado_en:
        proforma.cobrado_en = now
        if not proforma.entregado_en:
            proforma.entregado_en = now
    if data.ubicacion:
        proforma.latitud = data.ubicacion.latitud
        proforma.longitud = data.ubicacion.longitud
        proforma.accuracy = data.ubicacion.accuracy
        proforma.ubicacion_registrada_en = data.ubicacion.registrada_en or now
        proforma.nota_ubicacion = data.ubicacion.nota
        db.add(models.DeliveryUbicacionRegistro(
            offline_id=f"entrega-{proforma.id}-{int(now.timestamp() * 1000)}",
            usuario_id=current_user.id,
            sucursal_id=proforma.sucursal_id,
            latitud=data.ubicacion.latitud,
            longitud=data.ubicacion.longitud,
            accuracy=data.ubicacion.accuracy,
            registrada_en=data.ubicacion.registrada_en or now,
            lugar_nombre=data.ubicacion.lugar_nombre or proforma.lugar_nombre or proforma.nombre_referencial,
            tipo_visita="entrega",
            resultado=data.resultado_visita or data.estado_delivery,
            nota=data.ubicacion.nota or data.nota_delivery,
        ))
    db.commit()
    proforma = _get_proforma(db, proforma_id, current_user)
    background_tasks.add_task(
        manager.broadcast_delivery_update,
        "delivery_estado_actualizado",
        _event_payload(proforma, "estado_actualizado"),
        str(proforma.sucursal_id),
        _related_delivery_users(proforma),
    )
    return _serialize(proforma)


@router.post("/ubicaciones/sync", response_model=schemas.DeliveryUbicacionSyncResponse, status_code=status.HTTP_201_CREATED)
def sincronizar_ubicaciones(
    data: schemas.DeliveryUbicacionSyncRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any(current_user, ["delivery", "delivery_proformas"], "No autorizado: delivery")
    result = []
    for item in data.ubicaciones:
        existente = db.query(models.DeliveryUbicacionRegistro).filter(models.DeliveryUbicacionRegistro.offline_id == item.offline_id).first()
        if existente:
            result.append({"offline_id": item.offline_id, "id": existente.id, "duplicada": True})
            continue
        if not is_admin(current_user):
            user_sucursal = require_user_sucursal(current_user)
            if user_sucursal != item.sucursal_id:
                raise HTTPException(status_code=403, detail="No autorizado para esta sucursal")
        else:
            assert_sucursal_access(current_user, item.sucursal_id)
        ubicacion = models.DeliveryUbicacionRegistro(
            offline_id=item.offline_id,
            usuario_id=current_user.id,
            sucursal_id=item.sucursal_id,
            latitud=item.latitud,
            longitud=item.longitud,
            accuracy=item.accuracy,
            registrada_en=item.registrada_en or datetime.utcnow(),
            lugar_nombre=(item.lugar_nombre or None),
            tipo_visita=(item.tipo_visita or None),
            resultado=(item.resultado or None),
            nota=item.nota,
        )
        db.add(ubicacion)
        db.flush()
        result.append({"offline_id": item.offline_id, "id": ubicacion.id, "duplicada": False})
        background_tasks.add_task(
            manager.broadcast_delivery_update,
            "delivery_ubicacion_actualizada",
            {"event_action": "ubicacion_sync", "ubicacion_id": str(ubicacion.id), "sucursal_id": str(ubicacion.sucursal_id), "usuario_id": str(current_user.id)},
            str(ubicacion.sucursal_id),
            [str(current_user.id)],
        )
    db.commit()
    return {"sincronizadas": result}


@router.get("/ubicaciones", response_model=list[schemas.DeliveryUbicacionResponse])
def listar_ubicaciones(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any(current_user, ["delivery", "delivery_proformas", "ventas"], "No autorizado: delivery")
    query = db.query(models.DeliveryUbicacionRegistro).options(
        selectinload(models.DeliveryUbicacionRegistro.usuario),
        selectinload(models.DeliveryUbicacionRegistro.sucursal),
    )
    if not is_admin(current_user):
        if _has_any(current_user, ["ventas"]):
            query = query.filter(models.DeliveryUbicacionRegistro.sucursal_id == require_user_sucursal(current_user))
        else:
            query = query.filter(models.DeliveryUbicacionRegistro.usuario_id == current_user.id)
    ubicaciones = query.order_by(models.DeliveryUbicacionRegistro.registrada_en.desc()).limit(1000).all()
    return [_serialize_ubicacion(u) for u in ubicaciones]


@router.post("/ubicaciones/live", response_model=schemas.DeliveryUbicacionResponse, status_code=status.HTTP_201_CREATED)
async def registrar_ubicacion_live(
    data: schemas.DeliveryUbicacion,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any(current_user, ["delivery", "delivery_proformas"], "No autorizado: delivery")
    sucursal_id = require_user_sucursal(current_user) if not is_admin(current_user) else current_user.sucursal_id
    if not sucursal_id:
        raise HTTPException(status_code=403, detail="El usuario no tiene sucursal asignada")
    ubicacion = models.DeliveryUbicacionRegistro(
        offline_id=f"live-{current_user.id}-{int(datetime.utcnow().timestamp() * 1000)}",
        usuario_id=current_user.id,
        sucursal_id=sucursal_id,
        latitud=data.latitud,
        longitud=data.longitud,
        accuracy=data.accuracy,
        registrada_en=data.registrada_en or datetime.utcnow(),
        lugar_nombre=(data.lugar_nombre or None),
        tipo_visita=(data.tipo_visita or None),
        resultado=(data.resultado or None),
        nota=data.nota,
    )
    db.add(ubicacion)
    db.commit()
    ubicacion = db.query(models.DeliveryUbicacionRegistro).options(
        selectinload(models.DeliveryUbicacionRegistro.usuario),
        selectinload(models.DeliveryUbicacionRegistro.sucursal),
    ).filter(models.DeliveryUbicacionRegistro.id == ubicacion.id).first()
    payload = _serialize_ubicacion(ubicacion)
    await manager.broadcast_delivery_update(
        "delivery_ubicacion_live",
        payload,
        str(sucursal_id),
        [str(current_user.id)],
    )
    return payload


@router.post("/proformas/{proforma_id}/ubicacion", response_model=schemas.DeliveryProformaResponse)
def registrar_ubicacion(
    proforma_id: UUID,
    data: schemas.DeliveryUbicacion,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any(current_user, ["delivery", "delivery_proformas"], "No autorizado: delivery")
    proforma = _get_proforma(db, proforma_id, current_user)
    if proforma.usuario_id != current_user.id and not is_admin(current_user):
        raise HTTPException(status_code=403, detail="Solo el delivery dueño puede registrar ubicación")
    proforma.latitud = data.latitud
    proforma.longitud = data.longitud
    proforma.accuracy = data.accuracy
    proforma.ubicacion_registrada_en = data.registrada_en or datetime.utcnow()
    proforma.nota_ubicacion = data.nota
    db.commit()
    proforma = _get_proforma(db, proforma_id, current_user)
    background_tasks.add_task(
        manager.broadcast_delivery_update,
        "delivery_ubicacion_actualizada",
        _event_payload(proforma, "ubicacion_actualizada"),
        str(proforma.sucursal_id),
        _related_delivery_users(proforma),
    )
    return _serialize(proforma)


@router.post("/proformas/{proforma_id}/convertir-venta")
def convertir_a_venta(
    proforma_id: UUID,
    data: schemas.DeliveryConvertirVentaRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any(current_user, ["ventas"], "No autorizado: ventas")
    proforma = _get_proforma(db, proforma_id, current_user)
    if proforma.estado == "convertida":
        raise HTTPException(status_code=400, detail="La proforma ya fue convertida")
    venta_data = sales_schemas.VentaCreate(
        sucursal_id=proforma.sucursal_id,
        almacen_id=proforma.almacen_id,
        cliente_id=data.cliente_id,
        total_bruto=proforma.total_bruto,
        total=proforma.total,
        descuento=proforma.descuento or Decimal("0"),
        descuento_tipo=proforma.descuento_tipo or "bs",
        metodo_pago=data.metodo_pago or proforma.metodo_pago or "efectivo",
        detalles=[
            sales_schemas.DetalleVentaCreate(
                producto_id=d.producto_id,
                cantidad=d.cantidad,
                costo_unitario=d.costo_unitario,
                precio_unitario=d.precio_unitario,
                subtotal=d.subtotal,
                nota_adicional=d.nota_adicional,
                es_componente_auto=d.es_componente_auto or False,
                producto_principal_id=d.producto_principal_id,
                componente_desemparejado=d.componente_desemparejado or False,
            )
            for d in proforma.detalles
        ],
    )
    venta = sales_crud.crear_venta(db, venta_data, current_user.id)
    proforma.estado = "convertida"
    proforma.venta_id = venta.id
    proforma.convertido_por = current_user.id
    proforma.convertido_en = datetime.utcnow()
    db.commit()
    db.refresh(venta)
    background_tasks.add_task(
        manager.broadcast_delivery_update,
        "delivery_proforma_convertida",
        _event_payload(proforma, "convertida"),
        str(proforma.sucursal_id),
        _related_delivery_users(proforma),
    )
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "delivery_convertida", "proforma_id": str(proforma.id), "venta_id": str(venta.id)})
    return {"success": True, "venta_id": str(venta.id), "numero_nota": venta.numero_nota}
