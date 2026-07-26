from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


class OrdenPreparadoBase(BaseModel):
    sucursal_id: UUID
    cliente_id: Optional[UUID] = None
    producto_id: Optional[UUID] = None
    categoria_id: Optional[UUID] = None
    encargado_id: Optional[UUID] = None
    cliente_nombre: str = Field(min_length=1, max_length=150)
    cliente_telefono: Optional[str] = None
    descripcion_preparado: str = Field(min_length=1)
    codigo_color: Optional[str] = None
    cantidad: Decimal = Decimal("1")
    unidad: str = "unidad"
    urgencia: str = "normal"
    total: Decimal = Decimal("0")
    monto_a_cuenta: Decimal = Decimal("0")
    metodo_pago_adelanto: Optional[str] = "efectivo"
    hora_recogida_estimada: Optional[datetime] = None
    nota: Optional[str] = None


class OrdenPreparadoCreate(OrdenPreparadoBase):
    pass


class OrdenPreparadoUpdate(BaseModel):
    cliente_id: Optional[UUID] = None
    producto_id: Optional[UUID] = None
    categoria_id: Optional[UUID] = None
    encargado_id: Optional[UUID] = None
    cliente_nombre: Optional[str] = None
    cliente_telefono: Optional[str] = None
    descripcion_preparado: Optional[str] = None
    codigo_color: Optional[str] = None
    cantidad: Optional[Decimal] = None
    unidad: Optional[str] = None
    urgencia: Optional[str] = None
    total: Optional[Decimal] = None
    hora_recogida_estimada: Optional[datetime] = None
    nota: Optional[str] = None


class PagoPreparadoRequest(BaseModel):
    monto: Decimal
    metodo_pago: str = "efectivo"


class AnularPreparadoRequest(BaseModel):
    motivo: str


class CerrarPreparadoRequest(BaseModel):
    venta_id: Optional[UUID] = None


class OrdenPreparadoResponse(BaseModel):
    id: UUID
    sucursal_id: UUID
    numero_preparado: int
    cliente_id: Optional[UUID] = None
    producto_id: Optional[UUID] = None
    producto_nombre: Optional[str] = None
    producto_codigo: Optional[str] = None
    categoria_id: Optional[UUID] = None
    encargado_id: Optional[UUID] = None
    encargado_nombre: Optional[str] = None
    categoria_nombre: Optional[str] = None
    categoria_color: Optional[str] = None
    cliente_nombre: str
    cliente_telefono: Optional[str] = None
    descripcion_preparado: str
    codigo_color: Optional[str] = None
    cantidad: Decimal
    unidad: str
    estado: str
    urgencia: str
    total: Decimal
    monto_a_cuenta: Decimal
    saldo: Decimal
    pagado: bool
    cobrado: bool
    metodo_pago_adelanto: Optional[str] = None
    hora_recogida_estimada: Optional[str] = None
    nota: Optional[str] = None
    venta_id: Optional[UUID] = None
    creado_en: Optional[str] = None
    preparado_en: Optional[str] = None
    listo_en: Optional[str] = None
    recogido_en: Optional[str] = None
    cobrado_en: Optional[str] = None
    motivo_anulacion: Optional[str] = None
    whatsapp_estado: Optional[str] = None
    whatsapp_error: Optional[str] = None
    whatsapp_enviado_en: Optional[str] = None


class OrdenesPreparadoResumen(BaseModel):
    total: int = 0
    pendientes: int = 0
    urgentes: int = 0
    en_preparacion: int = 0
    listos: int = 0
    recogidos_hoy: int = 0
    saldos_pendientes: float = 0.0


class OrdenesPreparadoListResponse(BaseModel):
    ordenes: list[OrdenPreparadoResponse]
    resumen: OrdenesPreparadoResumen


class PreparadosClienteResponse(BaseModel):
    ordenes: list[OrdenPreparadoResponse]
    anticipo_disponible: float = 0.0
