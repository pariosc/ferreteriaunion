from sqlalchemy import Column, DateTime, String, Text
from sqlalchemy.sql import func, text
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base


class ConfiguracionSistema(Base):
    __tablename__ = "configuracion_sistema"

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    clave = Column(String(100), unique=True, nullable=False)
    valor = Column(Text, nullable=True)
    descripcion = Column(String(250), nullable=True)
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
