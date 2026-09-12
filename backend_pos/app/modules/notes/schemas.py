from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


TIPOS = {"informativa", "tarea", "entrega", "seguimiento"}
ESTADOS = {"pendiente", "en_progreso", "completada", "cancelada"}
PRIORIDADES = {"baja", "media", "alta", "urgente"}
CATEGORIAS = {"general", "pendientes", "proveedores", "clientes", "compras", "inventario", "recordatorios"}
COLORES = {"azul", "verde", "amarillo", "rojo", "morado", "gris"}
REFERENCIAS = {"cliente", "proveedor", "producto", "venta", "compra", "otro"}
CONDICIONES_PAGO = {"sin_pago", "contado", "a_cuenta", "credito"}


class NotaCreate(BaseModel):
    titulo: str = Field(min_length=1, max_length=160)
    contenido: str = Field(default="", max_length=10000)
    tipo: str = "informativa"
    estado: str = "pendiente"
    prioridad: str = "media"
    categoria: str = "general"
    referencia_tipo: Optional[str] = None
    referencia_id: Optional[UUID] = None
    referencia_nombre: Optional[str] = Field(default=None, max_length=200)
    monto: Optional[Decimal] = Field(default=None, ge=0)
    monto_pagado: Decimal = Field(default=Decimal("0"), ge=0)
    moneda: str = Field(default="BOB", min_length=3, max_length=3)
    condicion_pago: str = "sin_pago"
    color: str = "azul"
    es_compartida: bool = False
    responsable_id: Optional[UUID] = None
    fecha_limite: Optional[datetime] = None


class NotaUpdate(BaseModel):
    titulo: Optional[str] = Field(default=None, min_length=1, max_length=160)
    contenido: Optional[str] = Field(default=None, max_length=10000)
    tipo: Optional[str] = None
    prioridad: Optional[str] = None
    categoria: Optional[str] = None
    referencia_tipo: Optional[str] = None
    referencia_id: Optional[UUID] = None
    referencia_nombre: Optional[str] = Field(default=None, max_length=200)
    monto: Optional[Decimal] = Field(default=None, ge=0)
    monto_pagado: Optional[Decimal] = Field(default=None, ge=0)
    moneda: Optional[str] = Field(default=None, min_length=3, max_length=3)
    condicion_pago: Optional[str] = None
    color: Optional[str] = None
    es_compartida: Optional[bool] = None
    responsable_id: Optional[UUID] = None
    fecha_limite: Optional[datetime] = None
    esta_fijada: Optional[bool] = None
    esta_archivada: Optional[bool] = None


class NotaEstadoUpdate(BaseModel):
    estado: str


class NotaHistorialResponse(BaseModel):
    id: UUID
    usuario_id: UUID
    usuario_nombre: str = ""
    campo: str
    valor_anterior: Optional[str] = None
    valor_nuevo: Optional[str] = None
    creado_en: Optional[str] = None


class NotaResponse(BaseModel):
    id: UUID
    cuenta_admin_id: UUID
    usuario_id: UUID
    usuario_nombre: str = ""
    responsable_id: Optional[UUID] = None
    responsable_nombre: Optional[str] = None
    titulo: str
    contenido: str
    tipo: str
    estado: str
    prioridad: str
    categoria: str
    referencia_tipo: Optional[str] = None
    referencia_id: Optional[UUID] = None
    referencia_nombre: Optional[str] = None
    monto: Optional[Decimal] = None
    monto_pagado: Decimal = Decimal("0")
    saldo: Optional[Decimal] = None
    moneda: str = "BOB"
    condicion_pago: str = "sin_pago"
    color: str
    es_compartida: bool
    esta_fijada: bool
    esta_archivada: bool
    fecha_limite: Optional[str] = None
    fecha_completada: Optional[str] = None
    completada_por: Optional[UUID] = None
    creado_en: Optional[str] = None
    actualizado_en: Optional[str] = None
    historial: list[NotaHistorialResponse] = []


class NotasListResponse(BaseModel):
    notas: list[NotaResponse]
    total: int
    pendientes: int = 0
    vencidas: int = 0
