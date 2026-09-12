from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, text

from app.core.database import Base


class Nota(Base):
    __tablename__ = "notas"
    __table_args__ = (
        Index("ix_notas_cuenta_actualizado", "cuenta_admin_id", "actualizado_en"),
        Index("ix_notas_cuenta_estado", "cuenta_admin_id", "estado"),
        Index("ix_notas_responsable_estado", "responsable_id", "estado"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id", ondelete="CASCADE"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    responsable_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    titulo = Column(String(160), nullable=False)
    contenido = Column(Text, nullable=False, default="")
    tipo = Column(String(20), nullable=False, default="informativa", server_default="informativa")
    estado = Column(String(20), nullable=False, default="pendiente", server_default="pendiente")
    prioridad = Column(String(20), nullable=False, default="media", server_default="media")
    categoria = Column(String(40), nullable=False, default="general", server_default="general")
    referencia_tipo = Column(String(20), nullable=True)
    referencia_id = Column(UUID(as_uuid=True), nullable=True)
    referencia_nombre = Column(String(200), nullable=True)
    monto = Column(Numeric(12, 2), nullable=True)
    monto_pagado = Column(Numeric(12, 2), nullable=True, default=0, server_default="0")
    moneda = Column(String(3), nullable=False, default="BOB", server_default="BOB")
    condicion_pago = Column(String(20), nullable=False, default="sin_pago", server_default="sin_pago")
    color = Column(String(20), nullable=False, default="azul", server_default="azul")
    es_compartida = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    esta_fijada = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    esta_archivada = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    fecha_limite = Column(DateTime(timezone=True), nullable=True)
    fecha_completada = Column(DateTime(timezone=True), nullable=True)
    completada_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    cuenta_admin = relationship("CuentaAdmin")
    usuario = relationship("Usuario", foreign_keys=[usuario_id])
    responsable = relationship("Usuario", foreign_keys=[responsable_id])
    usuario_completado = relationship("Usuario", foreign_keys=[completada_por])
    historial = relationship("NotaHistorial", back_populates="nota", cascade="all, delete-orphan", order_by="NotaHistorial.creado_en")


class NotaHistorial(Base):
    __tablename__ = "notas_historial"
    __table_args__ = (Index("ix_notas_historial_nota_creado", "nota_id", "creado_en"),)

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    nota_id = Column(UUID(as_uuid=True), ForeignKey("notas.id", ondelete="CASCADE"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    campo = Column(String(40), nullable=False)
    valor_anterior = Column(Text, nullable=True)
    valor_nuevo = Column(Text, nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    nota = relationship("Nota", back_populates="historial")
    usuario = relationship("Usuario")
