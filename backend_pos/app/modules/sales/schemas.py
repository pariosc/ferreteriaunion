from pydantic import BaseModel
from typing import Optional, List
from uuid import UUID
from datetime import datetime, date
from decimal import Decimal

class ClienteBase(BaseModel):
    nombre_completo: str
    nit: Optional[str] = None
    telefono: Optional[str] = None

class ClienteCreate(ClienteBase):
    pass


class ClienteUpdate(BaseModel):
    nombre_completo: Optional[str] = None
    nit: Optional[str] = None
    telefono: Optional[str] = None

class Cliente(ClienteBase):
    id: UUID
    esta_activo: bool
    class Config:
        from_attributes = True

class DetalleVentaBase(BaseModel):
    producto_id: UUID
    cantidad: Decimal
    costo_unitario: Optional[Decimal] = None
    precio_unitario: Decimal
    subtotal: Decimal
    nota_adicional: Optional[str] = None

class DetalleVentaCreate(DetalleVentaBase):
    pass

class DetalleVenta(DetalleVentaBase):
    id: UUID
    venta_id: UUID
    producto_nombre: Optional[str] = None
    producto_codigo: Optional[str] = None
    class Config:
        from_attributes = True

class VentaBase(BaseModel):
    sucursal_id: UUID
    almacen_id: Optional[UUID] = None
    cliente_id: Optional[UUID] = None
    total: Decimal
    descuento: Optional[Decimal] = Decimal("0")
    descuento_tipo: Optional[str] = "bs"
    metodo_pago: str = "efectivo"

class VentaCreate(VentaBase):
    detalles: List[DetalleVentaCreate]

class AnularVentaRequest(BaseModel):
    motivo: str

class Venta(VentaBase):
    id: UUID
    numero_nota: int
    usuario_id: UUID
    creado_en: datetime
    class Config:
        from_attributes = True

class VentaConDetalles(Venta):
    detalles: List[DetalleVenta] = []
    cliente_nombre: Optional[str] = None
    cliente_nit: Optional[str] = None
    usuario_nombre: Optional[str] = None
    usuario_nombre_completo: Optional[str] = None
    subtotal: Optional[Decimal] = None
    class Config(Venta.Config):
        from_attributes = True

# === Movimiento Caja ===
class MovimientoCajaBase(BaseModel):
    tipo: str  # 'ingreso' o 'egreso'
    monto: Decimal
    concepto: str
    comprobante: Optional[str] = None

class MovimientoCajaCreate(MovimientoCajaBase):
    sesion_caja_id: UUID

class MovimientoCaja(MovimientoCajaBase):
    id: UUID
    sesion_caja_id: UUID
    usuario_id: UUID
    created_at: datetime
    class Config:
        from_attributes = True

# === Sesión Caja ===
class SesionCajaBase(BaseModel):
    sucursal_id: UUID
    monto_apertura: Decimal

class SesionCajaCreate(SesionCajaBase):
    pass

class SesionCajaSchema(BaseModel):
    id: UUID
    usuario_id: UUID
    sucursal_id: UUID
    apertura_en: Optional[str] = None
    cierre_en: Optional[str] = None
    monto_apertura: float
    monto_real: Optional[float] = None
    estado: str
    nota_cierre: Optional[str] = None
    sucursal_nombre: Optional[str] = None
    usuario_nombre: Optional[str] = None
    usuario_nombre_completo: Optional[str] = None
    class Config:
        from_attributes = True

class CierreCajaSchema(BaseModel):
    monto_real: Decimal
    nota: Optional[str] = None

# === Resumen Caja ===
class ResumenCaja(BaseModel):
    monto_apertura: float
    ingresos_efectivo: float = 0.0
    ingresos_transferencia: float = 0.0
    ingresos_qr: float = 0.0
    ingresos_tarjeta: float = 0.0
    egresos: float = 0.0
    efectivo_esperado: float = 0.0
    total_ventas: int = 0

class SesionCajaCompleta(BaseModel):
    id: UUID
    usuario_id: UUID
    sucursal_id: UUID
    apertura_en: Optional[str] = None
    cierre_en: Optional[str] = None
    monto_apertura: Decimal
    monto_real: Optional[Decimal] = None
    estado: str
    nota_cierre: Optional[str] = None
    sucursal_nombre: Optional[str] = None
    usuario_nombre: Optional[str] = None


# === REPORTE Z / CIERRE DE CAJA ===
class DetalleTicketVenta(BaseModel):
    producto_nombre: str
    nota_adicional: Optional[str] = None
    cantidad: float
    subtotal: float


class TicketVentaSchema(BaseModel):
    numero_nota: int
    creado_en: str
    metodo_pago: str
    total: float
    detalles: List[DetalleTicketVenta] = []


class ProductoConsolidadoSchema(BaseModel):
    producto_nombre: str
    cantidad_total: float
    subtotal_total: float


class MovimientoCajaSchema(BaseModel):
    id: UUID
    tipo: str
    monto: float
    concepto: str
    comprobante: Optional[str] = None
    usuario_nombre: Optional[str] = None
    created_at: str


class ReporteZResponse(BaseModel):
    sesion_id: UUID
    apertura_en: Optional[str] = None
    cierre_en: Optional[str] = None
    monto_apertura: float
    monto_real: Optional[float] = None
    estado: str
    usuario_apertura: Optional[str] = None

    resumen_ventas: dict  # {efectivo, qr, transferencia, tarjeta, total_general, total_ventas}

    productos_vendidos: List[ProductoConsolidadoSchema] = []

    ventas: List[TicketVentaSchema] = []
    movimientos: List[MovimientoCajaSchema] = []


# === REPORTES DE VENTAS ===
class ProductoVentaDetalle(BaseModel):
    producto_id: UUID
    producto_codigo: str
    producto_nombre: str
    cantidad: Decimal
    precio_unitario: Decimal
    subtotal: Decimal


class VentaDetallada(BaseModel):
    venta_id: UUID
    numero_nota: int
    creado_en: datetime
    cliente_nombre: Optional[str] = None
    cliente_nit: Optional[str] = None
    metodo_pago: str
    total: Decimal
    productos: List[ProductoVentaDetalle] = []


class OrdenEnEsperaBase(BaseModel):
    cliente: Optional[dict] = None
    items: List[dict]
    total: Decimal
    descuento: Optional[Decimal] = None
    descuento_tipo: str = "bs"
    metodo_pago: str = "efectivo"
    sucursal_id: Optional[UUID] = None


class OrdenEnEsperaCreate(OrdenEnEsperaBase):
    pass


class OrdenEnEsperaResponse(OrdenEnEsperaBase):
    id: UUID
    fecha: str

    class Config:
        from_attributes = True


class ReporteVentasDiarias(BaseModel):
    fecha: date
    sucursal_id: UUID
    sucursal_nombre: str
    ventas: List[VentaDetallada] = []
    total_ventas: int = 0
    monto_total: Decimal = Decimal("0")


class ResumenReporteVentas(BaseModel):
    periodo_inicio: date
    periodo_fin: date
    total_dias: int
    total_ventas: int
    monto_total: Decimal = Decimal("0")
    promedio_ventas_diario: Decimal = Decimal("0")
