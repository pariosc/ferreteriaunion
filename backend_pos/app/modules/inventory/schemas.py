from pydantic import BaseModel, Field
from typing import Optional, Any, Literal
from uuid import UUID
from datetime import datetime
from decimal import Decimal

class SucursalBase(BaseModel):
    nombre: str
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    almacen_principal_id: Optional[UUID] = None
    cuenta_admin_id: Optional[UUID] = None

class SucursalCreate(SucursalBase):
    pass

class SucursalUpdate(BaseModel):
    nombre: Optional[str] = None
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    almacen_principal_id: Optional[UUID] = None
    meta_ganancia: Optional[float] = None
    esta_activo: Optional[bool] = None

class Sucursal(SucursalBase):
    id: UUID
    almacen_principal_id: Optional[UUID] = None
    meta_ganancia: Optional[float] = None
    esta_activo: bool
    creado_en: datetime
    class Config:
        from_attributes = True

class AlmacenBase(BaseModel):
    sucursal_id: UUID
    nombre: str
    direccion: Optional[str] = None
    cuenta_admin_id: Optional[UUID] = None

class AlmacenCreate(AlmacenBase):
    pass

class AlmacenUpdate(BaseModel):
    sucursal_id: Optional[UUID] = None
    nombre: Optional[str] = None
    direccion: Optional[str] = None
    esta_activo: Optional[bool] = None


class SucursalAlmacenBase(BaseModel):
    sucursal_id: UUID
    almacen_id: UUID
    es_principal: bool = False


class SucursalAlmacenCreate(SucursalAlmacenBase):
    pass


class SucursalAlmacen(SucursalAlmacenBase):
    id: UUID
    cuenta_admin_id: UUID
    esta_activo: bool
    creado_en: datetime

    class Config:
        from_attributes = True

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
    padre_id: Optional[UUID] = None
    categoria_global_id: Optional[UUID] = None
    controlar_stock_default: bool = True
    tipo_uso: Optional[Literal['catalizador']] = None
    color_pastel: Optional[str] = None
    cuenta_admin_id: Optional[UUID] = None

class CategoriaCreate(CategoriaBase):
    pass

class Categoria(CategoriaBase):
    id: UUID
    controlar_stock_default: bool
    tipo_uso: Optional[Literal['catalizador']] = None
    es_raiz: bool = True
    nivel: int = 0
    class Config:
        from_attributes = True

class CategoriaUpdate(BaseModel):
    nombre: Optional[str] = None
    padre_id: Optional[UUID] = None
    controlar_stock_default: Optional[bool] = None
    tipo_uso: Optional[Literal['catalizador']] = None
    color_pastel: Optional[str] = None

class ProveedorBase(BaseModel):
    nombre: str
    nit: Optional[str] = None
    telefono: Optional[str] = None
    cuenta_admin_id: Optional[UUID] = None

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

class UbicacionBase(BaseModel):
    nombre: str
    prioridad: int = 0

class UbicacionCreate(UbicacionBase):
    pass

class UbicacionUpdate(BaseModel):
    nombre: Optional[str] = None
    prioridad: Optional[int] = None
    esta_activo: Optional[bool] = None

class Ubicacion(UbicacionBase):
    id: UUID
    almacen_id: UUID
    esta_activo: bool
    class Config:
        from_attributes = True

class StockUbicacionOut(BaseModel):
    ubicacion_id: UUID
    nombre: str
    prioridad: int
    cantidad: Decimal

class ProductoBase(BaseModel):
    cuenta_admin_id: Optional[UUID] = None
    catalogo_producto_id: Optional[UUID] = None
    codigo: str
    nombre: str
    marca: Optional[str] = None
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
    codigo_barras: Optional[str] = Field(default=None, max_length=50)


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


class ProductoProveedorAsignacion(BaseModel):
    proveedor_id: UUID
    proveedor_nombre: Optional[str] = None
    es_principal: bool = False
    codigo_proveedor: Optional[str] = Field(default=None, max_length=80)
    costo_referencial: Optional[Decimal] = Field(default=None, ge=0)
    esta_activo: bool = True

    class Config:
        from_attributes = True


class ProductoPresentacionBase(BaseModel):
    producto_id: UUID
    cuenta_admin_id: Optional[UUID] = None
    nombre: str
    abreviatura: Optional[str] = None
    factor_unidad_base: Decimal
    codigo_barras: Optional[str] = Field(default=None, max_length=50)
    permite_compra: bool = True
    permite_venta: bool = True
    es_base: bool = False
    esta_activo: bool = True
    orden_visual: int = 0


class ProductoPresentacionCreate(ProductoPresentacionBase):
    pass


class ProductoPresentacionUpdate(BaseModel):
    nombre: Optional[str] = None
    abreviatura: Optional[str] = None
    factor_unidad_base: Optional[Decimal] = None
    codigo_barras: Optional[str] = Field(default=None, max_length=50)
    permite_compra: Optional[bool] = None
    permite_venta: Optional[bool] = None
    es_base: Optional[bool] = None
    esta_activo: Optional[bool] = None
    orden_visual: Optional[int] = None


class ProductoPresentacion(ProductoPresentacionBase):
    id: UUID
    cuenta_admin_id: UUID
    creado_en: datetime

    class Config:
        from_attributes = True


class SucursalProductoBase(BaseModel):
    sucursal_id: UUID
    producto_id: UUID
    cuenta_admin_id: Optional[UUID] = None
    esta_habilitado_venta: bool = True


class SucursalProductoCreate(SucursalProductoBase):
    pass


class SucursalProducto(SucursalProductoBase):
    id: UUID
    cuenta_admin_id: UUID
    creado_en: datetime

    class Config:
        from_attributes = True


class SucursalPresentacionPrecioBase(BaseModel):
    sucursal_id: UUID
    presentacion_id: UUID
    cuenta_admin_id: Optional[UUID] = None
    precio_venta: Decimal
    precio_minimo: Optional[Decimal] = None
    esta_activo: bool = True


class SucursalPresentacionPrecioCreate(SucursalPresentacionPrecioBase):
    pass


class SucursalPresentacionPrecio(SucursalPresentacionPrecioBase):
    id: UUID
    cuenta_admin_id: UUID
    creado_en: datetime

    class Config:
        from_attributes = True

class ProductoCreate(ProductoBase):
    componentes_venta: list[ProductoComponenteVentaCreate] = []
    proveedores: list[ProductoProveedorAsignacion] = []

class ProductoUpdate(BaseModel):
    cuenta_admin_id: Optional[UUID] = None
    codigo: Optional[str] = None
    codigo_barras: Optional[str] = Field(default=None, max_length=50)
    nombre: Optional[str] = None
    marca: Optional[str] = None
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
    proveedores: Optional[list[ProductoProveedorAsignacion]] = None


class ProductoImagenExistenteRequest(BaseModel):
    imagen_url: Optional[str] = Field(default=None, max_length=500)


class CatalogoProductoResumen(BaseModel):
    id: UUID
    nombre: str
    marca: Optional[str] = None
    proveedor_global_nombre: Optional[str] = None
    descripcion: Optional[str] = None
    codigo_barras_global: Optional[str] = None
    imagen_url: Optional[str] = None
    estado: str

    class Config:
        from_attributes = True

class SugerenciaPedidoItem(BaseModel):
    producto_id: UUID
    producto_codigo: str
    producto_nombre: str
    categoria_id: Optional[UUID] = None
    categoria_nombre: Optional[str] = None
    categoria_padre_id: Optional[UUID] = None
    categoria_padre_nombre: Optional[str] = None
    marca: Optional[str] = None
    unidad: str
    stock_actual: float
    reservado: float
    disponible: float
    stock_minimo: float
    faltante: float
    cantidad_sugerida: float
    precio_estimado: float
    subtotal_estimado: float

class SugerenciaPedidoGrupo(BaseModel):
    proveedor_id: Optional[UUID] = None
    proveedor_nombre: str
    total_items: int
    total_estimado_bs: float
    items: list[SugerenciaPedidoItem]

class SugerenciaPedidoResponse(BaseModel):
    generado_en: datetime
    almacen_id: Optional[UUID] = None
    factor: float
    total_general_bs: float
    grupos: list[SugerenciaPedidoGrupo]

class ProductoEstadoBulkRequest(BaseModel):
    producto_ids: list[UUID]
    esta_activo: bool

class ProductoEstadoBulkOmitido(BaseModel):
    id: UUID
    codigo: Optional[str] = None
    nombre: Optional[str] = None
    motivo: str

class ProductoEstadoBulkResponse(BaseModel):
    actualizados: int
    esta_activo: bool
    omitidos: list[ProductoEstadoBulkOmitido] = []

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
    proveedores: list[ProductoProveedorAsignacion] = []
    presentaciones: list[ProductoPresentacion] = []
    catalogo_producto: Optional[CatalogoProductoResumen] = None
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
    costo_unitario: Decimal = Field(gt=0)
    precio_venta: Optional[Decimal] = Field(default=None, ge=0)
    cantidad: Decimal = Field(gt=0)
    fecha_vencimiento: Optional[datetime] = None
    ubicacion_id: Optional[UUID] = None

class LoteCreate(BaseModel):
    almacen_id: UUID
    numero_lote: Optional[str] = Field(default=None, max_length=50)
    nota: Optional[str] = Field(default=None, max_length=500)
    items: list[LoteItemCreate] = Field(min_length=1, max_length=500)

class LoteUpdate(BaseModel):
    precio_venta: Optional[Decimal] = Field(default=None, ge=0)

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
    ubicacion: Optional[str] = None

class StockCreate(StockBase):
    pass

class StockUpdate(BaseModel):
    cantidad: Decimal

class StockUbicacionUpdate(BaseModel):
    almacen_id: UUID
    ubicacion: Optional[str] = None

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
    presentacion_id: Optional[UUID] = None
    cantidad: Decimal
    cantidad_presentacion: Optional[Decimal] = None
    factor_unidad_base_snapshot: Optional[Decimal] = None
    precio_unitario: Decimal
    ubicacion_id: Optional[UUID] = None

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

class TransferenciaDetalleCreate(BaseModel):
    producto_id: UUID
    cantidad: Decimal = Field(gt=0)
    presentacion_id: Optional[UUID] = None
    cantidad_presentacion: Optional[Decimal] = Field(default=None, gt=0)

class TransferenciaCreate(TransferenciaBase):
    detalles: list[TransferenciaDetalleCreate] = Field(min_length=1, max_length=500)

class Transferencia(TransferenciaBase):
    id: UUID
    cuenta_admin_id: Optional[UUID] = None
    usuario_id: UUID
    estado: str
    numero_operacion: Optional[str] = None
    creado_en: datetime
    completado_en: Optional[datetime] = None
    confirmado_en: Optional[datetime] = None
    class Config:
        from_attributes = True

class DetalleTransferenciaBase(BaseModel):
    producto_id: UUID
    cantidad: Decimal
    cantidad_base: Optional[Decimal] = None
    presentacion_id: Optional[UUID] = None
    presentacion_nombre_snapshot: Optional[str] = None
    cantidad_presentacion: Optional[Decimal] = None
    factor_unidad_base_snapshot: Optional[Decimal] = None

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
    cantidad: Decimal = Field(gt=0)
    presentacion_id: Optional[UUID] = None
    cantidad_presentacion: Optional[Decimal] = Field(default=None, gt=0)
    precio_compra: Optional[Decimal] = Field(default=None, ge=0)
    precio_venta: Optional[Decimal] = Field(default=None, ge=0)
    precio_venta_minimo: Optional[Decimal] = Field(default=None, ge=0)
    nota: Optional[str] = None
    actualizar_precios_producto: bool = False
    crear_lote: bool = False
    ubicacion_id: Optional[UUID] = None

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
    anulado_en: Optional[str] = None
    anulado_por: Optional[UUID] = None
    anulado_por_nombre: Optional[str] = None
    anulado_motivo: Optional[str] = None
    editado_en: Optional[str] = None
    editado_por: Optional[UUID] = None
    editado_por_nombre: Optional[str] = None
    class Config:
        from_attributes = True

class AnularMovimientoRequest(BaseModel):
    motivo: str

class AnularTransferenciaRequest(BaseModel):
    motivo: str

class EditarOperacionRequest(BaseModel):
    nota: Optional[str] = None
    motivo: Optional[str] = None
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
    presentacion_id: Optional[UUID] = None
    cantidad: Decimal = Field(gt=0)
    cantidad_presentacion: Optional[Decimal] = Field(default=None, gt=0)
    precio_compra: Optional[Decimal] = Field(default=None, ge=0)
    precio_venta: Optional[Decimal] = Field(default=None, ge=0)
    precio_venta_minimo: Optional[Decimal] = Field(default=None, ge=0)
    nota: Optional[str] = None
    actualizar_precios: bool = False
    crear_lote: bool = False
    ubicacion_id: Optional[UUID] = None

class EntradaBulkCreate(BaseModel):
    almacen_id: UUID
    proveedor_id: Optional[UUID] = None
    numero_factura: Optional[str] = None
    fecha: Optional[datetime] = None
    items: list[EntradaBulkItem] = Field(min_length=1, max_length=500)

class SalidaBulkItem(BaseModel):
    producto_id: UUID
    cantidad: Decimal = Field(gt=0)
    razon: str = Field(min_length=1, max_length=200)
    ubicacion_id: Optional[UUID] = None

class SalidaBulkCreate(BaseModel):
    almacen_id: UUID
    motivo: str
    observaciones: Optional[str] = None
    proveedor_id: Optional[UUID] = None
    items: list[SalidaBulkItem] = Field(min_length=1, max_length=500)

class ConversionInventarioCreate(BaseModel):
    almacen_id: UUID
    producto_origen_id: UUID
    cantidad_origen: Decimal = Field(gt=0)
    producto_resultado_id: UUID
    cantidad_resultado: Decimal = Field(gt=0)
    nota: Optional[str] = Field(default=None, max_length=1000)
    actualizar_precios: bool = False
    precio_venta: Optional[Decimal] = Field(default=None, ge=0)
    precio_minimo: Optional[Decimal] = Field(default=None, ge=0)

class ConversionInventarioResponse(BaseModel):
    operacion_id: UUID
    numero_operacion: str
    cantidad_origen: Decimal
    cantidad_resultado: Decimal
    costo_total: Decimal
    costo_unitario_resultado: Decimal
    anulado: bool = False

class OperacionBulkResponse(BaseModel):
    operacion_id: Optional[UUID] = None
    numero_operacion: Optional[str] = None
    exitosos: int
    fallidos: int
    mensajes: list[str]
    detalles: list[MovimientoStock]

class AjusteItem(BaseModel):
    producto_id: UUID
    cantidad_base: Decimal  # negativo=salida, positivo=entrada
    costo_unitario: Optional[Decimal] = None

class AjusteRequest(BaseModel):
    almacen_id: UUID
    motivo: str
    observacion: Optional[str] = None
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
    almacen_destino_id: Optional[UUID] = None
    payload_confirmado: Optional[dict[str, Any]] = None


class OperacionBorrador(OperacionBorradorBase):
    id: UUID
    usuario_id: UUID
    cuenta_admin_id: Optional[UUID] = None
    sucursal_id: Optional[UUID] = None
    usuario_nombre: Optional[str] = None
    revisado_por: Optional[UUID] = None
    revisor_nombre: Optional[str] = None
    almacen_destino_id: Optional[UUID] = None
    operacion_generada_id: Optional[UUID] = None
    estado: str
    respuesta: Optional[str] = None
    creado_en: datetime
    actualizado_en: datetime
    enviado_en: Optional[datetime] = None
    revisado_en: Optional[datetime] = None
    confirmado_en: Optional[datetime] = None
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


class CentroPrecioUpdateItem(BaseModel):
    sucursal_id: UUID
    presentacion_id: UUID
    precio_venta: Decimal
    precio_minimo: Optional[Decimal] = None
    esta_activo: bool = True


class CentroPreciosUpdateRequest(BaseModel):
    items: list[CentroPrecioUpdateItem]


class GrupoPrecioRequest(BaseModel):
    nombre: str = Field(min_length=1, max_length=120)
    presentacion_ids: list[UUID] = Field(min_length=1, max_length=500)


class GrupoPrecioUpdateRequest(BaseModel):
    nombre: Optional[str] = Field(default=None, min_length=1, max_length=120)
    presentacion_ids: Optional[list[UUID]] = Field(default=None, max_length=500)


class ConteoFisicoCreate(BaseModel):
    almacen_id: UUID
    incluir_sin_stock: bool = False

class ConteoFisicoDetalleUpdate(BaseModel):
    producto_id: UUID
    cantidad_contada: Optional[Decimal] = Field(default=None, ge=0)
    presentacion_id: Optional[UUID] = None
    cantidad_presentacion: Optional[Decimal] = Field(default=None, ge=0)
    costo_unitario: Optional[Decimal] = Field(default=None, ge=0)
    desglose_ubicaciones: Optional[dict[UUID, Decimal]] = None

class ConteoFisicoGuardarLineas(BaseModel):
    lineas: list[ConteoFisicoDetalleUpdate]

class ConteoFisicoCompletar(BaseModel):
    nota: Optional[str] = None
    motivo: Optional[str] = None
    observacion: Optional[str] = None

class ConteoFisicoDetalleItem(BaseModel):
    id: UUID
    producto_id: UUID
    producto_nombre: str = ""
    producto_codigo: str = ""
    producto_codigo_barras: str = ""
    producto_unidad: str = ""
    producto_marca: Optional[str] = None
    categoria_id: Optional[UUID] = None
    categoria_nombre: Optional[str] = None
    categoria_padre_id: Optional[UUID] = None
    categoria_padre_nombre: Optional[str] = None
    proveedor_id: Optional[UUID] = None
    proveedor_nombre: Optional[str] = None
    ubicacion: Optional[str] = None
    ubicacion_ids: list[UUID] = Field(default_factory=list)
    presentacion_id: Optional[UUID] = None
    presentacion_nombre_snapshot: Optional[str] = None
    factor_unidad_base_snapshot: Optional[Decimal] = None
    cantidad_presentacion: Optional[Decimal] = None
    stock_sistema: Decimal
    stock_actual: Decimal = Decimal("0")
    stock_lotes: Decimal = Decimal("0")
    diferencia_stock_lotes: Decimal = Decimal("0")
    total_lotes: int = 0
    cantidad_contada: Optional[Decimal] = None
    diferencia: Optional[Decimal] = None
    costo_unitario: Optional[Decimal] = None
    costo_sugerido: Optional[Decimal] = None
    costo_sugerido_origen: Optional[str] = None
    desglose_ubicaciones: Optional[dict[UUID, Decimal]] = None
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
    motivo: Optional[str] = None
    observacion: Optional[str] = None
    creado_en: datetime
    actualizado_en: datetime
    iniciado_en: Optional[datetime] = None
    completado_en: Optional[datetime] = None
    confirmado_en: Optional[datetime] = None
    anulado_en: Optional[datetime] = None
    total_productos: int = 0
    total_contados: int = 0
    total_sobrantes: Decimal = Decimal("0")
    total_faltantes: Decimal = Decimal("0")
    total_inconsistencias_lotes: int = 0
    detalles: list[ConteoFisicoDetalleItem] = []
    class Config:
        from_attributes = True


MOTIVOS_AJUSTE = [
    "merma",
    "rotura",
    "pérdida",
    "error de registro",
    "sobrante físico",
    "corrección administrativa",
    "otro",
]

class AjusteInventarioItemInput(BaseModel):
    producto_id: UUID
    cantidad_base: Decimal  # negativo=salida, positivo=entrada
    costo_unitario: Optional[Decimal] = None  # obligatorio para ajustes positivos
    presentacion_id: Optional[UUID] = None
    cantidad_presentacion: Optional[Decimal] = None

class AjusteInventarioCreate(BaseModel):
    almacen_id: UUID
    motivo: str
    observacion: Optional[str] = None
    items: list[AjusteInventarioItemInput] = Field(min_length=1, max_length=500)

class AjusteInventarioLoteItem(BaseModel):
    lote_item_id: UUID
    cantidad_base: Decimal
    costo_unitario: Optional[Decimal] = None
    class Config:
        from_attributes = True

class AjusteInventarioItemResponse(BaseModel):
    id: UUID
    producto_id: UUID
    producto_nombre: str = ""
    producto_codigo: str = ""
    producto_unidad: str = ""
    presentacion_id: Optional[UUID] = None
    presentacion_nombre_snapshot: Optional[str] = None
    cantidad_base: Decimal
    cantidad_presentacion: Optional[Decimal] = None
    costo_unitario: Optional[Decimal] = None
    stock_sistema_snapshot: Optional[Decimal] = None
    stock_antes: Optional[Decimal] = None
    stock_despues: Optional[Decimal] = None
    lotes: list[AjusteInventarioLoteItem] = []
    class Config:
        from_attributes = True

class AjusteInventarioResponse(BaseModel):
    id: UUID
    cuenta_admin_id: Optional[UUID] = None
    almacen_id: UUID
    almacen_nombre: str = ""
    usuario_id: UUID
    usuario_nombre: str = ""
    sucursal_id: Optional[UUID] = None
    conteo_id: Optional[UUID] = None
    tipo_origen: str
    numero_operacion: Optional[str] = None
    motivo: str
    observacion: Optional[str] = None
    estado: str
    creado_en: datetime
    confirmado_en: Optional[datetime] = None
    total_items: int = 0
    items: list[AjusteInventarioItemResponse] = []
    class Config:
        from_attributes = True
