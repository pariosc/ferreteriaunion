from decimal import Decimal

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, text

from app.core.database import Base


class DeliveryProforma(Base):
    __tablename__ = "delivery_proformas"
    __table_args__ = (
        UniqueConstraint("offline_id", name="uq_delivery_proformas_offline_id"),
        Index("ix_delivery_proformas_usuario_estado", "usuario_id", "estado"),
        Index("ix_delivery_proformas_sucursal_estado", "sucursal_id", "estado"),
        Index("ix_delivery_proformas_asignado_estado", "delivery_asignado_id", "estado_delivery"),
        Index("ix_delivery_proformas_creado_en", "creado_en"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    offline_id = Column(String(80), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    nombre_referencial = Column(String(180), nullable=False)
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("clientes.id"), nullable=True)
    cliente_nombre = Column(String(180), nullable=True)
    cliente_telefono = Column(String(30), nullable=True)
    total_bruto = Column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    descuento = Column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    descuento_tipo = Column(String(10), default="bs")
    total = Column(Numeric(12, 2), nullable=False)
    metodo_pago = Column(String(20), default="efectivo")
    estado = Column(String(20), nullable=False, default="sincronizada")
    latitud = Column(Numeric(10, 7), nullable=True)
    longitud = Column(Numeric(10, 7), nullable=True)
    accuracy = Column(Numeric(10, 2), nullable=True)
    ubicacion_registrada_en = Column(DateTime(timezone=True), nullable=True)
    nota_ubicacion = Column(String(250), nullable=True)
    delivery_asignado_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    fecha_entrega = Column(DateTime(timezone=True), nullable=True)
    prioridad = Column(String(20), nullable=False, default="normal")
    direccion_referencia = Column(String(250), nullable=True)
    lugar_nombre = Column(String(180), nullable=True)
    estado_delivery = Column(String(30), nullable=False, default="pendiente")
    monto_a_cobrar = Column(Numeric(12, 2), nullable=True)
    monto_cobrado = Column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    resultado_visita = Column(String(40), nullable=True)
    nota_delivery = Column(String(300), nullable=True)
    entregado_en = Column(DateTime(timezone=True), nullable=True)
    cobrado_en = Column(DateTime(timezone=True), nullable=True)
    venta_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), nullable=True)
    convertido_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    convertido_en = Column(DateTime(timezone=True), nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    sincronizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    usuario = relationship("Usuario", foreign_keys=[usuario_id])
    delivery_asignado = relationship("Usuario", foreign_keys=[delivery_asignado_id])
    convertidor = relationship("Usuario", foreign_keys=[convertido_por])
    sucursal = relationship("Sucursal")
    almacen = relationship("Almacen")
    cliente = relationship("Cliente")
    venta = relationship("Venta")
    detalles = relationship("DeliveryProformaDetalle", back_populates="proforma", cascade="all, delete-orphan")


class DeliveryProformaDetalle(Base):
    __tablename__ = "delivery_proforma_detalles"
    __table_args__ = (
        Index("ix_delivery_proforma_detalles_proforma_id", "proforma_id"),
        Index("ix_delivery_proforma_detalles_producto_id", "producto_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    proforma_id = Column(UUID(as_uuid=True), ForeignKey("delivery_proformas.id", ondelete="CASCADE"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Numeric(12, 3), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    precio_unitario = Column(Numeric(12, 2), nullable=False)
    subtotal = Column(Numeric(12, 2), nullable=False)
    nota_adicional = Column(String(200), nullable=True)
    es_componente_auto = Column(Boolean, default=False)
    producto_principal_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=True)
    componente_desemparejado = Column(Boolean, default=False)

    proforma = relationship("DeliveryProforma", back_populates="detalles")
    producto = relationship("Producto", foreign_keys=[producto_id])
    producto_principal = relationship("Producto", foreign_keys=[producto_principal_id])


class DeliveryUbicacionRegistro(Base):
    __tablename__ = "delivery_ubicaciones"
    __table_args__ = (
        UniqueConstraint("offline_id", name="uq_delivery_ubicaciones_offline_id"),
        Index("ix_delivery_ubicaciones_usuario_registrada", "usuario_id", "registrada_en"),
        Index("ix_delivery_ubicaciones_sucursal_registrada", "sucursal_id", "registrada_en"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    offline_id = Column(String(80), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    latitud = Column(Numeric(10, 7), nullable=False)
    longitud = Column(Numeric(10, 7), nullable=False)
    accuracy = Column(Numeric(10, 2), nullable=True)
    registrada_en = Column(DateTime(timezone=True), nullable=False)
    lugar_nombre = Column(String(180), nullable=True)
    tipo_visita = Column(String(40), nullable=True)
    resultado = Column(String(40), nullable=True)
    nota = Column(String(250), nullable=True)
    sincronizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    usuario = relationship("Usuario")
    sucursal = relationship("Sucursal")
