from pydantic import BaseModel
from typing import Optional
from uuid import UUID
from datetime import datetime


class NotificacionOut(BaseModel):
    id: UUID
    usuario_id: UUID
    tipo: str
    titulo: str
    mensaje: Optional[str] = None
    referencia_tipo: Optional[str] = None
    referencia_id: Optional[UUID] = None
    leida: bool
    creado_en: datetime
    class Config:
        from_attributes = True


class NotificacionesList(BaseModel):
    items: list[NotificacionOut]
    no_leidas: int
