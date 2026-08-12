from sqlalchemy import Column, String, Text, Boolean, DateTime, Numeric, ForeignKey, UniqueConstraint, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text
from sqlalchemy.orm import relationship
from app.core.database import Base


class Sucursal(Base):
    __tablename__ = "sucursales"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    nombre = Column(String(100), nullable=False)
    direccion = Column(Text)
    telefono = Column(String(20))
    almacen_principal_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id", ondelete="SET NULL"), nullable=True)
    meta_ganancia = Column(Numeric(12, 2), nullable=True, default=None)
    # % de penalizacion para estimar ganancia de preparados (0-100)
    penalizacion_preparados_pct = Column(Numeric(5, 2), nullable=True, default=None)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())


class Almacen(Base):
    __tablename__ = "almacenes"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    nombre = Column(String(100), nullable=False)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    sucursal = relationship("Sucursal", foreign_keys=[sucursal_id])


class Categoria(Base):
    __tablename__ = "categorias"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    nombre = Column(String(100), nullable=False)
    controlar_stock_default = Column(Boolean, default=True)
    tipo_uso = Column(String(20), nullable=True)
    color_pastel = Column(String(20), nullable=True)


class Proveedor(Base):
    __tablename__ = "proveedores"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    nombre = Column(String(120), nullable=False)
    nit = Column(String(20))
    telefono = Column(String(20))
    esta_activo = Column(Boolean, default=True)


class Lote(Base):
    __tablename__ = "lotes"
    __table_args__ = (
        Index('ix_lotes_almacen_id', 'almacen_id'),
        Index('ix_lotes_creado_en', 'creado_en'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    numero_lote = Column(String(50), nullable=True)
    movimiento_id = Column(UUID(as_uuid=True), ForeignKey("movimientos_stock.id"), nullable=True)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    nota = Column(Text, nullable=True)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    almacen = relationship("Almacen")
    items = relationship("LoteItem", back_populates="lote", cascade="all, delete-orphan")


class LoteItem(Base):
    __tablename__ = "lote_items"
    __table_args__ = (
        Index('ix_lote_items_lote_id', 'lote_id'),
        Index('ix_lote_items_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    lote_id = Column(UUID(as_uuid=True), ForeignKey("lotes.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=False)
    precio_venta = Column(Numeric(12, 2), nullable=True)
    cantidad_original = Column(Numeric(12, 3), nullable=False)
    cantidad_restante = Column(Numeric(12, 3), nullable=False)
    compra_id = Column(UUID(as_uuid=True), ForeignKey("compras.id"), nullable=True)
    fecha_vencimiento = Column(DateTime(timezone=True), nullable=True)

    lote = relationship("Lote", back_populates="items")
    producto = relationship("Producto")


class Producto(Base):
    __tablename__ = "productos"
    __table_args__ = (
        Index('ix_productos_categoria_id', 'categoria_id'),
        Index('ix_productos_proveedor_id', 'proveedor_id'),
        Index('ix_productos_codigo_barras', 'codigo_barras'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    codigo = Column(String(50), unique=True, nullable=False)
    codigo_barras = Column(String(50), nullable=True)
    nombre = Column(String(200), nullable=False)
    color = Column(String(20), default="#E8000E")
    categoria_id = Column(UUID(as_uuid=True), ForeignKey("categorias.id"))
    proveedor_id = Column(UUID(as_uuid=True), ForeignKey("proveedores.id"))
    precio_compra = Column(Numeric(12, 2), nullable=False)
    precio_venta = Column(Numeric(12, 2), nullable=False)
    precio_venta_minimo = Column(Numeric(12, 2), nullable=True)
    margen_minimo_porcentaje = Column(Numeric(5, 2), default=0)
    unidad = Column(String(20), default="unidad")
    stock_minimo = Column(Numeric(12, 3), default=0)
    controlar_stock = Column(Boolean, default=True)
    equivalencia_litros = Column(Numeric(12, 3), nullable=True, default=None)
    usa_conversion = Column(Boolean, default=False)
    unidad_venta = Column(String(20), default="unidad")
    factor_conversion = Column(Numeric(12, 3), default=1.0)
    imagen_url = Column(String(500), nullable=True)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    historial_precios = relationship("HistorialPrecio", back_populates="producto")
    categoria = relationship("Categoria")
    proveedor = relationship("Proveedor")
    componentes_venta = relationship(
        "ProductoComponenteVenta",
        foreign_keys="ProductoComponenteVenta.producto_principal_id",
        back_populates="producto_principal",
        cascade="all, delete-orphan",
    )


class ProductoComponenteVenta(Base):
    __tablename__ = "producto_componentes_venta"
    __table_args__ = (
        UniqueConstraint('producto_principal_id', 'producto_componente_id', name='uq_producto_componente_venta'),
        Index('ix_producto_componentes_principal', 'producto_principal_id'),
        Index('ix_producto_componentes_componente', 'producto_componente_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_principal_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    producto_componente_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad_por_unidad = Column(Numeric(12, 3), nullable=False, default=1)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    producto_principal = relationship("Producto", foreign_keys=[producto_principal_id], back_populates="componentes_venta")
    producto_componente = relationship("Producto", foreign_keys=[producto_componente_id])

    @property
    def producto_componente_nombre(self):
        return self.producto_componente.nombre if self.producto_componente else None

    @property
    def producto_componente_codigo(self):
        return self.producto_componente.codigo if self.producto_componente else None


class HistorialPrecio(Base):
    __tablename__ = "historial_precios"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    precio_venta = Column(Numeric(12, 2), nullable=False)
    precio_compra = Column(Numeric(12, 2), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    producto = relationship("Producto", back_populates="historial_precios")


class Stock(Base):
    __tablename__ = "stock"
    __table_args__ = (
        UniqueConstraint('producto_id', 'almacen_id', name='uq_stock_producto_almacen'),
        Index('ix_stock_almacen_id', 'almacen_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    cantidad = Column(Numeric(12, 3), nullable=False, default=0)
    alerta_ignorada = Column(Boolean, default=False, server_default=text("false"))
    alerta_ignorada_en = Column(DateTime(timezone=True), nullable=True)
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    producto = relationship("Producto")
    almacen = relationship("Almacen")
class DetalleCompra(Base):
    __tablename__ = "detalle_compras"
    __table_args__ = (
        Index('ix_detalle_compras_compra_id', 'compra_id'),
        Index('ix_detalle_compras_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    compra_id = Column(UUID(as_uuid=True), ForeignKey("compras.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Numeric(12, 3), nullable=False)
    precio_unitario = Column(Numeric(12, 2), nullable=False)
    subtotal = Column(Numeric(12, 2), nullable=False)
    lote_item_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=True)
    compra = relationship("Compra", back_populates="detalles")


class Compra(Base):
    __tablename__ = "compras"
    __table_args__ = (
        Index('ix_compras_almacen_id', 'almacen_id'),
        Index('ix_compras_proveedor_id', 'proveedor_id'),
        Index('ix_compras_creado_en', 'creado_en'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    proveedor_id = Column(UUID(as_uuid=True), ForeignKey("proveedores.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    numero_factura = Column(String(50))
    total = Column(Numeric(12, 2), nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    detalles = relationship("DetalleCompra", back_populates="compra", cascade="all, delete-orphan")

class Transferencia(Base):
    __tablename__ = "transferencias"
    __table_args__ = (
        Index('ix_transferencias_almacen_origen_id', 'almacen_origen_id'),
        Index('ix_transferencias_almacen_destino_id', 'almacen_destino_id'),
        Index('ix_transferencias_creado_en', 'creado_en'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    almacen_origen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    almacen_destino_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    estado = Column(String(20), default="pendiente")
    nota = Column(Text)
    numero_operacion = Column(String(20))
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    completado_en = Column(DateTime(timezone=True))

class DetalleTransferencia(Base):
    __tablename__ = "detalle_transferencias"
    __table_args__ = (
        Index('ix_detalle_transferencias_transferencia_id', 'transferencia_id'),
        Index('ix_detalle_transferencias_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    transferencia_id = Column(UUID(as_uuid=True), ForeignKey("transferencias.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Numeric(12, 3), nullable=False)

class MovimientoStock(Base):
    __tablename__ = "movimientos_stock"
    __table_args__ = (
        Index('ix_movimientos_stock_almacen_creado_en', 'almacen_id', 'creado_en'),
        Index('ix_movimientos_stock_producto_creado_en', 'producto_id', 'creado_en'),
        Index('ix_movimientos_stock_tipo_creado_en', 'tipo', 'creado_en'),
        Index('ix_movimientos_stock_operacion_id', 'operacion_id'),
        Index('ix_movimientos_stock_ref_id', 'ref_id'),
        Index('ix_movimientos_stock_anulado', 'anulado'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    lote_item_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=True)
    operacion_id = Column(UUID(as_uuid=True))
    tipo = Column(String(20), nullable=False)  # entrada, salida, transferencia_out, transferencia_in, ajuste
    ref_id = Column(UUID(as_uuid=True))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    cantidad = Column(Numeric(12, 3), nullable=False)  # positivo=entrada, negativo=salida
    precio_compra = Column(Numeric(12, 2))
    precio_venta = Column(Numeric(12, 2))
    stock_antes = Column(Numeric(12, 3))
    stock_despues = Column(Numeric(12, 3))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    nota = Column(Text)
    anulado = Column(Boolean, default=False)
    anulado_en = Column(DateTime(timezone=True))
    anulado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    anulado_motivo = Column(Text)
    numero_operacion = Column(String(20))
    proveedor_id = Column(UUID(as_uuid=True), ForeignKey("proveedores.id"))
    numero_factura = Column(String(50))
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    producto = relationship("Producto")
    almacen = relationship("Almacen")

class OperacionSecuencia(Base):
    __tablename__ = "operaciones_secuencia"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    operacion_id = Column(UUID(as_uuid=True), nullable=False)
    tipo = Column(String(20), nullable=False)
    numero = Column(String(20), nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())


class OperacionBorrador(Base):
    __tablename__ = "operacion_borradores"
    __table_args__ = (
        Index('ix_operacion_borradores_estado', 'estado'),
        Index('ix_operacion_borradores_usuario_estado', 'usuario_id', 'estado'),
        Index('ix_operacion_borradores_tipo_estado', 'tipo_operacion', 'estado'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    revisado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    tipo_operacion = Column(String(20), nullable=False)
    estado = Column(String(20), nullable=False, default="borrador")
    titulo = Column(String(160), nullable=False)
    payload = Column(JSONB, nullable=False)
    respuesta = Column(Text, nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    enviado_en = Column(DateTime(timezone=True), nullable=True)
    revisado_en = Column(DateTime(timezone=True), nullable=True)


class ConsumoBase(Base):
    __tablename__ = "consumos_bases"
    __table_args__ = (
        Index('ix_consumos_bases_almacen_creado', 'almacen_id', 'creado_en'),
        Index('ix_consumos_bases_producto_creado', 'producto_id', 'creado_en'),
        Index('ix_consumos_bases_movimiento_id', 'movimiento_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    movimiento_id = Column(UUID(as_uuid=True), ForeignKey("movimientos_stock.id"), nullable=True)
    cantidad = Column(Numeric(12, 3), nullable=False)
    unidad_ingreso = Column(String(20), nullable=False, default="litro")
    cantidad_ingresada = Column(Numeric(12, 3), nullable=False)
    equivalencia_litros = Column(Numeric(12, 3), nullable=False, default=1.0)
    nota = Column(Text)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    anulado = Column(Boolean, default=False)
    anulado_en = Column(DateTime(timezone=True))
    anulado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    anulado_motivo = Column(Text)

    producto = relationship("Producto")
    almacen = relationship("Almacen")


class ConteoFisico(Base):
    __tablename__ = "conteos_fisicos"
    __table_args__ = (
        Index('ix_conteos_fisicos_almacen_creado', 'almacen_id', 'creado_en'),
        Index('ix_conteos_fisicos_estado', 'estado'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    estado = Column(String(20), nullable=False, default="borrador")
    numero = Column(String(30), nullable=True)
    nota = Column(Text)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    iniciado_en = Column(DateTime(timezone=True))
    completado_en = Column(DateTime(timezone=True))
    anulado_en = Column(DateTime(timezone=True))

    almacen = relationship("Almacen")
    usuario = relationship("Usuario")
    detalles = relationship("ConteoFisicoDetalle", back_populates="conteo", cascade="all, delete-orphan")


class ConteoFisicoDetalle(Base):
    __tablename__ = "conteos_fisicos_detalle"
    __table_args__ = (
        Index('ix_conteos_fisicos_detalle_conteo', 'conteo_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    conteo_id = Column(UUID(as_uuid=True), ForeignKey("conteos_fisicos.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    stock_sistema = Column(Numeric(12, 3), nullable=False, default=0)
    cantidad_contada = Column(Numeric(12, 3), nullable=True)
    diferencia = Column(Numeric(12, 3), nullable=True)

    conteo = relationship("ConteoFisico", back_populates="detalles")
    producto = relationship("Producto")
