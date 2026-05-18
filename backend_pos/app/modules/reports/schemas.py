from __future__ import annotations

from pydantic import BaseModel
from typing import Optional
from uuid import UUID
from datetime import date


class LitrosResumen(BaseModel):
    consumo_litros: float
    salidas_litros: float
    diferencia_litros: float
    cobertura_pct: float


class LitrosPorCategoria(BaseModel):
    categoria_id: UUID
    categoria_nombre: str
    litros: float


class LitrosPorProducto(BaseModel):
    producto_id: UUID
    codigo: Optional[str] = None
    nombre: str
    litros: float


class LitrosSerieDia(BaseModel):
    fecha: date
    consumo_litros: float
    salidas_litros: float


class ReporteComparativoLitrosResponse(BaseModel):
    desde: date
    hasta: date
    resumen: LitrosResumen
    consumo_por_categoria: list[LitrosPorCategoria]
    salidas_por_categoria: list[LitrosPorCategoria]
    consumo_top_productos: list[LitrosPorProducto]
    salidas_top_productos: list[LitrosPorProducto]
    serie_diaria: list[LitrosSerieDia]


class ClienteProductoRow(BaseModel):
    cliente_id: Optional[UUID] = None
    cliente_nombre: str
    cliente_documento: Optional[str] = None  # NIT o CI (hoy se usa Cliente.nit)
    cantidad_total: float
    litros_total: float


class ReporteProductoClienteResponse(BaseModel):
    desde: date
    hasta: date
    productos: list[UUID]
    rows: list[ClienteProductoRow]


class ComprasProveedorRow(BaseModel):
    proveedor_id: UUID
    proveedor_nombre: str
    compras_count: int
    total_bs: float


class CompraTopProductoRow(BaseModel):
    proveedor_id: UUID
    producto_id: UUID
    producto_codigo: Optional[str] = None
    producto_nombre: str
    cantidad_total: float
    total_bs: float


class ReporteComprasProveedorResponse(BaseModel):
    desde: date
    hasta: date
    resumen_total_bs: float
    resumen_compras_count: int
    por_proveedor: list[ComprasProveedorRow]
    top_productos: list[CompraTopProductoRow]


class MargenProductoRow(BaseModel):
    producto_id: UUID
    producto_codigo: Optional[str] = None
    producto_nombre: str
    cantidad_total: float
    ventas_bs: float
    costo_bs: float
    ganancia_bs: float
    margen_pct: float


class ReporteMargenProductoResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[MargenProductoRow]
