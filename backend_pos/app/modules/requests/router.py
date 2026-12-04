from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_cuenta_admin_access, is_admin, is_superadmin, require_user_cuenta_admin
from app.core.timezone import utc_now, utc_to_local_iso
from app.core.websocket_manager import manager
from app.core.search import contains_all_terms_without_accents
from app.modules.auth.models import Usuario
from app.modules.inventory.models import Sucursal
from app.modules.requests import models, schemas

router = APIRouter(prefix="/requests", tags=["Requests"])

ESTADOS = {"pendiente", "en_revision", "aprobada", "rechazada", "ejecutada", "cancelada"}
PRIORIDADES = {"baja", "normal", "alta", "urgente"}


def _permisos(user: Usuario) -> set[str]:
    if is_admin(user) or is_superadmin(user):
        return {"*"}
    return {p.codigo for p in (getattr(getattr(user, "rol", None), "permisos", []) or [])}


def _require_solicitudes(user: Usuario):
    if is_admin(user) or is_superadmin(user):
        return
    if "solicitudes" not in _permisos(user):
        raise HTTPException(status_code=403, detail="No autorizado: solicitudes")


def _nombre_usuario(user: Optional[Usuario]) -> Optional[str]:
    if not user:
        return None
    return user.nombre_completo or user.nombre_usuario


def _to_response(db: Session, solicitud: models.Solicitud) -> schemas.SolicitudResponse:
    solicitante = db.query(Usuario).filter(Usuario.id == solicitud.solicitante_id).first()
    resolvedor = db.query(Usuario).filter(Usuario.id == solicitud.resuelto_por).first() if solicitud.resuelto_por else None
    sucursal = db.query(Sucursal).filter(Sucursal.id == solicitud.sucursal_id).first() if solicitud.sucursal_id else None
    return schemas.SolicitudResponse(
        id=solicitud.id,
        tipo=solicitud.tipo,
        modulo=solicitud.modulo,
        titulo=solicitud.titulo,
        descripcion=solicitud.descripcion,
        prioridad=solicitud.prioridad,
        estado=solicitud.estado,
        referencia_id=solicitud.referencia_id,
        referencia_label=solicitud.referencia_label,
        respuesta=solicitud.respuesta,
        solicitante_id=solicitud.solicitante_id,
        solicitante_nombre=_nombre_usuario(solicitante),
        sucursal_id=solicitud.sucursal_id,
        sucursal_nombre=sucursal.nombre if sucursal else None,
        resuelto_por=solicitud.resuelto_por,
        resuelto_por_nombre=_nombre_usuario(resolvedor),
        creado_en=utc_to_local_iso(solicitud.creado_en),
        actualizado_en=utc_to_local_iso(solicitud.actualizado_en),
        resuelto_en=utc_to_local_iso(solicitud.resuelto_en),
    )


@router.get("", response_model=schemas.SolicitudesListResponse)
def listar_solicitudes(
    estado: Optional[str] = None,
    tipo: Optional[str] = None,
    modulo: Optional[str] = None,
    referencia_id: Optional[str] = None,
    q: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    query = db.query(models.Solicitud)
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        query = query.outerjoin(Sucursal, models.Solicitud.sucursal_id == Sucursal.id).filter(Sucursal.cuenta_admin_id == require_user_cuenta_admin(current_user))
    else:
        query = query.filter(models.Solicitud.solicitante_id == current_user.id)
    if estado and estado != "todos":
        query = query.filter(models.Solicitud.estado == estado)
    if tipo and tipo != "todos":
        query = query.filter(models.Solicitud.tipo == tipo)
    if modulo and modulo != "todos":
        query = query.filter(models.Solicitud.modulo == modulo)
    if referencia_id:
        query = query.filter(models.Solicitud.referencia_id == referencia_id)
    if q and q.strip():
        query = query.filter(contains_all_terms_without_accents([
            models.Solicitud.titulo, models.Solicitud.descripcion, models.Solicitud.referencia_label,
        ], q))
    total = query.count()
    rows = query.order_by(models.Solicitud.creado_en.desc()).offset(skip).limit(min(limit, 200)).all()
    return schemas.SolicitudesListResponse(solicitudes=[_to_response(db, row) for row in rows], total=total)


@router.post("", response_model=schemas.SolicitudResponse, status_code=status.HTTP_201_CREATED)
def crear_solicitud(data: schemas.SolicitudCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    if data.prioridad not in PRIORIDADES:
        raise HTTPException(status_code=400, detail="Prioridad inválida")
    solicitud = models.Solicitud(
        tipo=data.tipo,
        modulo=data.modulo,
        titulo=data.titulo.strip(),
        descripcion=data.descripcion.strip(),
        prioridad=data.prioridad,
        referencia_id=data.referencia_id,
        referencia_label=data.referencia_label,
        solicitante_id=current_user.id,
        sucursal_id=current_user.sucursal_id,
    )
    db.add(solicitud)
    db.commit()
    db.refresh(solicitud)
    background_tasks.add_task(manager.broadcast, "solicitud_creada", {"solicitud_id": str(solicitud.id), "solicitante_id": str(current_user.id), "sucursal_id": str(solicitud.sucursal_id) if solicitud.sucursal_id else None, "estado": solicitud.estado})
    return _to_response(db, solicitud)


@router.patch("/{solicitud_id}/estado", response_model=schemas.SolicitudResponse)
def actualizar_estado(solicitud_id: UUID, data: schemas.SolicitudStatusUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    solicitud = db.query(models.Solicitud).filter(models.Solicitud.id == solicitud_id).first()
    if not solicitud:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        if solicitud.sucursal_id:
            sucursal = db.query(Sucursal).filter(Sucursal.id == solicitud.sucursal_id).first()
            if not sucursal:
                raise HTTPException(status_code=404, detail="Sucursal no encontrada")
            assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    else:
        if solicitud.solicitante_id != current_user.id or data.estado != "cancelada" or solicitud.estado not in {"pendiente", "en_revision"}:
            raise HTTPException(status_code=403, detail="Solo administración puede resolver solicitudes")
    if data.estado not in ESTADOS:
        raise HTTPException(status_code=400, detail="Estado inválido")
    solicitud.estado = data.estado
    if data.respuesta is not None:
        solicitud.respuesta = data.respuesta
    if is_admin(current_user) or is_superadmin(current_user) or data.estado in {"cancelada", "aprobada", "rechazada", "ejecutada"}:
        solicitud.resuelto_por = current_user.id
        solicitud.resuelto_en = utc_now()
    db.commit()
    db.refresh(solicitud)
    background_tasks.add_task(manager.broadcast, "solicitud_actualizada", {"solicitud_id": str(solicitud.id), "solicitante_id": str(solicitud.solicitante_id), "sucursal_id": str(solicitud.sucursal_id) if solicitud.sucursal_id else None, "estado": solicitud.estado})
    return _to_response(db, solicitud)
