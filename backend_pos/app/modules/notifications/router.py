from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.modules.auth.models import Usuario
from app.modules.notifications import models, schemas

router = APIRouter(prefix="/notifications", tags=["Notificaciones"])


def _is_admin(current_user: Usuario) -> bool:
    return current_user.rol == "admin"


@router.get("", response_model=schemas.NotificacionesList)
def listar_notificaciones(
    solo_no_leidas: bool = False,
    limite: int = 50,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    try:
        query = db.query(models.Notificacion).filter(
            models.Notificacion.usuario_id == current_user.id
        )
        if solo_no_leidas:
            query = query.filter(models.Notificacion.leida == False)
        total_no_leidas = db.query(models.Notificacion).filter(
            models.Notificacion.usuario_id == current_user.id,
            models.Notificacion.leida == False,
        ).count()
        items = query.order_by(models.Notificacion.creado_en.desc()).limit(limite).all()
        return schemas.NotificacionesList(
            items=[schemas.NotificacionOut.model_validate(n) for n in items],
            no_leidas=total_no_leidas,
        )
    except ProgrammingError:
        db.rollback()
        return schemas.NotificacionesList(items=[], no_leidas=0)


@router.put("/{notificacion_id}/leer", response_model=schemas.NotificacionOut)
def marcar_leida(
    notificacion_id: str,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    try:
        n = db.query(models.Notificacion).filter(
            models.Notificacion.id == notificacion_id,
            models.Notificacion.usuario_id == current_user.id,
        ).first()
    except ProgrammingError:
        db.rollback()
        raise HTTPException(status_code=404, detail="Notificación no encontrada")
    if not n:
        raise HTTPException(status_code=404, detail="Notificación no encontrada")
    n.leida = True
    db.commit()
    db.refresh(n)
    return schemas.NotificacionOut.model_validate(n)


@router.put("/leer-todas")
def marcar_todas_leidas(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    try:
        db.query(models.Notificacion).filter(
            models.Notificacion.usuario_id == current_user.id,
            models.Notificacion.leida == False,
        ).update({"leida": True})
        db.commit()
    except ProgrammingError:
        db.rollback()
    return {"ok": True}
