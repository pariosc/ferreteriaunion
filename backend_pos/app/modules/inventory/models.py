from sqlalchemy import Column, String, Text, Boolean, DateTime, Numeric, ForeignKey, UniqueConstraint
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
    meta_ganancia = Column(Numeric(12, 2), nullable=True, default=None)
    # % de penalizacion para estimar ganancia de preparados (0-100)
    penalizacion_preparados_pct = Column(Numeric(5, 2), nullable=True, default=None)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime, server_default=func.now())


class Almacen(Base):
    __tablename__ = "almacenes"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    nombre = Column(String(100), nullable=False)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime, server_default=func.now())
    sucursal = relationship("Sucursal")


class Categoria(Base):
    __tablename__ = "categorias"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    nombre = Column(String(100), nullable=False)
    padre_id = Column(UUID(as_uuid=True), ForeignKey("categorias.id"))
    controlar_stock_default = Column(Boolean, default=True)
    color_pastel = Column(String(20), nullable=True)


class Proveedor(Base):
    __tablename__ = "proveedores"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    nombre = Column(String(120), nullable=False)
    nit = Column(String(20))
    telefono = Column(String(20))
    esta_activo = Column(Boolean, default=True)


class Producto(Base):
    __tablename__ = "productos"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    codigo = Column(String(50), unique=True, nullable=False)
    nombre = Column(String(200), nullable=False)
    color = Column(String(20), default="#E8000E")
    categoria_id = Column(UUID(as_uuid=True), ForeignKey("categorias.id"))
    proveedor_id = Column(UUID(as_uuid=True), ForeignKey("proveedores.id"))
    precio_compra = Column(Numeric(12, 2), nullable=False)
    precio_venta = Column(Numeric(12, 2), nullable=False)
    unidad = Column(String(20), default="unidad")
    stock_minimo = Column(Numeric(12, 3), default=0)
    controlar_stock = Column(Boolean, default=True)
    equivalencia_litros = Column(Numeric(12, 3), default=1.0)
    imagen_url = Column(String(500), nullable=True)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime, server_default=func.now())
    historial_precios = relationship("HistorialPrecio", back_populates="producto")
    categoria = relationship("Categoria")


class HistorialPrecio(Base):
    __tablename__ = "historial_precios"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    precio_venta = Column(Numeric(12, 2), nullable=False)
    precio_compra = Column(Numeric(12, 2), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    creado_en = Column(DateTime, server_default=func.now())
    producto = relationship("Producto", back_populates="historial_precios")


class Stock(Base):
    __tablename__ = "stock"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    cantidad = Column(Numeric(12, 3), nullable=False, default=0)
    actualizado_en = Column(DateTime, server_default=func.now(), onupdate=func.now())
    __table_args__ = (UniqueConstraint('producto_id', 'almacen_id', name='uq_stock_producto_almacen'),)


class DetalleCompra(Base):
    __tablename__ = "detalle_compras"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    compra_id = Column(UUID(as_uuid=True), ForeignKey("compras.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Numeric(12, 3), nullable=False)
    precio_unitario = Column(Numeric(12, 2), nullable=False)
    subtotal = Column(Numeric(12, 2), nullable=False)
    compra = relationship("Compra", back_populates="detalles")


class Compra(Base):
    __tablename__ = "compras"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    proveedor_id = Column(UUID(as_uuid=True), ForeignKey("proveedores.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    numero_factura = Column(String(50))
    total = Column(Numeric(12, 2), nullable=False)
    creado_en = Column(DateTime, server_default=func.now())
    detalles = relationship("DetalleCompra", back_populates="compra", cascade="all, delete-orphan")

class Transferencia(Base):
    __tablename__ = "transferencias"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    almacen_origen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    almacen_destino_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    estado = Column(String(20), default="pendiente")
    nota = Column(Text)
    numero_operacion = Column(String(20))
    creado_en = Column(DateTime, server_default=func.now())
    completado_en = Column(DateTime)

class DetalleTransferencia(Base):
    __tablename__ = "detalle_transferencias"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    transferencia_id = Column(UUID(as_uuid=True), ForeignKey("transferencias.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Numeric(12, 3), nullable=False)

class MovimientoStock(Base):
    __tablename__ = "movimientos_stock"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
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
    anulado_en = Column(DateTime)
    anulado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    anulado_motivo = Column(Text)
    numero_operacion = Column(String(20))
    proveedor_id = Column(UUID(as_uuid=True), ForeignKey("proveedores.id"))
    numero_factura = Column(String(50))
    creado_en = Column(DateTime, server_default=func.now())

class OperacionSecuencia(Base):
    __tablename__ = "operaciones_secuencia"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    operacion_id = Column(UUID(as_uuid=True), nullable=False)
    tipo = Column(String(20), nullable=False)
    numero = Column(String(20), nullable=False)
    creado_en = Column(DateTime, server_default=func.now())
