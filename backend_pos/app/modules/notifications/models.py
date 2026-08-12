from sqlalchemy import Column, String, Text, Boolean, DateTime, ForeignKey, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text
from app.core.database import Base


class Notificacion(Base):
    __tablename__ = "notificaciones"
    __table_args__ = (
        Index('ix_notificaciones_usuario_creado', 'usuario_id', 'creado_en'),
        Index('ix_notificaciones_no_leidas', 'usuario_id', 'leida'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    tipo = Column(String(50), nullable=False)
    titulo = Column(String(200), nullable=False)
    mensaje = Column(Text, nullable=True)
    referencia_tipo = Column(String(50), nullable=True)
    referencia_id = Column(UUID(as_uuid=True), nullable=True)
    leida = Column(Boolean, default=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
