from sqlalchemy import Column, String, Text, DateTime, Numeric, ForeignKey, UniqueConstraint, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text
from sqlalchemy.orm import relationship
from app.core.database import Base


class TransferenciaInteradmin(Base):
    __tablename__ = "transferencias_interadmin"
    __table_args__ = (
        Index("ix_transferencia_interadmin_cuenta_origen", "cuenta_origen_id"),
        Index("ix_transferencia_interadmin_cuenta_destino", "cuenta_destino_id"),
        Index("ix_transferencia_interadmin_estado", "estado"),
        Index("ix_transferencia_interadmin_almacen_origen", "almacen_origen_id"),
        Index("ix_transferencia_interadmin_creado_en", "creado_en"),
        Index("ix_transferencia_interadmin_numero", "numero", unique=True),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    numero = Column(String(20), nullable=True)
    cuenta_origen_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    cuenta_destino_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    almacen_origen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    estado = Column(String(20), nullable=False, default="borrador")
    creado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    observacion = Column(Text, nullable=True)
    motivo_rechazo = Column(Text, nullable=True)
    enviado_en = Column(DateTime(timezone=True), nullable=True)
    aceptado_en = Column(DateTime(timezone=True), nullable=True)
    rechazado_en = Column(DateTime(timezone=True), nullable=True)
    cancelado_en = Column(DateTime(timezone=True), nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    cuenta_origen = relationship("CuentaAdmin", foreign_keys=[cuenta_origen_id])
    cuenta_destino = relationship("CuentaAdmin", foreign_keys=[cuenta_destino_id])
    almacen_origen = relationship("Almacen")
    creador = relationship("Usuario")
    items = relationship("TransferenciaInteradminItem", back_populates="transferencia", cascade="all, delete-orphan")


class TransferenciaInteradminItem(Base):
    __tablename__ = "transferencia_interadmin_items"
    __table_args__ = (
        Index("ix_transferencia_interadmin_items_transferencia", "transferencia_id"),
        Index("ix_transferencia_interadmin_items_producto_origen", "producto_origen_id"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    transferencia_id = Column(UUID(as_uuid=True), ForeignKey("transferencias_interadmin.id"), nullable=False)
    producto_origen_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    producto_destino_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=True)
    presentacion_origen_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id"), nullable=True)
    cantidad_presentacion = Column(Numeric(18, 6), nullable=True)
    factor_unidad_base_snapshot = Column(Numeric(18, 6), nullable=True)
    cantidad_base = Column(Numeric(18, 6), nullable=False)
    costo_transferencia_presentacion = Column(Numeric(12, 2), nullable=True)
    costo_transferencia_base = Column(Numeric(12, 2), nullable=False)
    producto_origen_nombre_snapshot = Column(String(200), nullable=True)
    producto_origen_codigo_snapshot = Column(String(50), nullable=True)
    presentacion_origen_nombre_snapshot = Column(String(100), nullable=True)
    almacen_destino_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    transferencia = relationship("TransferenciaInteradmin", back_populates="items")
    producto_origen = relationship("Producto", foreign_keys=[producto_origen_id])
    producto_destino = relationship("Producto", foreign_keys=[producto_destino_id])
    presentacion_origen = relationship("ProductoPresentacion")
    reservas = relationship("TransferenciaInteradminLoteOrigen", back_populates="item", cascade="all, delete-orphan")


class TransferenciaInteradminLoteOrigen(Base):
    __tablename__ = "transferencia_interadmin_lotes_origen"
    __table_args__ = (
        Index("ix_transferencia_interadmin_lotes_item", "item_id"),
        Index("ix_transferencia_interadmin_lotes_lote_item", "lote_item_origen_id"),
        Index("ix_transferencia_interadmin_lotes_estado", "estado"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    item_id = Column(UUID(as_uuid=True), ForeignKey("transferencia_interadmin_items.id"), nullable=False)
    lote_item_origen_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=False)
    cantidad_reservada = Column(Numeric(18, 6), nullable=False)
    costo_origen_snapshot = Column(Numeric(12, 2), nullable=False)
    estado = Column(String(20), nullable=False, default="reservada")
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    item = relationship("TransferenciaInteradminItem", back_populates="reservas")
    lote_item_origen = relationship("LoteItem")


class ProductoEquivalencia(Base):
    __tablename__ = "producto_equivalencias"
    __table_args__ = (
        UniqueConstraint("cuenta_origen_id", "producto_origen_id", "cuenta_destino_id", "producto_destino_id", name="uq_producto_equivalencias"),
        Index("ix_producto_equivalencias_origen", "cuenta_origen_id", "producto_origen_id"),
        Index("ix_producto_equivalencias_destino", "cuenta_destino_id", "producto_destino_id"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_origen_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    producto_origen_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cuenta_destino_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    producto_destino_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    creado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    cuenta_origen = relationship("CuentaAdmin", foreign_keys=[cuenta_origen_id])
    cuenta_destino = relationship("CuentaAdmin", foreign_keys=[cuenta_destino_id])
    producto_origen = relationship("Producto", foreign_keys=[producto_origen_id])
    producto_destino = relationship("Producto", foreign_keys=[producto_destino_id])
    creador = relationship("Usuario")
