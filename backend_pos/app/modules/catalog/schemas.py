from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


CatalogoEstado = Literal["pendiente", "verificado", "inactivo"]


class CatalogoProductoBase(BaseModel):
    codigo: Optional[str] = Field(default=None, max_length=50)
    nombre: str = Field(min_length=1, max_length=200)
    marca: Optional[str] = Field(default=None, max_length=120)
    descripcion: Optional[str] = None
    codigo_barras_global: Optional[str] = Field(default=None, max_length=50)
    imagen_url: Optional[str] = Field(default=None, max_length=500)


class CatalogoProductoCreate(CatalogoProductoBase):
    estado: CatalogoEstado = "pendiente"


class CatalogoProductoUpdate(BaseModel):
    codigo: Optional[str] = Field(default=None, max_length=50)
    nombre: Optional[str] = Field(default=None, min_length=1, max_length=200)
    marca: Optional[str] = Field(default=None, max_length=120)
    descripcion: Optional[str] = None
    codigo_barras_global: Optional[str] = Field(default=None, max_length=50)
    imagen_url: Optional[str] = Field(default=None, max_length=500)
    estado: Optional[CatalogoEstado] = None


class CatalogoProductoResponse(CatalogoProductoBase):
    id: UUID
    estado: CatalogoEstado
    esta_activo: bool
    creado_por_cuenta_id: Optional[UUID] = None
    creado_por_usuario_id: Optional[UUID] = None
    fusionado_en_id: Optional[UUID] = None
    total_vinculos: int = 0
    creado_en: datetime
    actualizado_en: datetime

    class Config:
        from_attributes = True


class CatalogoVincularRequest(BaseModel):
    producto_id: UUID


class CatalogoFusionarRequest(BaseModel):
    origen_id: UUID
    destino_id: UUID


class BibliotecaImagenItem(BaseModel):
    imagen_url: str
    nombre: str
    marca: Optional[str] = None
    usos: int = 0
    origen: Literal["catalogo", "mi_cuenta"] = "catalogo"


class BibliotecaImagenResponse(BaseModel):
    items: list[BibliotecaImagenItem]
    total: int
