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


class TopClienteRow(BaseModel):
    cliente_id: Optional[UUID] = None
    cliente_nombre: str
    cliente_documento: Optional[str] = None
    cliente_telefono: Optional[str] = None
    ventas_count: int
    total_bs: float
    ticket_promedio_bs: float
    ultima_compra: Optional[date] = None


class ReporteTopClientesResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[TopClienteRow]


class TopProveedorVentaRow(BaseModel):
    proveedor_id: UUID
    proveedor_nombre: str
    unidades_total: float
    ventas_bs: float
    ganancia_bs: float
    margen_pct: float


class ReporteTopProveedoresVentasResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[TopProveedorVentaRow]


class VentaAnuladaRow(BaseModel):
    venta_id: UUID
    numero_nota: int
    creado_en: date
    anulada_en: Optional[date] = None
    cliente_nombre: str
    vendedor_nombre: str
    anulador_nombre: Optional[str] = None
    motivo: Optional[str] = None
    metodo_pago: Optional[str] = None
    total_bs: float


class ReporteVentasAnuladasResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[VentaAnuladaRow]


class ProductoSinRotacionRow(BaseModel):
    producto_id: UUID
    producto_codigo: Optional[str] = None
    producto_nombre: str
    categoria_nombre: Optional[str] = None
    proveedor_nombre: Optional[str] = None
    stock_total: float
    precio_venta: float
    valor_stock_bs: float


class ReporteProductosSinRotacionResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[ProductoSinRotacionRow]


class ClienteInactivoRow(BaseModel):
    cliente_id: UUID
    cliente_nombre: str
    cliente_documento: Optional[str] = None
    cliente_telefono: Optional[str] = None
    ultima_compra: Optional[date] = None
    dias_inactivo: Optional[int] = None
    compras_historicas: int
    total_historico_bs: float


class ReporteClientesInactivosResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[ClienteInactivoRow]


class VendedorRendimientoRow(BaseModel):
    vendedor_id: UUID
    vendedor_nombre: str
    tickets: int
    ventas_bs: float
    ganancia_bs: float
    ticket_promedio_bs: float
    margen_pct: float


class ReporteVendedoresResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[VendedorRendimientoRow]


class DescuentoVentaRow(BaseModel):
    venta_id: UUID
    numero_nota: int
    creado_en: date
    cliente_nombre: str
    vendedor_nombre: str
    total_bs: float
    descuento_bs: float
    descuento_tipo: Optional[str] = None
    metodo_pago: Optional[str] = None


class ReporteDescuentosResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[DescuentoVentaRow]


class RentabilidadCategoriaRow(BaseModel):
    categoria_id: Optional[UUID] = None
    categoria_nombre: str
    unidades_total: float
    ventas_bs: float
    costo_bs: float
    ganancia_bs: float
    margen_pct: float


class ReporteRentabilidadCategoriasResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[RentabilidadCategoriaRow]


class StockCriticoRow(BaseModel):
    producto_id: UUID
    producto_codigo: Optional[str] = None
    producto_nombre: str
    categoria_nombre: Optional[str] = None
    almacen_nombre: str
    sucursal_nombre: str
    stock: float
    stock_minimo: float
    faltante: float
    estado: str


class ReporteStockCriticoResponse(BaseModel):
    rows: list[StockCriticoRow]


class DevolucionRow(BaseModel):
    devolucion_id: UUID
    numero_nota: int
    venta_numero_nota: Optional[int] = None
    creado_en: date
    cliente_nombre: str
    usuario_nombre: str
    motivo: str
    tipo_reembolso: Optional[str] = None
    total_bs: float


class ReporteDevolucionesResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[DevolucionRow]


class DeliveryResumenRow(BaseModel):
    estado_delivery: str
    proformas_count: int
    total_bs: float
    monto_a_cobrar_bs: float
    monto_cobrado_bs: float
    convertidas_count: int


class ReporteDeliveryResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[DeliveryResumenRow]


class SolicitudResumenRow(BaseModel):
    modulo: str
    estado: str
    prioridad: str
    solicitudes_count: int
    resueltas_count: int


class ReporteSolicitudesResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[SolicitudResumenRow]


class MetodoPagoRow(BaseModel):
    metodo_pago: str
    ventas_count: int
    total_bs: float
    ticket_promedio_bs: float


class ReporteMetodosPagoResponse(BaseModel):
    desde: date
    hasta: date
    rows: list[MetodoPagoRow]
