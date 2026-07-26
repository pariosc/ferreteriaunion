from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


class SolicitudCreate(BaseModel):
    tipo: str = Field(min_length=1, max_length=50)
    modulo: Optional[str] = Field(default=None, max_length=50)
    titulo: str = Field(min_length=1, max_length=160)
    descripcion: str = Field(min_length=1)
    prioridad: str = "normal"
    referencia_id: Optional[str] = Field(default=None, max_length=80)
    referencia_label: Optional[str] = Field(default=None, max_length=160)


class SolicitudStatusUpdate(BaseModel):
    estado: str
    respuesta: Optional[str] = None


class SolicitudResponse(BaseModel):
    id: UUID
    tipo: str
    modulo: Optional[str] = None
    titulo: str
    descripcion: str
    prioridad: str
    estado: str
    referencia_id: Optional[str] = None
    referencia_label: Optional[str] = None
    respuesta: Optional[str] = None
    solicitante_id: UUID
    solicitante_nombre: Optional[str] = None
    sucursal_id: Optional[UUID] = None
    sucursal_nombre: Optional[str] = None
    resuelto_por: Optional[UUID] = None
    resuelto_por_nombre: Optional[str] = None
    creado_en: Optional[str] = None
    actualizado_en: Optional[str] = None
    resuelto_en: Optional[str] = None


class SolicitudesListResponse(BaseModel):
    solicitudes: list[SolicitudResponse]
    total: int
