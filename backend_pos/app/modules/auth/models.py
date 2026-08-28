from sqlalchemy import Column, String, Text, Boolean, DateTime, ForeignKey, Table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.modules.inventory.models import Sucursal

rol_permisos = Table(
    'rol_permisos',
    Base.metadata,
    Column('rol_id', UUID(as_uuid=True), ForeignKey('roles.id', ondelete="CASCADE"), primary_key=True),
    Column('permiso_id', UUID(as_uuid=True), ForeignKey('permisos.id', ondelete="CASCADE"), primary_key=True)
)

class Permiso(Base):
    __tablename__ = "permisos"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    codigo = Column(String(50), unique=True, nullable=False)
    nombre = Column(String(100), nullable=False)
    descripcion = Column(Text)

class Rol(Base):
    __tablename__ = "roles"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    nombre = Column(String(50), unique=True, nullable=False)
    descripcion = Column(Text)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    
    permisos = relationship("Permiso", secondary=rol_permisos)
    usuarios = relationship("Usuario", back_populates="rol")

class CuentaAdmin(Base):
    __tablename__ = "cuentas_admin"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    nombre = Column(String(150), nullable=False)
    codigo = Column(String(50), unique=True, nullable=False)
    esta_activo = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    usuarios = relationship("Usuario", back_populates="cuenta_admin")

class Usuario(Base):
    __tablename__ = "usuarios"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    nombre_usuario = Column(String(50), unique=True, nullable=False)
    nombre_completo = Column(String(150), nullable=True)
    correo = Column(String(120), unique=True, nullable=False)
    telefono = Column(String(20))
    direccion = Column(Text)
    password_hash = Column(Text, nullable=False)
    rol_id = Column(UUID(as_uuid=True), ForeignKey("roles.id"), nullable=False)
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=True)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"))
    esta_activo = Column(Boolean, default=True)
    es_dueno = Column(Boolean, default=False, nullable=False, server_default=text("false"))
    debe_cambiar_password = Column(Boolean, default=False)
    totp_secret = Column(String(64), nullable=True)
    totp_habilitado = Column(Boolean, nullable=False, default=False)
    totp_backup_codes = Column(Text, nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    rol = relationship("Rol", back_populates="usuarios")
    cuenta_admin = relationship("CuentaAdmin", back_populates="usuarios")
    sucursal = relationship("Sucursal")
