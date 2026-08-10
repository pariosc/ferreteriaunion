from pydantic import BaseModel
from typing import Optional, Any
from uuid import UUID
from datetime import datetime
from decimal import Decimal

class SucursalBase(BaseModel):
    nombre: str
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    almacen_principal_id: Optional[UUID] = None

class SucursalCreate(SucursalBase):
    pass

class SucursalUpdate(BaseModel):
    nombre: Optional[str] = None
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    almacen_principal_id: Optional[UUID] = None
    meta_ganancia: Optional[float] = None
    penalizacion_preparados_pct: Optional[float] = None
    esta_activo: Optional[bool] = None

class Sucursal(SucursalBase):
    id: UUID
    almacen_principal_id: Optional[UUID] = None
    meta_ganancia: Optional[float] = None
    penalizacion_preparados_pct: Optional[float] = None
    esta_activo: bool
    creado_en: datetime
    class Config:
        from_attributes = True

class AlmacenBase(BaseModel):
    sucursal_id: UUID
    nombre: str

class AlmacenCreate(AlmacenBase):
    pass

class AlmacenUpdate(BaseModel):
    sucursal_id: Optional[UUID] = None
    nombre: Optional[str] = None
    esta_activo: Optional[bool] = None

class Almacen(AlmacenBase):
    id: UUID
    esta_activo: bool
    creado_en: datetime
    class Config:
        from_attributes = True

class AlmacenConSucursal(Almacen):
    sucursal: Sucursal
    class Config:
        from_attributes = True

class CategoriaBase(BaseModel):
    nombre: str
    controlar_stock_default: bool = True
    tipo_uso: Optional[str] = None
    color_pastel: Optional[str] = None

class CategoriaCreate(CategoriaBase):
    pass

class Categoria(CategoriaBase):
    id: UUID
    controlar_stock_default: bool
    tipo_uso: Optional[str] = None
    class Config:
        from_attributes = True

class CategoriaUpdate(BaseModel):
    nombre: Optional[str] = None
    controlar_stock_default: Optional[bool] = None
    tipo_uso: Optional[str] = None
    color_pastel: Optional[str] = None

class ProveedorBase(BaseModel):
    nombre: str
    nit: Optional[str] = None
    telefono: Optional[str] = None

class ProveedorCreate(ProveedorBase):
    pass

class ProveedorUpdate(BaseModel):
    nombre: Optional[str] = None
    nit: Optional[str] = None
    telefono: Optional[str] = None
    esta_activo: Optional[bool] = None

class Proveedor(ProveedorBase):
    id: UUID
    esta_activo: bool
    class Config:
        from_attributes = True

class ProductoBase(BaseModel):
    codigo: str
    nombre: str
    color: Optional[str] = "#E8000E"
    categoria_id: Optional[UUID] = None
    proveedor_id: Optional[UUID] = None
    precio_compra: Decimal
    precio_venta: Decimal
    precio_venta_minimo: Optional[Decimal] = None
    margen_minimo_porcentaje: Decimal = Decimal("0")
    unidad: str = "unidad"
    stock_minimo: Decimal = Decimal("0")
    controlar_stock: Optional[bool] = None
    equivalencia_litros: Optional[float] = None
    usa_conversion: bool = False
    unidad_venta: str = "unidad"
    factor_conversion: float = 1.0
    imagen_url: Optional[str] = None
    codigo_barras: Optional[str] = None


class ProductoComponenteVentaBase(BaseModel):
    producto_componente_id: UUID
    cantidad_por_unidad: Decimal = Decimal("1")
    esta_activo: bool = True


class ProductoComponenteVentaCreate(ProductoComponenteVentaBase):
    pass


class ProductoComponenteVenta(ProductoComponenteVentaBase):
    id: UUID
    producto_principal_id: UUID
    producto_componente_nombre: Optional[str] = None
    producto_componente_codigo: Optional[str] = None

    class Config:
        from_attributes = True

class ProductoCreate(ProductoBase):
    componentes_venta: list[ProductoComponenteVentaCreate] = []

class ProductoUpdate(BaseModel):
    codigo: Optional[str] = None
    codigo_barras: Optional[str] = None
    nombre: Optional[str] = None
    categoria_id: Optional[UUID] = None
    proveedor_id: Optional[UUID] = None
    precio_compra: Optional[Decimal] = None
    precio_venta: Optional[Decimal] = None
    precio_venta_minimo: Optional[Decimal] = None
    margen_minimo_porcentaje: Optional[Decimal] = None
    unidad: Optional[str] = None
    stock_minimo: Optional[Decimal] = None
    controlar_stock: Optional[bool] = None
    equivalencia_litros: Optional[float] = None
    usa_conversion: Optional[bool] = None
    unidad_venta: Optional[str] = None
    factor_conversion: Optional[float] = None
    esta_activo: Optional[bool] = None
    imagen_url: Optional[str] = None
    componentes_venta: Optional[list[ProductoComponenteVentaCreate]] = None

class Producto(ProductoBase):
    id: UUID
    unidad: str
    precio_venta_minimo: Optional[Decimal] = None
    margen_minimo_porcentaje: Decimal
    controlar_stock: bool
    equivalencia_litros: Optional[float] = None
    usa_conversion: bool
    unidad_venta: str
    factor_conversion: float
    esta_activo: bool
    imagen_url: Optional[str] = None
    categoria: Optional[Categoria] = None
    componentes_venta: list[ProductoComponenteVenta] = []
    creado_en: datetime
    class Config:
        from_attributes = True

class HistorialPrecioBase(BaseModel):
    producto_id: UUID
    precio_venta: Decimal
    precio_compra: Decimal

class HistorialPrecioCreate(HistorialPrecioBase):
    pass

class HistorialPrecio(HistorialPrecioBase):
    id: UUID
    usuario_id: Optional[UUID] = None
    creado_en: datetime
    class Config:
        from_attributes = True

class LoteItemCreate(BaseModel):
    producto_id: UUID
    costo_unitario: Decimal
    precio_venta: Optional[Decimal] = None
    cantidad: Decimal
    fecha_vencimiento: Optional[datetime] = None

class LoteCreate(BaseModel):
    almacen_id: UUID
    numero_lote: Optional[str] = None
    items: list[LoteItemCreate]

class LoteUpdate(BaseModel):
    precio_venta: Optional[Decimal] = None

class LoteItem(BaseModel):
    id: UUID
    lote_id: UUID
    producto_id: UUID
    costo_unitario: Decimal
    precio_venta: Optional[Decimal] = None
    cantidad_original: Decimal
    cantidad_restante: Decimal
    compra_id: Optional[UUID] = None
    fecha_vencimiento: Optional[datetime] = None
    producto_nombre: Optional[str] = None
    producto_codigo: Optional[str] = None
    class Config:
        from_attributes = True

class Lote(BaseModel):
    id: UUID
    almacen_id: UUID
    numero_lote: Optional[str] = None
    movimiento_id: Optional[UUID] = None
    usuario_id: Optional[UUID] = None
    nota: Optional[str] = None
    esta_activo: bool
    creado_en: datetime
    almacen_nombre: Optional[str] = None
    items: list[LoteItem] = []
    class Config:
        from_attributes = True

class LoteConProducto(Lote):
    pass

class LoteConsumo(BaseModel):
    detalle_venta_id: UUID
    lote_item_id: UUID
    venta_id: UUID
    numero_nota: int
    cantidad: Decimal
    costo_unitario: Decimal
    creado_en: datetime
    cliente_nombre: Optional[str] = None

class LoteOrigen(BaseModel):
    tipo: str
    numero_operacion: Optional[str] = None
    usuario_nombre: Optional[str] = None
    nota: Optional[str] = None
    creado_en: Optional[datetime] = None

class LoteHistorial(BaseModel):
    lote: Lote
    origen: Optional[LoteOrigen] = None
    consumo: list[LoteConsumo] = []

class ProductoConCategoria(Producto):
    categoria: Optional[Categoria] = None
    class Config:
        from_attributes = True

class StockBase(BaseModel):
    producto_id: UUID
    almacen_id: UUID
    cantidad: Decimal

class StockCreate(StockBase):
    pass

class StockUpdate(BaseModel):
    cantidad: Decimal

class Stock(StockBase):
    id: UUID
    actualizado_en: datetime
    class Config:
        from_attributes = True

class StockConProducto(Stock):
    producto: Producto
    almacen_nombre: Optional[str] = None
    sucursal: Optional[str] = None
    color: Optional[str] = None
    class Config:
        from_attributes = True

class CompraBase(BaseModel):
    proveedor_id: UUID
    almacen_id: UUID
    numero_factura: Optional[str] = None
    total: Decimal

class CompraDetalleBase(BaseModel):
    producto_id: UUID
    cantidad: Decimal
    precio_unitario: Decimal

class CompraDetalleCreate(CompraDetalleBase):
    pass

class CompraDetalle(CompraDetalleBase):
    id: UUID
    compra_id: UUID
    subtotal: Decimal
    class Config:
        from_attributes = True

class CompraCreate(CompraBase):
    detalles: list[CompraDetalleCreate]

class Compra(CompraBase):
    id: UUID
    usuario_id: UUID
    creado_en: datetime
    detalles: list[CompraDetalle] = []
    class Config:
        from_attributes = True

# Transferencia schemas
class TransferenciaBase(BaseModel):
    almacen_origen_id: UUID
    almacen_destino_id: UUID
    nota: Optional[str] = None

class TransferenciaCreate(TransferenciaBase):
    detalles: list

class Transferencia(TransferenciaBase):
    id: UUID
    usuario_id: UUID
    estado: str
    numero_operacion: Optional[str] = None
    creado_en: datetime
    completado_en: Optional[datetime] = None
    class Config:
        from_attributes = True

class DetalleTransferenciaBase(BaseModel):
    producto_id: UUID
    cantidad: Decimal

class DetalleTransferencia(DetalleTransferenciaBase):
    id: UUID
    transferencia_id: UUID
    class Config:
        from_attributes = True

# MovimientoStock schemas
class MovimientoStockBase(BaseModel):
    tipo: str
    operacion_id: Optional[UUID] = None
    producto_id: UUID
    almacen_id: UUID
    cantidad: Decimal
    precio_compra: Optional[Decimal] = None
    precio_venta: Optional[Decimal] = None
    nota: Optional[str] = None

class MovimientoStockCreate(BaseModel):
    producto_id: UUID
    almacen_id: UUID
    cantidad: Decimal
    precio_compra: Optional[Decimal] = None
    precio_venta: Optional[Decimal] = None
    nota: Optional[str] = None
    actualizar_precios_producto: bool = False
    crear_lote: bool = False

class MovimientoStock(MovimientoStockBase):
    id: UUID
    ref_id: Optional[UUID] = None
    stock_antes: Optional[Decimal] = None
    stock_despues: Optional[Decimal] = None
    usuario_id: Optional[UUID] = None
    anulado: bool = False
    anulado_en: Optional[datetime] = None
    anulado_por: Optional[UUID] = None
    anulado_motivo: Optional[str] = None
    numero_operacion: Optional[str] = None
    proveedor_id: Optional[UUID] = None
    numero_factura: Optional[str] = None
    creado_en: datetime
    class Config:
        from_attributes = True

class AnularOperacionRequest(BaseModel):
    operacion_id: UUID
    numero_operacion: Optional[str] = None
    tipo_operacion: Optional[str] = None
    motivo: str

class OperacionAgrupada(BaseModel):
    operacion_id: Optional[UUID] = None
    numero_operacion: Optional[str] = None
    tipo: str
    tipo_operacion: str
    fecha: str  # ISO string Bolivia (converted from UTC)
    almacen_id: Optional[UUID] = None
    almacen_nombre: Optional[str] = None
    almacen_origen_id: Optional[UUID] = None
    almacen_origen_nombre: Optional[str] = None
    almacen_destino_id: Optional[UUID] = None
    almacen_destino_nombre: Optional[str] = None
    proveedor_id: Optional[UUID] = None
    proveedor_nombre: Optional[str] = None
    numero_factura: Optional[str] = None
    nota: Optional[str] = None
    usuario_id: Optional[UUID] = None
    usuario_nombre: Optional[str] = None
    total: Optional[Decimal] = None
    cantidad_total: Optional[Decimal] = None
    detalles: list
    estado: Optional[str] = None
    anulado: bool = False
    class Config:
        from_attributes = True

class AnularMovimientoRequest(BaseModel):
    motivo: str

class AnularTransferenciaRequest(BaseModel):
    motivo: str

class EditarOperacionRequest(BaseModel):
    nota: Optional[str] = None
    proveedor_id: Optional[UUID] = None
    numero_factura: Optional[str] = None
    items: Optional[list[dict]] = None  # [{producto_id, cantidad, precio_compra}]

class EditarItemOperacion(BaseModel):
    producto_id: UUID
    cantidad: Decimal
    precio_compra: Optional[Decimal] = None
    precio_venta: Optional[Decimal] = None
    nota: Optional[str] = None

# Bulk Operations Schemas
class EntradaBulkItem(BaseModel):
    producto_id: UUID
    cantidad: Decimal
    precio_compra: Optional[Decimal] = None
    precio_venta: Optional[Decimal] = None
    nota: Optional[str] = None
    actualizar_precios: bool = False
    crear_lote: bool = False

class EntradaBulkCreate(BaseModel):
    almacen_id: UUID
    proveedor_id: Optional[UUID] = None
    numero_factura: Optional[str] = None
    fecha: Optional[datetime] = None
    items: list[EntradaBulkItem]

class SalidaBulkItem(BaseModel):
    producto_id: UUID
    cantidad: Decimal
    razon: str

class SalidaBulkCreate(BaseModel):
    almacen_id: UUID
    motivo: str
    observaciones: Optional[str] = None
    items: list[SalidaBulkItem]

class OperacionBulkResponse(BaseModel):
    operacion_id: Optional[UUID] = None
    numero_operacion: Optional[str] = None
    exitosos: int
    fallidos: int
    mensajes: list[str]
    detalles: list[MovimientoStock]

class AjusteItem(BaseModel):
    producto_id: UUID
    stock_real: Decimal

class AjusteRequest(BaseModel):
    almacen_id: UUID
    motivo: str
    items: list[AjusteItem]

class AjusteResponse(BaseModel):
    operacion_id: UUID
    numero_operacion: str
    exitosos: int
    fallidos: int
    mensajes: list[str]
    detalles: list[MovimientoStock]


class OperacionBorradorBase(BaseModel):
    tipo_operacion: str
    titulo: str
    payload: dict[str, Any]


class OperacionBorradorCreate(OperacionBorradorBase):
    estado: str = "borrador"


class OperacionBorradorUpdate(BaseModel):
    tipo_operacion: Optional[str] = None
    titulo: Optional[str] = None
    payload: Optional[dict[str, Any]] = None


class OperacionBorradorRevision(BaseModel):
    respuesta: Optional[str] = None


class OperacionBorrador(OperacionBorradorBase):
    id: UUID
    usuario_id: UUID
    usuario_nombre: Optional[str] = None
    revisado_por: Optional[UUID] = None
    revisor_nombre: Optional[str] = None
    estado: str
    respuesta: Optional[str] = None
    creado_en: datetime
    actualizado_en: datetime
    enviado_en: Optional[datetime] = None
    revisado_en: Optional[datetime] = None
    class Config:
        from_attributes = True


class ActualizarPrecioItem(BaseModel):
    producto_id: UUID
    precio_compra: Optional[Decimal] = None
    precio_venta: Optional[Decimal] = None
    precio_venta_minimo: Optional[Decimal] = None
    margen_minimo_porcentaje: Optional[Decimal] = None


class ActualizarPreciosRequest(BaseModel):
    items: list[ActualizarPrecioItem]
    aplicar_porcentaje: Optional[Decimal] = None  # Porcentaje de aumento (ej: 5 para +5%, -3 para -3%)


class ConteoFisicoCreate(BaseModel):
    almacen_id: UUID
    incluir_sin_stock: bool = False

class ConteoFisicoDetalleUpdate(BaseModel):
    producto_id: UUID
    cantidad_contada: Optional[Decimal] = None

class ConteoFisicoGuardarLineas(BaseModel):
    lineas: list[ConteoFisicoDetalleUpdate]

class ConteoFisicoCompletar(BaseModel):
    nota: Optional[str] = None

class ConteoFisicoDetalleItem(BaseModel):
    id: UUID
    producto_id: UUID
    producto_nombre: str = ""
    producto_codigo: str = ""
    producto_unidad: str = ""
    stock_sistema: Decimal
    cantidad_contada: Optional[Decimal] = None
    diferencia: Optional[Decimal] = None
    class Config:
        from_attributes = True

class ConteoFisicoResponse(BaseModel):
    id: UUID
    almacen_id: UUID
    almacen_nombre: str = ""
    usuario_id: UUID
    usuario_nombre: str = ""
    sucursal_id: UUID
    estado: str
    numero: Optional[str] = None
    nota: Optional[str] = None
    creado_en: datetime
    actualizado_en: datetime
    iniciado_en: Optional[datetime] = None
    completado_en: Optional[datetime] = None
    anulado_en: Optional[datetime] = None
    total_productos: int = 0
    total_contados: int = 0
    total_sobrantes: Decimal = Decimal("0")
    total_faltantes: Decimal = Decimal("0")
    detalles: list[ConteoFisicoDetalleItem] = []
    class Config:
        from_attributes = True
