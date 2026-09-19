from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, text

from app.core.database import Base


class ScannerSession(Base):
    __tablename__ = "scanner_sessions"
    __table_args__ = (
        Index("ix_scanner_sessions_pairing_code", "pairing_code", unique=True),
        Index("ix_scanner_sessions_pos_user_active", "pos_user_id", "esta_activa"),
        Index("ix_scanner_sessions_cuenta_sucursal", "cuenta_admin_id", "sucursal_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    pairing_code = Column(String(8), nullable=False)
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id", ondelete="CASCADE"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id", ondelete="CASCADE"), nullable=False)
    pos_user_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False)
    scanner_user_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    esta_activa = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    expira_en = Column(DateTime(timezone=True), nullable=False)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    eventos = relationship("ScannerEvent", back_populates="sesion", cascade="all, delete-orphan")


class ScannerEvent(Base):
    __tablename__ = "scanner_events"
    __table_args__ = (
        Index("ix_scanner_events_session_created", "session_id", "creado_en"),
        Index("ix_scanner_events_pending", "session_id", "confirmado_en"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    session_id = Column(UUID(as_uuid=True), ForeignKey("scanner_sessions.id", ondelete="CASCADE"), nullable=False)
    barcode = Column(String(50), nullable=False)
    formato = Column(String(30), nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    confirmado_en = Column(DateTime(timezone=True), nullable=True)

    sesion = relationship("ScannerSession", back_populates="eventos")
