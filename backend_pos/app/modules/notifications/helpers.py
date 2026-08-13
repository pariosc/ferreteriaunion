from uuid import UUID
from sqlalchemy.orm import Session
from sqlalchemy import func
from sqlalchemy.exc import ProgrammingError
from app.modules.notifications import models
from app.modules.auth.models import Usuario, Rol
from app.core.websocket_manager import manager


def crear_notificacion(
    db: Session,
    usuario_id: UUID,
    tipo: str,
    titulo: str,
    mensaje: str | None = None,
    referencia_tipo: str | None = None,
    referencia_id: UUID | None = None,
) -> models.Notificacion:
    n = models.Notificacion(
        usuario_id=usuario_id,
        tipo=tipo,
        titulo=titulo,
        mensaje=mensaje,
        referencia_tipo=referencia_tipo,
        referencia_id=referencia_id,
    )
    try:
        db.add(n)
        db.commit()
        db.refresh(n)
        return n
    except ProgrammingError:
        db.rollback()
        return None


def notificar_admins(
    db: Session,
    tipo: str,
    titulo: str,
    mensaje: str | None = None,
    referencia_tipo: str | None = None,
    referencia_id: UUID | None = None,
) -> list[models.Notificacion]:
    admins = (
        db.query(Usuario)
        .join(Rol, Usuario.rol_id == Rol.id)
        .filter(Usuario.esta_activo == True)
        .filter(func.lower(Rol.nombre) == "admin")
        .all()
    )
    creadas = []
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
            creadas.append(n)
    return creadas


async def enviar_notificacion_ws(n: models.Notificacion):
    await manager.send_to_user(str(n.usuario_id), "notificacion", {
        "id": str(n.id),
        "tipo": n.tipo,
        "titulo": n.titulo,
        "mensaje": n.mensaje,
        "referencia_tipo": n.referencia_tipo,
        "referencia_id": str(n.referencia_id) if n.referencia_id else None,
        "leida": n.leida,
        "creado_en": n.creado_en.isoformat(),
    })
