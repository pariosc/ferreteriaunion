from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


CatalogoEstado = Literal["pendiente", "verificado", "inactivo"]


class CategoriaGlobalBase(BaseModel):
    codigo: Optional[str] = Field(default=None, max_length=50)
    nombre: str = Field(min_length=1, max_length=100)
    padre_id: Optional[UUID] = None
    esta_activa: bool = True
    orden_visual: int = 0
    color_pastel: Optional[str] = Field(default=None, max_length=20)


class CategoriaGlobalCreate(CategoriaGlobalBase):
    pass


class CategoriaGlobalUpdate(BaseModel):
    codigo: Optional[str] = Field(default=None, max_length=50)
    nombre: Optional[str] = Field(default=None, min_length=1, max_length=100)
    padre_id: Optional[UUID] = None
    esta_activa: Optional[bool] = None
    orden_visual: Optional[int] = None
    color_pastel: Optional[str] = Field(default=None, max_length=20)


class CategoriaGlobalResponse(CategoriaGlobalBase):
    id: UUID
    nivel: int
    creado_en: datetime
    actualizado_en: datetime

    class Config:
        from_attributes = True


class CategoriaGlobalListResponse(BaseModel):
    items: list[CategoriaGlobalResponse]
    total: int


class ProveedorGlobalBase(BaseModel):
    codigo: Optional[str] = Field(default=None, max_length=50)
    nombre: str = Field(min_length=1, max_length=160)
    esta_activo: bool = True


class ProveedorGlobalCreate(ProveedorGlobalBase):
    pass


class ProveedorGlobalUpdate(BaseModel):
    codigo: Optional[str] = Field(default=None, max_length=50)
    nombre: Optional[str] = Field(default=None, min_length=1, max_length=160)
    esta_activo: Optional[bool] = None


class ProveedorGlobalResponse(ProveedorGlobalBase):
    id: UUID
    creado_en: datetime
    actualizado_en: datetime

    class Config:
        from_attributes = True


class CategoriaGlobalSyncRequest(BaseModel):
    cuenta_admin_id: Optional[UUID] = None
    solo_sin_clasificar: bool = True
    aplicar: bool = False


class CategoriaGlobalSyncResponse(BaseModel):
    revisados: int
    asignados: int
    categorias_locales_creadas: int
    excepciones: int
    sin_clasificacion: int
    conflictos: list[str] = []


class CatalogoProductoBase(BaseModel):
    codigo: Optional[str] = Field(default=None, max_length=50)
    nombre: str = Field(min_length=1, max_length=200)
    marca: Optional[str] = Field(default=None, max_length=120)
    proveedor_global_id: Optional[UUID] = None
    descripcion: Optional[str] = None
    codigo_barras_global: Optional[str] = Field(default=None, max_length=50)
    imagen_url: Optional[str] = Field(default=None, max_length=500)
    categoria_global_id: Optional[UUID] = None


class CatalogoProductoCreate(CatalogoProductoBase):
    estado: CatalogoEstado = "pendiente"


class CatalogoProductoUpdate(BaseModel):
    codigo: Optional[str] = Field(default=None, max_length=50)
    nombre: Optional[str] = Field(default=None, min_length=1, max_length=200)
    marca: Optional[str] = Field(default=None, max_length=120)
    proveedor_global_id: Optional[UUID] = None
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
    categoria_global_nombre: Optional[str] = None
    categoria_global_padre_id: Optional[UUID] = None
    categoria_global_padre_nombre: Optional[str] = None
    proveedor_global_nombre: Optional[str] = None

    class Config:
        from_attributes = True


class CatalogoProductoListResponse(BaseModel):
    items: list[CatalogoProductoResponse]
    total: int


class CatalogoTraerRequest(BaseModel):
    catalogo_producto_ids: list[UUID] = Field(min_length=1, max_length=500)


class CatalogoTraerResponse(BaseModel):
    creados: int
    omitidos: int
    errores: list[str] = []


class CatalogoDescartarRequest(BaseModel):
    catalogo_producto_ids: list[UUID] = Field(min_length=1, max_length=500)


class CatalogoDescartadoResponse(BaseModel):
    catalogo_producto_id: UUID
    nombre: str
    marca: Optional[str] = None
    creado_en: datetime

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
