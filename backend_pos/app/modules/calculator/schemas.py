from __future__ import annotations

from pydantic import BaseModel
from typing import Optional, List
from uuid import UUID
from datetime import date, datetime
from decimal import Decimal


class ConsumoBaseItem(BaseModel):
    producto_id: UUID
    cantidad_ingresada: Decimal
    unidad_ingreso: str


class ConsumoBaseCreate(BaseModel):
    almacen_id: UUID
    fecha: Optional[date] = None
    items: List[ConsumoBaseItem]
    nota: Optional[str] = None


class ConsumoBaseResponse(BaseModel):
    id: UUID
    producto_id: UUID
    producto_codigo: Optional[str] = None
    producto_nombre: Optional[str] = None
    almacen_id: UUID
    almacen_nombre: Optional[str] = None
    usuario_nombre: Optional[str] = None
    cantidad: float
    unidad_ingreso: str
    cantidad_ingresada: float
    equivalencia_litros: float
    nota: Optional[str] = None
    creado_en: datetime
    anulado: bool
    anulado_motivo: Optional[str] = None

    class Config:
        from_attributes = True


class ConsumoBulkResponse(BaseModel):
    exitosos: int
    fallidos: int
    mensajes: List[str]
    detalles: List[ConsumoBaseResponse]


class CuadreProductoRow(BaseModel):
    producto_id: UUID
    producto_codigo: Optional[str] = None
    producto_nombre: str
    stock_sistema: float
    stock_sistema_litros: float
    pasado_maquina: float
    pasado_maquina_litros: float


class CuadreResponse(BaseModel):
    desde: date
    hasta: date
    resumen_preparados_litros: float
    resumen_consumo_litros: float
    diferencia_litros: float
    cobertura_pct: float
    stock_bodega_litros: float
    stock_bodega_unidades: float
    productos: List[CuadreProductoRow]
    serie_diaria: List[CuaDia]


class CuaDia(BaseModel):
    fecha: date
    preparados_litros: float
    consumo_litros: float
