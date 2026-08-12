from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, text

from app.core.database import Base


class OrdenPreparado(Base):
    __tablename__ = "ordenes_preparados"
    __table_args__ = (
        Index("ix_ordenes_preparados_sucursal_numero", "sucursal_id", "numero_preparado", unique=True),
        Index("ix_ordenes_preparados_sucursal_estado", "sucursal_id", "estado"),
        Index("ix_ordenes_preparados_sucursal_creado", "sucursal_id", "creado_en"),
        Index("ix_ordenes_preparados_urgencia", "urgencia"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    numero_preparado = Column(Integer, nullable=False)
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("clientes.id"), nullable=True)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=True)
    categoria_id = Column(UUID(as_uuid=True), ForeignKey("categorias.id"), nullable=True)
    encargado_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    cliente_nombre = Column(String(150), nullable=False)
    cliente_telefono = Column(String(30), nullable=True)
    descripcion_preparado = Column(Text, nullable=False)
    codigo_color = Column(String(100), nullable=True)
    cantidad = Column(Numeric(12, 3), nullable=False, default=1)
    unidad = Column(String(20), nullable=False, default="unidad")
    estado = Column(String(24), nullable=False, default="pendiente")
    urgencia = Column(String(20), nullable=False, default="normal")
    total = Column(Numeric(12, 2), nullable=False, default=0)
    monto_a_cuenta = Column(Numeric(12, 2), nullable=False, default=0)
    saldo = Column(Numeric(12, 2), nullable=False, default=0)
    pagado = Column(Boolean, nullable=False, default=False)
    cobrado = Column(Boolean, nullable=False, default=False)
    metodo_pago_adelanto = Column(String(20), nullable=True)
    hora_recogida_estimada = Column(DateTime(timezone=True), nullable=True)
    nota = Column(Text, nullable=True)
    creado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    preparado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    venta_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    preparado_en = Column(DateTime(timezone=True), nullable=True)
    listo_en = Column(DateTime(timezone=True), nullable=True)
    recogido_en = Column(DateTime(timezone=True), nullable=True)
    cobrado_en = Column(DateTime(timezone=True), nullable=True)
    anulado_en = Column(DateTime(timezone=True), nullable=True)
    anulado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    motivo_anulacion = Column(String(500), nullable=True)

    sucursal = relationship("Sucursal", foreign_keys=[sucursal_id])
    cliente = relationship("Cliente", foreign_keys=[cliente_id])
    producto = relationship("Producto", foreign_keys=[producto_id])
    categoria = relationship("Categoria", foreign_keys=[categoria_id])
    encargado = relationship("Usuario", foreign_keys=[encargado_id])
    creador = relationship("Usuario", foreign_keys=[creado_por])
    preparador = relationship("Usuario", foreign_keys=[preparado_por])
    anulador = relationship("Usuario", foreign_keys=[anulado_por])


class AnticipoPreparado(Base):
    __tablename__ = "anticipos_preparados"
    __table_args__ = (
        Index("ix_anticipos_preparados_cliente_sucursal", "cliente_id", "sucursal_id"),
        Index("ix_anticipos_preparados_orden_id", "orden_preparado_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("clientes.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    orden_preparado_id = Column(UUID(as_uuid=True), ForeignKey("ordenes_preparados.id"), nullable=True)
    sesion_caja_id = Column(UUID(as_uuid=True), ForeignKey("sesiones_caja.id"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    monto_original = Column(Numeric(12, 2), nullable=False)
    monto_disponible = Column(Numeric(12, 2), nullable=False)
    metodo_pago = Column(String(20), nullable=False, default="efectivo")
    estado = Column(String(20), nullable=False, default="disponible")
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    cliente = relationship("Cliente", foreign_keys=[cliente_id])
    orden = relationship("OrdenPreparado", foreign_keys=[orden_preparado_id])


class AplicacionAnticipoPreparado(Base):
    __tablename__ = "aplicaciones_anticipos_preparados"
    __table_args__ = (
        Index("ix_aplicaciones_anticipos_venta_id", "venta_id"),
        Index("ix_aplicaciones_anticipos_anticipo_id", "anticipo_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    anticipo_id = Column(UUID(as_uuid=True), ForeignKey("anticipos_preparados.id"), nullable=False)
    venta_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), nullable=False)
    orden_preparado_id = Column(UUID(as_uuid=True), ForeignKey("ordenes_preparados.id"), nullable=True)
    monto_aplicado = Column(Numeric(12, 2), nullable=False)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    anticipo = relationship("AnticipoPreparado", foreign_keys=[anticipo_id])
