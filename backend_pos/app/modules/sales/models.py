from sqlalchemy import Column, String, DateTime, Numeric, ForeignKey, Integer, Sequence, Boolean, Text, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text
from sqlalchemy.orm import relationship
from decimal import Decimal
from app.core.database import Base
from app.modules.auth.models import Usuario
from app.modules.inventory.models import Almacen, Producto, Sucursal

venta_numero_seq = Sequence('venta_numero_seq')

class Cliente(Base):
    __tablename__ = "clientes"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    nombre_completo = Column(String(150), nullable=False)
    nit = Column(String(20))
    telefono = Column(String(20))
    esta_activo = Column(Boolean, default=True)

class SesionCaja(Base):
    __tablename__ = "sesiones_caja"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    apertura_en = Column(DateTime, nullable=False, server_default=func.now())
    cierre_en = Column(DateTime)
    monto_apertura = Column(Numeric(12, 2), nullable=False, default=0)
    monto_real = Column(Numeric(12, 2))
    estado = Column(String(20), default="abierta")
    nota_cierre = Column(String(500))

    usuario = relationship("Usuario", foreign_keys=[usuario_id])
    sucursal = relationship("Sucursal", foreign_keys=[sucursal_id])
    movimientos = relationship("MovimientoCaja", back_populates="sesion")
    ventas = relationship("Venta", back_populates="sesion_caja")

class MovimientoCaja(Base):
    __tablename__ = "movimientos_caja"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    sesion_caja_id = Column(UUID(as_uuid=True), ForeignKey("sesiones_caja.id"), nullable=False)
    tipo = Column(String(20), nullable=False)  # 'ingreso' o 'egreso'
    monto = Column(Numeric(12, 2), nullable=False)
    concepto = Column(String(200), nullable=False)
    comprobante = Column(String(100))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    sesion = relationship("SesionCaja", back_populates="movimientos")
    usuario = relationship("Usuario")

class Venta(Base):
    __tablename__ = "ventas"
    __table_args__ = (
        Index('ix_ventas_sucursal_creado_en', 'sucursal_id', 'creado_en'),
        Index('ix_ventas_almacen_creado_en', 'almacen_id', 'creado_en'),
        Index('ix_ventas_cliente_id', 'cliente_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    numero_nota = Column(Integer, Sequence('venta_numero_seq'), unique=True, nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("clientes.id"))
    sesion_caja_id = Column(UUID(as_uuid=True), ForeignKey("sesiones_caja.id"))
    total = Column(Numeric(12, 2), nullable=False)
    descuento = Column(Numeric(12, 2), default=Decimal("0"))
    descuento_tipo = Column(String(10), default="bs")
    metodo_pago = Column(String(20), default="efectivo")
    anulada = Column(Boolean, default=False)
    anulada_en = Column(DateTime, nullable=True)
    anulada_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    anulada_motivo = Column(String(500), nullable=True)
    creado_en = Column(DateTime, server_default=func.now())

    cliente = relationship("Cliente", foreign_keys=[cliente_id])
    usuario = relationship("Usuario", foreign_keys=[usuario_id])
    anulador = relationship("Usuario", foreign_keys=[anulada_por])
    almacen = relationship("Almacen", foreign_keys=[almacen_id])
    sucursal = relationship("Sucursal", foreign_keys=[sucursal_id])
    detalles = relationship("DetalleVenta", back_populates="venta")
    sesion_caja = relationship("SesionCaja", back_populates="ventas")

class DetalleVenta(Base):
    __tablename__ = "detalle_ventas"
    __table_args__ = (
        Index('ix_detalle_ventas_venta_id', 'venta_id'),
        Index('ix_detalle_ventas_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    venta_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Numeric(12, 3), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=False)
    precio_unitario = Column(Numeric(12, 2), nullable=False)
    subtotal = Column(Numeric(12, 2), nullable=False)
    nota_adicional = Column(String(200), nullable=True)
    
    venta = relationship("Venta", back_populates="detalles")
    producto = relationship("Producto")


class OrdenEnEspera(Base):
    __tablename__ = "ordenes_en_espera"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=True)
    cliente_payload = Column(Text, nullable=True)
    items_payload = Column(Text, nullable=False)
    total = Column(Numeric(12, 2), nullable=False)
    descuento = Column(Numeric(12, 2), nullable=True)
    descuento_tipo = Column(String(10), default="bs")
    metodo_pago = Column(String(20), default="efectivo")
    creado_en = Column(DateTime, nullable=False, server_default=func.now())

    usuario = relationship("Usuario")
    sucursal = relationship("Sucursal")
