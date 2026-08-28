from uuid import UUID
from decimal import Decimal
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class TransferenciaInteradminItemCreate(BaseModel):
    producto_origen_id: UUID
    presentacion_origen_id: Optional[UUID] = None
    cantidad_presentacion: Optional[Decimal] = None
    costo_transferencia_presentacion: Optional[Decimal] = None


class TransferenciaInteradminCreate(BaseModel):
    cuenta_destino_id: UUID
    almacen_origen_id: UUID
    observacion: Optional[str] = None
    items: list[TransferenciaInteradminItemCreate]


class TransferenciaInteradminItemMapRequest(BaseModel):
    producto_destino_id: Optional[UUID] = None
    crear_producto: bool = False


class TransferenciaInteradminAceptarRequest(BaseModel):
    almacen_destino_id: UUID


class TransferenciaInteradminRechazarRequest(BaseModel):
    motivo_rechazo: str


class TransferenciaInteradminItemResponse(BaseModel):
    id: UUID
    producto_origen_id: UUID
    producto_destino_id: Optional[UUID] = None
    presentacion_origen_id: Optional[UUID] = None
    cantidad_presentacion: Optional[float] = None
    factor_unidad_base_snapshot: Optional[float] = None
    cantidad_base: float
    costo_transferencia_presentacion: Optional[float] = None
    costo_transferencia_base: Optional[float] = None
    producto_origen_nombre_snapshot: Optional[str] = None
    producto_origen_codigo_snapshot: Optional[str] = None
    presentacion_origen_nombre_snapshot: Optional[str] = None
    producto_destino_nombre: Optional[str] = None
    almacen_destino_id: Optional[UUID] = None
    almacen_destino_nombre: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class TransferenciaInteradminResponse(BaseModel):
    id: UUID
    numero: Optional[str] = None
    cuenta_origen_id: Optional[UUID] = None
    cuenta_destino_id: UUID
    almacen_origen_id: Optional[UUID] = None
    estado: str
    creado_por: UUID
    observacion: Optional[str] = None
    motivo_rechazo: Optional[str] = None
    enviado_en: Optional[datetime] = None
    aceptado_en: Optional[datetime] = None
    rechazado_en: Optional[datetime] = None
    cancelado_en: Optional[datetime] = None
    creado_en: datetime
    cuenta_origen_nombre: Optional[str] = None
    cuenta_destino_nombre: Optional[str] = None
    almacen_origen_nombre: Optional[str] = None
    items: list[TransferenciaInteradminItemResponse] = []
    direccion: Optional[str] = None

    model_config = {"from_attributes": True}


class CuentaAdminSimple(BaseModel):
    id: UUID
    nombre: str
    codigo: str

    model_config = {"from_attributes": True}


class StockAjenoItem(BaseModel):
    producto_id: UUID
    producto_nombre: str
    producto_codigo: str
    categoria_nombre: Optional[str] = None
    unidad: Optional[str] = None
    almacen_id: UUID
    almacen_nombre: str
    sucursal_nombre: str
    stock_fisico: float
    reservado: float
    disponible: float
