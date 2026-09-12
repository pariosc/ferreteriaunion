from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, text

from app.core.database import Base


class CatalogoProducto(Base):
    __tablename__ = "catalogo_productos"
    __table_args__ = (
        CheckConstraint("estado IN ('pendiente', 'verificado', 'inactivo')", name="ck_catalogo_productos_estado"),
        CheckConstraint(
            "codigo IS NULL OR codigo = upper(btrim(codigo))",
            name="ck_catalogo_productos_codigo_normalizado",
        ),
        Index(
            "uq_catalogo_productos_codigo",
            "codigo",
            unique=True,
            postgresql_where=text("codigo IS NOT NULL"),
        ),
        Index("ix_catalogo_productos_nombre", "nombre"),
        Index("ix_catalogo_productos_codigo_barras_global", "codigo_barras_global"),
        Index("ix_catalogo_productos_estado", "estado"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    codigo = Column(String(50), nullable=True)
    nombre = Column(String(200), nullable=False)
    marca = Column(String(120), nullable=True)
    descripcion = Column(Text, nullable=True)
    codigo_barras_global = Column(String(50), nullable=True)
    imagen_url = Column(String(500), nullable=True)
    estado = Column(String(20), nullable=False, default="pendiente", server_default=text("'pendiente'"))
    creado_por_cuenta_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id", ondelete="SET NULL"), nullable=True)
    creado_por_usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    fusionado_en_id = Column(UUID(as_uuid=True), ForeignKey("catalogo_productos.id", ondelete="SET NULL"), nullable=True)
    esta_activo = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    creado_por_cuenta = relationship("CuentaAdmin", foreign_keys=[creado_por_cuenta_id])
    creado_por_usuario = relationship("Usuario", foreign_keys=[creado_por_usuario_id])
    fusionado_en = relationship("CatalogoProducto", remote_side=[id], foreign_keys=[fusionado_en_id])
    productos = relationship("Producto", back_populates="catalogo_producto")
