from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class DeliveryProformaDetalleCreate(BaseModel):
    producto_id: UUID
    cantidad: Decimal
    costo_unitario: Optional[Decimal] = Decimal("0")
    precio_unitario: Decimal
    subtotal: Decimal
    nota_adicional: Optional[str] = None
    es_componente_auto: Optional[bool] = False
    producto_principal_id: Optional[UUID] = None
    componente_desemparejado: Optional[bool] = False


class DeliveryUbicacion(BaseModel):
    latitud: Decimal
    longitud: Decimal
    accuracy: Optional[Decimal] = None
    registrada_en: Optional[datetime] = None
    lugar_nombre: Optional[str] = Field(default=None, max_length=180)
    tipo_visita: Optional[str] = Field(default=None, max_length=40)
    resultado: Optional[str] = Field(default=None, max_length=40)
    nota: Optional[str] = None


class DeliveryUbicacionCreate(DeliveryUbicacion):
    offline_id: str = Field(min_length=8, max_length=80)
    sucursal_id: UUID


class DeliveryUbicacionSyncRequest(BaseModel):
    ubicaciones: List[DeliveryUbicacionCreate]


class DeliveryUbicacionSyncItem(BaseModel):
    offline_id: str
    id: UUID
    duplicada: bool = False


class DeliveryUbicacionSyncResponse(BaseModel):
    sincronizadas: List[DeliveryUbicacionSyncItem]


class DeliveryUbicacionResponse(BaseModel):
    id: UUID
    offline_id: str
    usuario_id: UUID
    usuario_nombre: Optional[str] = None
    sucursal_id: UUID
    sucursal_nombre: Optional[str] = None
    latitud: Decimal
    longitud: Decimal
    accuracy: Optional[Decimal] = None
    registrada_en: datetime
    lugar_nombre: Optional[str] = None
    tipo_visita: Optional[str] = None
    resultado: Optional[str] = None
    nota: Optional[str] = None
    sincronizado_en: datetime

    class Config:
        from_attributes = True


class DeliveryRepartidorResponse(BaseModel):
    id: UUID
    nombre_usuario: str
    nombre_completo: Optional[str] = None
    sucursal_id: Optional[UUID] = None
    sucursal_nombre: Optional[str] = None


class DeliveryProformaCreate(BaseModel):
    offline_id: str = Field(min_length=8, max_length=80)
    sucursal_id: UUID
    almacen_id: UUID
    nombre_referencial: str = Field(min_length=1, max_length=180)
    total_bruto: Decimal
    descuento: Optional[Decimal] = Decimal("0")
    descuento_tipo: Optional[str] = "bs"
    total: Decimal
    metodo_pago: str = "efectivo"
    lugar_nombre: Optional[str] = Field(default=None, max_length=180)
    direccion_referencia: Optional[str] = Field(default=None, max_length=250)
    prioridad: Optional[str] = "normal"
    monto_a_cobrar: Optional[Decimal] = None
    creado_en: Optional[datetime] = None
    ubicacion: Optional[DeliveryUbicacion] = None
    detalles: List[DeliveryProformaDetalleCreate]


class DeliveryProformaSyncRequest(BaseModel):
    proformas: List[DeliveryProformaCreate]


class DeliveryProformaDetalleResponse(DeliveryProformaDetalleCreate):
    id: UUID
    proforma_id: UUID
    producto_nombre: Optional[str] = None
    producto_codigo: Optional[str] = None

    class Config:
        from_attributes = True


class DeliveryProformaResponse(BaseModel):
    id: UUID
    offline_id: str
    usuario_id: UUID
    usuario_nombre: Optional[str] = None
    sucursal_id: UUID
    sucursal_nombre: Optional[str] = None
    almacen_id: UUID
    almacen_nombre: Optional[str] = None
    nombre_referencial: str
    cliente_id: Optional[UUID] = None
    cliente_nombre: Optional[str] = None
    cliente_telefono: Optional[str] = None
    total_bruto: Decimal
    descuento: Decimal
    descuento_tipo: str
    total: Decimal
    metodo_pago: str
    estado: str
    latitud: Optional[Decimal] = None
    longitud: Optional[Decimal] = None
    accuracy: Optional[Decimal] = None
    ubicacion_registrada_en: Optional[datetime] = None
    nota_ubicacion: Optional[str] = None
    delivery_asignado_id: Optional[UUID] = None
    delivery_asignado_nombre: Optional[str] = None
    fecha_entrega: Optional[datetime] = None
    prioridad: Optional[str] = "normal"
    direccion_referencia: Optional[str] = None
    lugar_nombre: Optional[str] = None
    estado_delivery: Optional[str] = "pendiente"
    monto_a_cobrar: Optional[Decimal] = None
    monto_cobrado: Optional[Decimal] = Decimal("0")
    resultado_visita: Optional[str] = None
    nota_delivery: Optional[str] = None
    entregado_en: Optional[datetime] = None
    cobrado_en: Optional[datetime] = None
    venta_id: Optional[UUID] = None
    creado_en: datetime
    sincronizado_en: datetime
    detalles: List[DeliveryProformaDetalleResponse] = []

    class Config:
        from_attributes = True


class DeliveryProformaSyncItem(BaseModel):
    offline_id: str
    id: UUID
    estado: str
    duplicada: bool = False


class DeliveryProformaSyncResponse(BaseModel):
    sincronizadas: List[DeliveryProformaSyncItem]


class DeliveryConvertirVentaRequest(BaseModel):
    cliente_id: UUID
    metodo_pago: Optional[str] = None


class DeliveryAsignarRequest(BaseModel):
    delivery_asignado_id: Optional[UUID] = None
    fecha_entrega: Optional[datetime] = None
    prioridad: Optional[str] = "normal"
    direccion_referencia: Optional[str] = None
    lugar_nombre: Optional[str] = None
    monto_a_cobrar: Optional[Decimal] = None
    nota_delivery: Optional[str] = None


class DeliveryEstadoRequest(BaseModel):
    estado_delivery: str
    resultado_visita: Optional[str] = None
    monto_cobrado: Optional[Decimal] = None
    nota_delivery: Optional[str] = None
    ubicacion: Optional[DeliveryUbicacion] = None
