from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, text

from app.core.database import Base


class CategoriaGlobal(Base):
    __tablename__ = "categorias_globales"
    __table_args__ = (
        CheckConstraint("nivel IN (0, 1)", name="ck_categorias_globales_nivel"),
        Index("ix_categorias_globales_padre_id", "padre_id"),
        Index(
            "uq_categorias_globales_nombre_raiz",
            text("lower(trim(nombre))"),
            unique=True,
            postgresql_where=text("padre_id IS NULL"),
        ),
        Index(
            "uq_categorias_globales_padre_nombre",
            "padre_id",
            text("lower(trim(nombre))"),
            unique=True,
            postgresql_where=text("padre_id IS NOT NULL"),
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    codigo = Column(String(50), nullable=False, unique=True)
    nombre = Column(String(100), nullable=False)
    padre_id = Column(UUID(as_uuid=True), ForeignKey("categorias_globales.id", ondelete="RESTRICT"), nullable=True)
    nivel = Column(Integer, nullable=False, server_default=text("0"))
    esta_activa = Column(Boolean, nullable=False, server_default=text("true"))
    orden_visual = Column(Integer, nullable=False, server_default=text("0"))
    color_pastel = Column(String(20), nullable=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    padre = relationship("CategoriaGlobal", remote_side=[id], back_populates="hijas")
    hijas = relationship("CategoriaGlobal", back_populates="padre")
    catalogo_productos = relationship("CatalogoProducto", back_populates="categoria_global")


class ProveedorGlobal(Base):
    __tablename__ = "proveedores_globales"
    __table_args__ = (
        Index(
            "uq_proveedores_globales_nombre",
            text("lower(trim(nombre))"),
            unique=True,
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    codigo = Column(String(50), nullable=False, unique=True)
    nombre = Column(String(160), nullable=False)
    esta_activo = Column(Boolean, nullable=False, server_default=text("true"))
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    catalogo_productos = relationship("CatalogoProducto", back_populates="proveedor_global")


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
    proveedor_global_id = Column(UUID(as_uuid=True), ForeignKey("proveedores_globales.id", ondelete="SET NULL"), nullable=True)
    descripcion = Column(Text, nullable=True)
    codigo_barras_global = Column(String(50), nullable=True)
    imagen_url = Column(String(500), nullable=True)
    estado = Column(String(20), nullable=False, default="pendiente", server_default=text("'pendiente'"))
    creado_por_cuenta_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id", ondelete="SET NULL"), nullable=True)
    creado_por_usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    fusionado_en_id = Column(UUID(as_uuid=True), ForeignKey("catalogo_productos.id", ondelete="SET NULL"), nullable=True)
    categoria_global_id = Column(UUID(as_uuid=True), ForeignKey("categorias_globales.id", ondelete="SET NULL"), nullable=True)
    esta_activo = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    creado_por_cuenta = relationship("CuentaAdmin", foreign_keys=[creado_por_cuenta_id])
    creado_por_usuario = relationship("Usuario", foreign_keys=[creado_por_usuario_id])
    fusionado_en = relationship("CatalogoProducto", remote_side=[id], foreign_keys=[fusionado_en_id])
    categoria_global = relationship("CategoriaGlobal", back_populates="catalogo_productos")
    proveedor_global = relationship("ProveedorGlobal", back_populates="catalogo_productos")
    productos = relationship("Producto", back_populates="catalogo_producto")

    @property
    def proveedor_global_nombre(self) -> str | None:
        return self.proveedor_global.nombre if self.proveedor_global else None


class CatalogoProductoDescartado(Base):
    """Descarte por cuenta: oculta un producto maestro del listado de 'traer' sin crear un producto local."""

    __tablename__ = "catalogo_producto_descartes"
    __table_args__ = (
        UniqueConstraint("cuenta_admin_id", "catalogo_producto_id", name="uq_catalogo_producto_descartes_cuenta_producto"),
        Index("ix_catalogo_producto_descartes_cuenta_admin_id", "cuenta_admin_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id", ondelete="CASCADE"), nullable=False)
    catalogo_producto_id = Column(UUID(as_uuid=True), ForeignKey("catalogo_productos.id", ondelete="CASCADE"), nullable=False)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
