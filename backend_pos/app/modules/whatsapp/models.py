from sqlalchemy import Column, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text

from app.core.database import Base


class MensajeWhatsApp(Base):
    __tablename__ = "mensajes_whatsapp"
    __table_args__ = (
        Index("ix_mensajes_whatsapp_orden_tipo", "orden_preparado_id", "tipo"),
        Index("ix_mensajes_whatsapp_cliente_creado", "cliente_id", "creado_en"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("clientes.id"), nullable=True)
    orden_preparado_id = Column(UUID(as_uuid=True), ForeignKey("ordenes_preparados.id"), nullable=False)
    telefono = Column(String(30), nullable=True)
    tipo = Column(String(40), nullable=False)
    mensaje_preview = Column(Text, nullable=True)
    estado = Column(String(20), nullable=False, default="pendiente")
    provider_message_id = Column(String(120), nullable=True)
    error = Column(Text, nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    enviado_en = Column(DateTime(timezone=True), nullable=True)
