from sqlalchemy import Column, String, Text, DateTime, ForeignKey, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text

from app.core.database import Base


class Solicitud(Base):
    __tablename__ = "solicitudes"
    __table_args__ = (
        Index("ix_solicitudes_estado", "estado"),
        Index("ix_solicitudes_sucursal_estado", "sucursal_id", "estado"),
        Index("ix_solicitudes_solicitante", "solicitante_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    tipo = Column(String(50), nullable=False)
    modulo = Column(String(50), nullable=True)
    titulo = Column(String(160), nullable=False)
    descripcion = Column(Text, nullable=False)
    prioridad = Column(String(20), nullable=False, default="normal")
    estado = Column(String(20), nullable=False, default="pendiente")
    referencia_id = Column(String(80), nullable=True)
    referencia_label = Column(String(160), nullable=True)
    respuesta = Column(Text, nullable=True)
    solicitante_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=True)
    resuelto_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    resuelto_en = Column(DateTime(timezone=True), nullable=True)
