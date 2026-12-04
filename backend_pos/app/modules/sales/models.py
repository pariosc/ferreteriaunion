from sqlalchemy import Column, String, DateTime, Numeric, ForeignKey, Integer, Sequence, Boolean, Text, Index
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func, text
from sqlalchemy.orm import relationship
from decimal import Decimal
from app.core.database import Base
from app.modules.auth.models import Usuario
from app.modules.inventory.models import Almacen, Producto, ProductoPresentacion, Sucursal, LoteItem

venta_numero_seq = Sequence('venta_numero_seq')
devolucion_numero_seq = Sequence('devolucion_numero_seq')

class Cliente(Base):
    __tablename__ = "clientes"
    __table_args__ = (
        Index('ix_clientes_cuenta_admin_id', 'cuenta_admin_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    nombre_completo = Column(String(150), nullable=False)
    nit = Column(String(20))
    telefono = Column(String(20))
    esta_activo = Column(Boolean, default=True)
    cuenta_admin = relationship("CuentaAdmin")

class SesionCaja(Base):
    __tablename__ = "sesiones_caja"
    __table_args__ = (
        Index('ix_sesiones_caja_sucursal_estado', 'sucursal_id', 'estado'),
        Index('ix_sesiones_caja_usuario_estado', 'usuario_id', 'estado'),
        Index('ix_sesiones_caja_apertura_en', 'apertura_en'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    apertura_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    cierre_en = Column(DateTime(timezone=True))
    monto_apertura = Column(Numeric(12, 2), nullable=False, default=0)
    monto_real = Column(Numeric(12, 2))
    estado = Column(String(20), default="abierta")
    nota_cierre = Column(String(500))

    usuario = relationship("Usuario", foreign_keys=[usuario_id])
    sucursal = relationship("Sucursal", foreign_keys=[sucursal_id])
    movimientos = relationship("MovimientoCaja", back_populates="sesion")
    ventas = relationship("Venta", back_populates="sesion_caja")
    arqueo = relationship("ArqueoCaja", back_populates="sesion", uselist=False)


class ArqueoCaja(Base):
    __tablename__ = "arqueos_caja"
    __table_args__ = (
        Index('ix_arqueos_caja_cuenta_admin_id', 'cuenta_admin_id'),
        Index('ix_arqueos_caja_sucursal_id', 'sucursal_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    sesion_caja_id = Column(UUID(as_uuid=True), ForeignKey("sesiones_caja.id", ondelete="CASCADE"), nullable=False, unique=True)
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    desglose = Column(JSONB, nullable=False)
    total_billetes = Column(Numeric(12, 2), nullable=False)
    total_monedas = Column(Numeric(12, 2), nullable=False)
    total_contado = Column(Numeric(12, 2), nullable=False)
    efectivo_esperado_snapshot = Column(Numeric(12, 2), nullable=False)
    diferencia = Column(Numeric(12, 2), nullable=False)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    sesion = relationship("SesionCaja", back_populates="arqueo")
    usuario = relationship("Usuario")

class MovimientoCaja(Base):
    __tablename__ = "movimientos_caja"
    __table_args__ = (
        Index('ix_movimientos_caja_sesion_id', 'sesion_caja_id'),
        Index('ix_movimientos_caja_created_at', 'created_at'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    sesion_caja_id = Column(UUID(as_uuid=True), ForeignKey("sesiones_caja.id"), nullable=False)
    tipo = Column(String(20), nullable=False)  # 'ingreso' o 'egreso'
    monto = Column(Numeric(12, 2), nullable=False)
    concepto = Column(String(200), nullable=False)
    comprobante = Column(String(100))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    sesion = relationship("SesionCaja", back_populates="movimientos")
    usuario = relationship("Usuario")

    auditorias = relationship("MovimientoCajaAuditoria", back_populates="movimiento", order_by="MovimientoCajaAuditoria.creado_en.asc()")


class MovimientoCajaAuditoria(Base):
    __tablename__ = "movimientos_caja_auditoria"
    __table_args__ = (
        Index("ix_movimientos_caja_auditoria_movimiento_id", "movimiento_caja_id"),
        Index("ix_movimientos_caja_auditoria_creado_en", "creado_en"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    movimiento_caja_id = Column(UUID(as_uuid=True), ForeignKey("movimientos_caja.id", ondelete="RESTRICT"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="RESTRICT"), nullable=False)
    motivo = Column(String(500), nullable=False)
    valores_anteriores = Column(JSONB, nullable=False)
    valores_nuevos = Column(JSONB, nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    movimiento = relationship("MovimientoCaja", back_populates="auditorias")
    usuario = relationship("Usuario")

class Venta(Base):
    __tablename__ = "ventas"
    __table_args__ = (
        Index('ix_ventas_sucursal_creado_en', 'sucursal_id', 'creado_en'),
        Index('ix_ventas_almacen_creado_en', 'almacen_id', 'creado_en'),
        Index('ix_ventas_cliente_id', 'cliente_id'),
        Index('ix_ventas_cobrado_por_creado_en', 'cobrado_por_id', 'creado_en'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    numero_nota = Column(Integer, Sequence('venta_numero_seq'), unique=True, nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    cobrado_por_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("clientes.id"))
    sesion_caja_id = Column(UUID(as_uuid=True), ForeignKey("sesiones_caja.id"))
    total_bruto = Column(Numeric(12, 2), nullable=True)
    total = Column(Numeric(12, 2), nullable=False)
    descuento = Column(Numeric(12, 2), default=Decimal("0"))
    descuento_tipo = Column(String(10), default="bs")
    metodo_pago = Column(String(20), default="efectivo")
    anulada = Column(Boolean, default=False)
    anulada_en = Column(DateTime(timezone=True), nullable=True)
    anulada_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    anulada_motivo = Column(String(500), nullable=True)
    venta_original_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), nullable=True)
    credito_intercambio_aplicado = Column(Numeric(12, 2), default=Decimal("0"))
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    cliente = relationship("Cliente", foreign_keys=[cliente_id])
    usuario = relationship("Usuario", foreign_keys=[usuario_id])
    cobrado_por = relationship("Usuario", foreign_keys=[cobrado_por_id])
    anulador = relationship("Usuario", foreign_keys=[anulada_por])
    almacen = relationship("Almacen", foreign_keys=[almacen_id])
    sucursal = relationship("Sucursal", foreign_keys=[sucursal_id])
    detalles = relationship("DetalleVenta", back_populates="venta")
    sesion_caja = relationship("SesionCaja", back_populates="ventas")
    venta_original = relationship("Venta", remote_side=[id], foreign_keys=[venta_original_id])
    pagos = relationship("PagoVenta", back_populates="venta", cascade="all, delete-orphan")
    reversion = relationship("VentaReversion", back_populates="venta", uselist=False, foreign_keys="VentaReversion.venta_id")


class PagoVenta(Base):
    __tablename__ = "pagos_venta"
    __table_args__ = (
        Index('ix_pagos_venta_venta_id', 'venta_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    venta_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id", ondelete="CASCADE"), nullable=False)
    metodo_pago = Column(String(20), nullable=False)
    monto = Column(Numeric(12, 2), nullable=False)
    monto_recibido = Column(Numeric(12, 2), nullable=True)
    referencia = Column(String(100), nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    venta = relationship("Venta", back_populates="pagos")

class DetalleVenta(Base):
    __tablename__ = "detalle_ventas"
    __table_args__ = (
        Index('ix_detalle_ventas_venta_id', 'venta_id'),
        Index('ix_detalle_ventas_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    venta_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    presentacion_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id"), nullable=True)
    cantidad = Column(Numeric(18, 6), nullable=False)
    cantidad_presentacion = Column(Numeric(18, 6), nullable=True)
    cantidad_base = Column(Numeric(18, 6), nullable=True)
    factor_unidad_base_snapshot = Column(Numeric(18, 6), nullable=True)
    unidad_base_snapshot = Column(String(20), nullable=True)
    presentacion_nombre_snapshot = Column(String(100), nullable=True)
    producto_nombre_snapshot = Column(String(200), nullable=True)
    producto_codigo_snapshot = Column(String(50), nullable=True)
    cantidad_devuelta = Column(Numeric(18, 6), default=Decimal("0"), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=False)
    precio_unitario = Column(Numeric(12, 2), nullable=False)
    subtotal = Column(Numeric(12, 2), nullable=False)
    nota_adicional = Column(String(200), nullable=True)
    es_componente_auto = Column(Boolean, default=False)
    producto_principal_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=True)
    
    venta = relationship("Venta", back_populates="detalles")
    producto = relationship("Producto", foreign_keys=[producto_id])
    presentacion = relationship("ProductoPresentacion", foreign_keys=[presentacion_id])
    producto_principal = relationship("Producto", foreign_keys=[producto_principal_id])
    lotes_consumidos = relationship("DetalleVentaLote", back_populates="detalle_venta")


class DetalleVentaLote(Base):
    __tablename__ = "detalle_venta_lotes"
    __table_args__ = (
        Index('ix_detalle_venta_lotes_detalle_id', 'detalle_venta_id'),
        Index('ix_detalle_venta_lotes_lote_item_id', 'lote_item_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    detalle_venta_id = Column(UUID(as_uuid=True), ForeignKey("detalle_ventas.id"), nullable=False)
    lote_item_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=False)
    cantidad = Column(Numeric(18, 6), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=False)

    detalle_venta = relationship("DetalleVenta", back_populates="lotes_consumidos")
    lote_item = relationship("LoteItem")


class Devolucion(Base):
    __tablename__ = "devoluciones"
    __table_args__ = (
        Index('ix_devoluciones_sucursal_creado_en', 'sucursal_id', 'creado_en'),
        Index('ix_devoluciones_venta_id', 'venta_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    numero_nota = Column(Integer, Sequence('devolucion_numero_seq'), unique=True, nullable=False)
    venta_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    total = Column(Numeric(12, 2), nullable=False)
    motivo = Column(String(500), nullable=False)
    tipo_reembolso = Column(String(20), default="efectivo")
    anulada = Column(Boolean, default=False)
    anulada_en = Column(DateTime(timezone=True), nullable=True)
    anulada_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    anulada_motivo = Column(String(500), nullable=True)
    venta_intercambio_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    venta = relationship("Venta", foreign_keys=[venta_id])
    usuario = relationship("Usuario", foreign_keys=[usuario_id])
    anulador = relationship("Usuario", foreign_keys=[anulada_por])
    sucursal = relationship("Sucursal", foreign_keys=[sucursal_id])
    venta_intercambio = relationship("Venta", foreign_keys=[venta_intercambio_id])
    detalles = relationship("DetalleDevolucion", back_populates="devolucion")
    lotes = relationship("DevolucionLote", back_populates="devolucion", cascade="all, delete-orphan")
    pagos = relationship("DevolucionPago", back_populates="devolucion", cascade="all, delete-orphan")


class DevolucionPago(Base):
    __tablename__ = "devolucion_pagos"
    __table_args__ = (
        Index('ix_devolucion_pagos_devolucion_id', 'devolucion_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    devolucion_id = Column(UUID(as_uuid=True), ForeignKey("devoluciones.id", ondelete="CASCADE"), nullable=False)
    metodo_pago = Column(String(20), nullable=False)
    monto = Column(Numeric(12, 2), nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    devolucion = relationship("Devolucion", back_populates="pagos")


class DetalleDevolucion(Base):
    __tablename__ = "detalle_devoluciones"
    __table_args__ = (
        Index('ix_detalle_devoluciones_devolucion_id', 'devolucion_id'),
        Index('ix_detalle_devoluciones_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    devolucion_id = Column(UUID(as_uuid=True), ForeignKey("devoluciones.id"), nullable=False)
    detalle_venta_id = Column(UUID(as_uuid=True), ForeignKey("detalle_ventas.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Numeric(18, 6), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=False)
    precio_unitario = Column(Numeric(12, 2), nullable=False)
    subtotal = Column(Numeric(12, 2), nullable=False)
    condicion = Column(String(20), nullable=False, default="bueno")

    devolucion = relationship("Devolucion", back_populates="detalles")
    producto = relationship("Producto", foreign_keys=[producto_id])
    detalle_venta = relationship("DetalleVenta", foreign_keys=[detalle_venta_id])
    lotes_devueltos = relationship("DevolucionLote", back_populates="detalle_devolucion")


class DevolucionLote(Base):
    """Trazabilidad FIFO de qué LoteItem y cuánto se devolvió en cada devolución."""
    __tablename__ = "devolucion_lotes"
    __table_args__ = (
        Index('ix_devolucion_lotes_devolucion_id', 'devolucion_id'),
        Index('ix_devolucion_lotes_lote_item_id', 'lote_item_id'),
        Index('ix_devolucion_lotes_detalle_venta_id', 'detalle_venta_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    devolucion_id = Column(UUID(as_uuid=True), ForeignKey("devoluciones.id"), nullable=False)
    detalle_devolucion_id = Column(UUID(as_uuid=True), ForeignKey("detalle_devoluciones.id"), nullable=False)
    detalle_venta_id = Column(UUID(as_uuid=True), ForeignKey("detalle_ventas.id"), nullable=False)
    lote_item_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=False)
    cantidad = Column(Numeric(18, 6), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    devolucion = relationship("Devolucion", back_populates="lotes")
    detalle_devolucion = relationship("DetalleDevolucion", back_populates="lotes_devueltos")
    lote_item = relationship("LoteItem")


class VentaReversion(Base):
    """Operación compensatoria de reversión de una venta confirmada.

    La venta original queda intacta como histórico. La reversión registra la
    restauración exacta de stock, lotes FIFO, efecto de caja y el vínculo a la
    venta corregida si el tipo es 'correccion'.
    """
    __tablename__ = "venta_reversiones"
    __table_args__ = (
        Index('ix_venta_reversiones_venta_id', 'venta_id', unique=True),
        Index('ix_venta_reversiones_creado_en', 'creado_en'),
        Index('ix_venta_reversiones_usuario_id', 'usuario_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    venta_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), nullable=False)
    tipo = Column(String(20), nullable=False)  # 'anulacion' | 'correccion'
    estado = Column(String(20), nullable=False, default="completada")
    motivo = Column(String(500), nullable=False)
    observacion = Column(Text, nullable=True)
    numero_operacion = Column(String(20), nullable=True)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    solicitud_id = Column(UUID(as_uuid=True), ForeignKey("solicitudes.id"), nullable=True)
    venta_corregida_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completado_en = Column(DateTime(timezone=True), nullable=True)

    venta = relationship("Venta", back_populates="reversion", foreign_keys=[venta_id])
    usuario = relationship("Usuario", foreign_keys=[usuario_id])
    venta_corregida = relationship("Venta", foreign_keys=[venta_corregida_id])
    lotes_restaurados = relationship("VentaReversionLote", back_populates="reversion", cascade="all, delete-orphan")


class VentaReversionLote(Base):
    """Trazabilidad exacta de la restauración FIFO por LoteItem en una reversión."""
    __tablename__ = "venta_reversion_lotes"
    __table_args__ = (
        Index('ix_venta_reversion_lotes_reversion_id', 'reversion_id'),
        Index('ix_venta_reversion_lotes_lote_item_id', 'lote_item_id'),
        Index('ix_venta_reversion_lotes_detalle_id', 'detalle_venta_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    reversion_id = Column(UUID(as_uuid=True), ForeignKey("venta_reversiones.id"), nullable=False)
    detalle_venta_id = Column(UUID(as_uuid=True), ForeignKey("detalle_ventas.id"), nullable=False)
    lote_item_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=False)
    cantidad = Column(Numeric(18, 6), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    reversion = relationship("VentaReversion", back_populates="lotes_restaurados")
    lote_item = relationship("LoteItem")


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
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    usuario = relationship("Usuario")
    sucursal = relationship("Sucursal")


class PosSession(Base):
    __tablename__ = "pos_sessions"
    __table_args__ = (
        Index('ix_pos_sessions_usuario_scope_estado', 'usuario_id', 'sucursal_id', 'almacen_id', 'estado'),
        Index('ix_pos_sessions_sucursal_estado_enviado', 'sucursal_id', 'estado', 'enviado_caja_en'),
        Index('ix_pos_sessions_usuario_estado_enviado', 'usuario_id', 'estado', 'enviado_caja_en'),
        Index('ix_pos_sessions_expira_estado', 'expira_en', 'estado'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("clientes.id"), nullable=True)
    metodo_pago = Column(String(20), default="efectivo")
    descuento = Column(Numeric(12, 2), nullable=True)
    descuento_tipo = Column(String(10), default="bs")
    estado = Column(String(20), default="abierta", nullable=False)
    version = Column(Integer, default=1, nullable=False)
    codigo_cobro = Column(String(12), unique=True, nullable=True)
    enviado_caja_en = Column(DateTime(timezone=True), nullable=True)
    expira_en = Column(DateTime(timezone=True), nullable=True)
    tomado_por_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    tomado_en = Column(DateTime(timezone=True), nullable=True)
    tomado_hasta = Column(DateTime(timezone=True), nullable=True)
    rechazado_por_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    rechazado_en = Column(DateTime(timezone=True), nullable=True)
    motivo_rechazo = Column(String(500), nullable=True)
    venta_id = Column(UUID(as_uuid=True), ForeignKey("ventas.id"), unique=True, nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    usuario = relationship("Usuario", foreign_keys=[usuario_id])
    sucursal = relationship("Sucursal")
    almacen = relationship("Almacen")
    cliente = relationship("Cliente")
    items = relationship("PosSessionItem", back_populates="session", cascade="all, delete-orphan")
    reservas = relationship("PosSessionReserva", back_populates="session", cascade="all, delete-orphan")
    tomado_por = relationship("Usuario", foreign_keys=[tomado_por_id])
    rechazado_por = relationship("Usuario", foreign_keys=[rechazado_por_id])
    venta = relationship("Venta", foreign_keys=[venta_id])


class PosSessionItem(Base):
    __tablename__ = "pos_session_items"
    __table_args__ = (
        Index('ix_pos_session_items_session_id', 'session_id'),
        Index('ix_pos_session_items_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    session_id = Column(UUID(as_uuid=True), ForeignKey("pos_sessions.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    presentacion_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id"), nullable=True)
    cantidad = Column(Numeric(18, 6), nullable=False)
    cantidad_base = Column(Numeric(18, 6), nullable=True)
    factor_unidad_base_snapshot = Column(Numeric(18, 6), nullable=True)
    presentacion_nombre_snapshot = Column(String(100), nullable=True)
    costo_unitario = Column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    precio_unitario = Column(Numeric(12, 2), nullable=False)
    subtotal = Column(Numeric(12, 2), nullable=False)
    nota_adicional = Column(String(200), nullable=True)
    codigo_manual = Column(String(100), nullable=True)
    cantidad_libre_litros = Column(Boolean, default=False)
    es_componente_auto = Column(Boolean, default=False)
    producto_principal_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=True)
    componente_desemparejado = Column(Boolean, default=False)
    line_id = Column(String(80), nullable=True)
    ubicacion_id = Column(UUID(as_uuid=True), ForeignKey("ubicaciones.id"), nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    session = relationship("PosSession", back_populates="items")
    producto = relationship("Producto", foreign_keys=[producto_id])
    presentacion = relationship("ProductoPresentacion", foreign_keys=[presentacion_id])
    producto_principal = relationship("Producto", foreign_keys=[producto_principal_id])
    reservas = relationship("PosSessionReserva", back_populates="session_item", cascade="all, delete-orphan")


class PosSessionReserva(Base):
    __tablename__ = "pos_session_reservas"
    __table_args__ = (
        Index('ix_pos_reserva_lote_estado', 'lote_item_id', 'estado'),
        Index('ix_pos_reserva_session_estado', 'session_id', 'estado'),
        Index('ix_pos_reserva_expira_estado', 'expira_en', 'estado'),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    session_id = Column(UUID(as_uuid=True), ForeignKey("pos_sessions.id", ondelete="CASCADE"), nullable=False)
    session_item_id = Column(UUID(as_uuid=True), ForeignKey("pos_session_items.id", ondelete="CASCADE"), nullable=False)
    lote_item_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id", ondelete="RESTRICT"), nullable=False)
    cantidad_reservada = Column(Numeric(18, 6), nullable=False)
    cantidad_consumida = Column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    costo_unitario_snapshot = Column(Numeric(12, 2), nullable=False)
    estado = Column(String(20), nullable=False, default="reservada")
    expira_en = Column(DateTime(timezone=True), nullable=False)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    session = relationship("PosSession", back_populates="reservas")
    session_item = relationship("PosSessionItem", back_populates="reservas")
    lote_item = relationship("LoteItem")
