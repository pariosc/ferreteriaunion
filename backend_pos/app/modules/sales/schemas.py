from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Literal
from uuid import UUID
from datetime import datetime, date
from decimal import Decimal

class ClienteBase(BaseModel):
    cuenta_admin_id: Optional[UUID] = None
    nombre_completo: str
    nit: Optional[str] = None
    telefono: Optional[str] = None

class ClienteCreate(ClienteBase):
    pass


class ClienteUpdate(BaseModel):
    cuenta_admin_id: Optional[UUID] = None
    nombre_completo: Optional[str] = None
    nit: Optional[str] = None
    telefono: Optional[str] = None

class Cliente(ClienteBase):
    id: UUID
    cuenta_admin_id: UUID
    esta_activo: bool
    class Config:
        from_attributes = True

class DetalleVentaBase(BaseModel):
    producto_id: UUID
    presentacion_id: Optional[UUID] = None
    cantidad: Decimal
    cantidad_presentacion: Optional[Decimal] = None
    cantidad_base: Optional[Decimal] = None
    factor_unidad_base_snapshot: Optional[Decimal] = None
    unidad_base_snapshot: Optional[str] = None
    presentacion_nombre_snapshot: Optional[str] = None
    producto_nombre_snapshot: Optional[str] = None
    producto_codigo_snapshot: Optional[str] = None
    cantidad_devuelta: Optional[Decimal] = Decimal("0")
    costo_unitario: Optional[Decimal] = None
    precio_unitario: Decimal
    subtotal: Decimal
    nota_adicional: Optional[str] = None
    es_componente_auto: Optional[bool] = False
    producto_principal_id: Optional[UUID] = None
    componente_desemparejado: Optional[bool] = False
    ubicacion_id: Optional[UUID] = None

class DetalleVentaCreate(DetalleVentaBase):
    pass

class DetalleVenta(DetalleVentaBase):
    id: UUID
    venta_id: UUID
    producto_nombre: Optional[str] = None
    producto_codigo: Optional[str] = None
    class Config:
        from_attributes = True

class PagoVentaCreate(BaseModel):
    metodo_pago: str
    monto: Decimal
    monto_recibido: Optional[Decimal] = None
    referencia: Optional[str] = None

class PagoVenta(PagoVentaCreate):
    id: UUID
    class Config:
        from_attributes = True

class VentaBase(BaseModel):
    sucursal_id: UUID
    almacen_id: Optional[UUID] = None
    cliente_id: Optional[UUID] = None
    total_bruto: Optional[Decimal] = None
    total: Decimal
    descuento: Optional[Decimal] = Decimal("0")
    descuento_tipo: Optional[str] = "bs"
    # Derivado: metodo unico si hay un solo pago, "mixto" si hay mas de uno.
    # No se usa para crear la venta (ver VentaCreate.pagos); se conserva para
    # compatibilidad con lecturas que aun leen este campo directo.
    metodo_pago: Optional[str] = "efectivo"

class VentaCreate(VentaBase):
    detalles: List[DetalleVentaCreate]
    pagos: List[PagoVentaCreate]

class AnularVentaRequest(BaseModel):
    motivo: str
    solicitud_id: Optional[UUID] = None


class CorregirVentaRequest(BaseModel):
    motivo: str
    solicitud_id: Optional[UUID] = None
    venta: VentaCreate

class Venta(VentaBase):
    id: UUID
    numero_nota: int
    usuario_id: UUID
    cobrado_por_id: UUID
    creado_en: datetime
    anulada: bool = False
    anulada_en: Optional[datetime] = None
    anulada_por: Optional[UUID] = None
    anulada_motivo: Optional[str] = None
    venta_original_id: Optional[UUID] = None
    es_venta_corregida: Optional[bool] = False
    reversion: Optional[dict] = None
    credito_intercambio_aplicado: Optional[Decimal] = None
    pagos: List[PagoVenta] = []
    class Config:
        from_attributes = True

class VentaConDetalles(Venta):
    detalles: List[DetalleVenta] = []
    cliente_nombre: Optional[str] = None
    cliente_nit: Optional[str] = None
    usuario_nombre: Optional[str] = None
    usuario_nombre_completo: Optional[str] = None
    cajero_nombre: Optional[str] = None
    cajero_nombre_completo: Optional[str] = None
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

class MovimientoCajaUpdate(BaseModel):
    tipo: Literal["ingreso", "egreso"]
    monto: Decimal = Field(gt=0)
    concepto: str = Field(min_length=1, max_length=200)
    comprobante: Optional[str] = Field(default=None, max_length=100)
    motivo: str = Field(min_length=3, max_length=500)

class MovimientoCajaAuditoriaSchema(BaseModel):
    id: UUID
    usuario_id: UUID
    usuario_nombre: Optional[str] = None
    motivo: str
    valores_anteriores: Dict
    valores_nuevos: Dict
    creado_en: datetime

    class Config:
        from_attributes = True

class MovimientoCaja(MovimientoCajaBase):
    id: UUID
    sesion_caja_id: UUID
    usuario_id: UUID
    usuario_nombre: Optional[str] = None
    created_at: datetime
    auditorias: List[MovimientoCajaAuditoriaSchema] = []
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

class ArqueoEfectivoInput(BaseModel):
    billetes: Dict[str, int]
    monedas: Dict[str, int]


class CierreCajaSchema(BaseModel):
    monto_real: Decimal
    nota: Optional[str] = None
    arqueo: Optional[ArqueoEfectivoInput] = None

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

class SesionCajaConResumen(SesionCajaSchema):
    resumen: Optional[ResumenCaja] = None


# === REPORTE Z / CIERRE DE CAJA ===
class DetalleTicketVenta(BaseModel):
    producto_nombre: str
    nota_adicional: Optional[str] = None
    cantidad: float
    subtotal: float
    cantidad_devuelta: float = 0
    monto_devuelto: float = 0


class TicketVentaSchema(BaseModel):
    numero_nota: int
    creado_en: str
    metodo_pago: str
    total: float
    total_devuelto: float = 0
    total_neto: float = 0
    vendedor_nombre: Optional[str] = None
    cajero_nombre: Optional[str] = None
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
    created_at: datetime
    auditorias: List[MovimientoCajaAuditoriaSchema] = []


class ReporteZResponse(BaseModel):
    sesion_id: UUID
    apertura_en: Optional[str] = None
    cierre_en: Optional[str] = None
    monto_apertura: float
    monto_real: Optional[float] = None
    estado: str
    usuario_apertura: Optional[str] = None

    resumen_ventas: dict  # {efectivo, qr, transferencia, tarjeta, total_general, total_ventas}

    resumen_devoluciones: dict = {}
    anulaciones: List[dict] = []
    resumen_movimientos_caja: dict = {}
    devoluciones: List[dict] = []
    efectivo_esperado: Optional[float] = None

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


class OrdenEnEsperaEnviarRequest(BaseModel):
    tipo_destino: str
    usuario_destino_id: UUID
    almacen_id: Optional[UUID] = None
    fecha_entrega: Optional[datetime] = None
    prioridad: Optional[str] = "normal"
    direccion_referencia: Optional[str] = None
    lugar_nombre: Optional[str] = None


class OrdenEnEsperaDestinatario(BaseModel):
    id: UUID
    nombre_usuario: str
    nombre_completo: Optional[str] = None
    tipo: str
    rol_nombre: Optional[str] = None
    sucursal_id: Optional[UUID] = None
    sucursal_nombre: Optional[str] = None


class PosSessionItemCreate(BaseModel):
    producto_id: UUID
    presentacion_id: Optional[UUID] = None
    cantidad: Decimal
    cantidad_base: Optional[Decimal] = None
    factor_unidad_base_snapshot: Optional[Decimal] = None
    presentacion_nombre_snapshot: Optional[str] = None
    costo_unitario: Optional[Decimal] = Decimal("0")
    precio_unitario: Decimal
    subtotal: Decimal
    nota_adicional: Optional[str] = None
    codigo_manual: Optional[str] = None
    cantidad_libre_litros: Optional[bool] = False
    es_componente_auto: Optional[bool] = False
    producto_principal_id: Optional[UUID] = None
    componente_desemparejado: Optional[bool] = False
    line_id: Optional[str] = None
    ubicacion_id: Optional[UUID] = None


class PosSessionItemUpdate(BaseModel):
    cantidad: Optional[Decimal] = None
    presentacion_id: Optional[UUID] = None
    cantidad_base: Optional[Decimal] = None
    factor_unidad_base_snapshot: Optional[Decimal] = None
    presentacion_nombre_snapshot: Optional[str] = None
    costo_unitario: Optional[Decimal] = None
    precio_unitario: Optional[Decimal] = None
    subtotal: Optional[Decimal] = None
    nota_adicional: Optional[str] = None
    codigo_manual: Optional[str] = None
    cantidad_libre_litros: Optional[bool] = None
    es_componente_auto: Optional[bool] = None
    producto_principal_id: Optional[UUID] = None
    componente_desemparejado: Optional[bool] = None
    version: Optional[int] = None
    ubicacion_id: Optional[UUID] = None


class PosSessionUpdate(BaseModel):
    cliente_id: Optional[UUID] = None
    metodo_pago: Optional[str] = None
    descuento: Optional[Decimal] = None
    descuento_tipo: Optional[str] = None
    version: Optional[int] = None


class PosSessionReplace(BaseModel):
    cliente_id: Optional[UUID] = None
    metodo_pago: str = "efectivo"
    descuento: Optional[Decimal] = None
    descuento_tipo: str = "bs"
    version: Optional[int] = None
    items: List[PosSessionItemCreate] = []


class PosSessionItemResponse(BaseModel):
    id: UUID
    producto_id: UUID
    presentacion_id: Optional[UUID] = None
    cantidad: Decimal
    cantidad_base: Optional[Decimal] = None
    factor_unidad_base_snapshot: Optional[Decimal] = None
    presentacion_nombre_snapshot: Optional[str] = None
    costo_unitario: Decimal
    precio_unitario: Decimal
    subtotal: Decimal
    nota_adicional: Optional[str] = None
    codigo_manual: Optional[str] = None
    cantidad_libre_litros: bool = False
    es_componente_auto: bool = False
    producto_principal_id: Optional[UUID] = None
    componente_desemparejado: bool = False
    line_id: Optional[str] = None
    ubicacion_id: Optional[UUID] = None

    class Config:
        from_attributes = True


class PosSessionResponse(BaseModel):
    id: UUID
    usuario_id: UUID
    sucursal_id: UUID
    almacen_id: UUID
    cliente_id: Optional[UUID] = None
    metodo_pago: str = "efectivo"
    descuento: Optional[Decimal] = None
    descuento_tipo: str = "bs"
    estado: str
    version: int
    codigo_cobro: Optional[str] = None
    enviado_caja_en: Optional[datetime] = None
    expira_en: Optional[datetime] = None
    tomado_por_id: Optional[UUID] = None
    tomado_hasta: Optional[datetime] = None
    motivo_rechazo: Optional[str] = None
    venta_id: Optional[UUID] = None
    items: List[PosSessionItemResponse] = []

    class Config:
        from_attributes = True


class PosSessionCheckout(BaseModel):
    version: Optional[int] = None
    pagos: Optional[List[PagoVentaCreate]] = None


class OrdenCobroAccionVersion(BaseModel):
    version: Optional[int] = None


class OrdenCobroRechazar(OrdenCobroAccionVersion):
    motivo: str


class OrdenCobroCobrar(OrdenCobroAccionVersion):
    pagos: List[PagoVentaCreate]


class OrdenCobroItem(BaseModel):
    id: UUID
    producto_id: UUID
    producto_nombre: str
    producto_codigo: Optional[str] = None
    presentacion_nombre_snapshot: Optional[str] = None
    cantidad: Decimal
    precio_unitario: Decimal
    subtotal: Decimal
    nota_adicional: Optional[str] = None


class OrdenCobroResumen(BaseModel):
    id: UUID
    codigo_cobro: str
    estado: str
    version: int
    sucursal_id: UUID
    almacen_id: UUID
    vendedor_id: UUID
    vendedor_nombre: Optional[str] = None
    cliente_id: Optional[UUID] = None
    cliente_nombre: Optional[str] = None
    total_bruto: Decimal
    descuento: Decimal = Decimal("0")
    descuento_tipo: str = "bs"
    total: Decimal
    enviado_caja_en: Optional[str] = None
    expira_en: Optional[str] = None
    tomado_por_id: Optional[UUID] = None
    tomado_hasta: Optional[str] = None
    motivo_rechazo: Optional[str] = None
    venta_id: Optional[UUID] = None
    items: List[OrdenCobroItem] = []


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


# === DEVOLUCIONES ===
class DetalleDevolucionCreate(BaseModel):
    detalle_venta_id: UUID
    producto_id: UUID
    cantidad: Decimal
    costo_unitario: Decimal
    precio_unitario: Decimal
    subtotal: Decimal
    condicion: str = "bueno"


class DevolucionCreate(BaseModel):
    venta_id: UUID
    sucursal_id: UUID
    total: Decimal
    motivo: str
    tipo_reembolso: str = "efectivo"
    solicitud_id: Optional[UUID] = None
    detalles: List[DetalleDevolucionCreate]


class AnularDevolucionRequest(BaseModel):
    motivo: str


class IntercambioVentaRequest(BaseModel):
    motivo: str
    solicitud_id: Optional[UUID] = None
    devolucion: DevolucionCreate
    venta_nueva: VentaCreate


class DevolucionPago(BaseModel):
    id: UUID
    metodo_pago: str
    monto: Decimal
    class Config:
        from_attributes = True


class DetalleDevolucionResponse(BaseModel):
    id: UUID
    devolucion_id: UUID
    detalle_venta_id: UUID
    producto_id: UUID
    cantidad: Decimal
    costo_unitario: Decimal
    precio_unitario: Decimal
    subtotal: Decimal
    producto_nombre: Optional[str] = None
    producto_codigo: Optional[str] = None
    class Config:
        from_attributes = True


class DevolucionResponse(BaseModel):
    id: UUID
    numero_nota: int
    venta_id: UUID
    venta_numero_nota: Optional[int] = None
    sucursal_id: UUID
    usuario_id: UUID
    total: Decimal
    motivo: str
    tipo_reembolso: str
    anulada: bool
    venta_intercambio_id: Optional[UUID] = None
    venta_intercambio_numero_nota: Optional[int] = None
    creado_en: Optional[datetime] = None
    usuario_nombre: Optional[str] = None
    detalles: List[DetalleDevolucionResponse] = []
    pagos: List[DevolucionPago] = []
    class Config:
        from_attributes = True
