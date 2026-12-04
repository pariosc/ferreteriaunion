from sqlalchemy import Column, String, Text, Boolean, DateTime, Numeric, Integer, ForeignKey, ForeignKeyConstraint, UniqueConstraint, Index, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text
from sqlalchemy.orm import relationship
from app.core.database import Base


class Sucursal(Base):
    __tablename__ = "sucursales"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    nombre = Column(String(100), nullable=False)
    direccion = Column(Text)
    telefono = Column(String(20))
    almacen_principal_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id", ondelete="SET NULL"), nullable=True)
    meta_ganancia = Column(Numeric(12, 2), nullable=True, default=None)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    cuenta_admin = relationship("CuentaAdmin")
    almacenes_relacionados = relationship("SucursalAlmacen", back_populates="sucursal")


class Almacen(Base):
    __tablename__ = "almacenes"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    nombre = Column(String(100), nullable=False)
    direccion = Column(Text, nullable=True)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    cuenta_admin = relationship("CuentaAdmin")
    sucursal = relationship("Sucursal", foreign_keys=[sucursal_id])
    sucursales_relacionadas = relationship("SucursalAlmacen", back_populates="almacen")


class SucursalAlmacen(Base):
    __tablename__ = "sucursal_almacenes"
    __table_args__ = (
        UniqueConstraint('sucursal_id', 'almacen_id', name='uq_sucursal_almacen'),
        Index('ix_sucursal_almacenes_cuenta_admin_id', 'cuenta_admin_id'),
        Index('ix_sucursal_almacenes_sucursal_id', 'sucursal_id'),
        Index('ix_sucursal_almacenes_almacen_id', 'almacen_id'),
        Index('uq_sucursal_almacen_principal', 'sucursal_id', unique=True, postgresql_where=text('es_principal = true')),
        Index('uq_almacen_principal_unico', 'almacen_id', unique=True, postgresql_where=text('es_principal = true')),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id", ondelete="CASCADE"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id", ondelete="CASCADE"), nullable=False)
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    es_principal = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    esta_activo = Column(Boolean, default=True, server_default=text("true"))
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    sucursal = relationship("Sucursal", back_populates="almacenes_relacionados")
    almacen = relationship("Almacen", back_populates="sucursales_relacionadas")
    cuenta_admin = relationship("CuentaAdmin")


class Categoria(Base):
    __tablename__ = "categorias"
    __table_args__ = (
        UniqueConstraint('id', 'cuenta_admin_id', name='uq_categorias_id_cuenta_admin'),
        ForeignKeyConstraint(
            ['padre_id', 'cuenta_admin_id'],
            ['categorias.id', 'categorias.cuenta_admin_id'],
            name='fk_categorias_padre_tenant',
            ondelete='RESTRICT',
        ),
        Index('ix_categorias_cuenta_admin_id', 'cuenta_admin_id'),
        Index('ix_categorias_cuenta_padre', 'cuenta_admin_id', 'padre_id'),
        Index(
            'uq_categorias_cuenta_nombre_raiz',
            'cuenta_admin_id',
            text('lower(trim(nombre))'),
            unique=True,
            postgresql_where=text('padre_id IS NULL'),
        ),
        Index(
            'uq_categorias_cuenta_padre_nombre',
            'cuenta_admin_id',
            'padre_id',
            text('lower(trim(nombre))'),
            unique=True,
            postgresql_where=text('padre_id IS NOT NULL'),
        ),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    categoria_global_id = Column(UUID(as_uuid=True), ForeignKey("categorias_globales.id", ondelete="SET NULL"), nullable=True)
    padre_id = Column(UUID(as_uuid=True), nullable=True)
    nombre = Column(String(100), nullable=False)
    controlar_stock_default = Column(Boolean, default=True)
    tipo_uso = Column(String(20), nullable=True)
    color_pastel = Column(String(20), nullable=True)
    cuenta_admin = relationship("CuentaAdmin")
    categoria_global = relationship("CategoriaGlobal")
    padre = relationship(
        "Categoria",
        remote_side=[id, cuenta_admin_id],
        foreign_keys=[padre_id, cuenta_admin_id],
        back_populates="hijas",
        overlaps="cuenta_admin",
    )
    hijas = relationship(
        "Categoria",
        back_populates="padre",
        foreign_keys=[padre_id, cuenta_admin_id],
        overlaps="cuenta_admin",
    )

    @property
    def es_raiz(self) -> bool:
        return self.padre_id is None

    @property
    def nivel(self) -> int:
        return 0 if self.padre_id is None else 1


class Proveedor(Base):
    __tablename__ = "proveedores"
    __table_args__ = (
        UniqueConstraint('id', 'cuenta_admin_id', name='uq_proveedores_id_cuenta_admin'),
        Index('ix_proveedores_cuenta_admin_id', 'cuenta_admin_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    nombre = Column(String(120), nullable=False)
    nit = Column(String(20))
    telefono = Column(String(20))
    esta_activo = Column(Boolean, default=True)
    cuenta_admin = relationship("CuentaAdmin")
    productos_asignados = relationship(
        "ProductoProveedor",
        back_populates="proveedor",
        overlaps="producto,proveedores_asignados",
    )


class ProductoProveedor(Base):
    __tablename__ = "producto_proveedores"
    __table_args__ = (
        ForeignKeyConstraint(
            ["producto_id", "cuenta_admin_id"],
            ["productos.id", "productos.cuenta_admin_id"],
            name="fk_producto_proveedores_producto_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["proveedor_id", "cuenta_admin_id"],
            ["proveedores.id", "proveedores.cuenta_admin_id"],
            name="fk_producto_proveedores_proveedor_tenant",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "producto_id",
            "proveedor_id",
            name="uq_producto_proveedores_producto_proveedor",
        ),
        CheckConstraint(
            "costo_referencial IS NULL OR costo_referencial >= 0",
            name="ck_producto_proveedores_costo_no_negativo",
        ),
        Index("ix_producto_proveedores_cuenta_admin_id", "cuenta_admin_id"),
        Index("ix_producto_proveedores_proveedor_id", "proveedor_id"),
        Index(
            "uq_producto_proveedores_principal_activo",
            "producto_id",
            unique=True,
            postgresql_where=text("es_principal = true AND esta_activo = true"),
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), nullable=False)
    producto_id = Column(UUID(as_uuid=True), nullable=False)
    proveedor_id = Column(UUID(as_uuid=True), nullable=False)
    es_principal = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    codigo_proveedor = Column(String(80), nullable=True)
    costo_referencial = Column(Numeric(12, 2), nullable=True)
    esta_activo = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    producto = relationship(
        "Producto",
        back_populates="proveedores_asignados",
        foreign_keys=[producto_id],
        overlaps="productos_asignados",
    )
    proveedor = relationship(
        "Proveedor",
        back_populates="productos_asignados",
        foreign_keys=[proveedor_id],
        overlaps="producto,proveedores_asignados",
    )

    @property
    def proveedor_nombre(self) -> str | None:
        return self.proveedor.nombre if self.proveedor else None


class Lote(Base):
    __tablename__ = "lotes"
    __table_args__ = (
        Index('ix_lotes_almacen_id', 'almacen_id'),
        Index('ix_lotes_creado_en', 'creado_en'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    numero_lote = Column(String(50), nullable=True)
    movimiento_id = Column(UUID(as_uuid=True), ForeignKey("movimientos_stock.id"), nullable=True)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    nota = Column(Text, nullable=True)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    almacen = relationship("Almacen")
    items = relationship("LoteItem", back_populates="lote", cascade="all, delete-orphan")


class LoteItem(Base):
    __tablename__ = "lote_items"
    __table_args__ = (
        Index('ix_lote_items_lote_id', 'lote_id'),
        Index('ix_lote_items_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    lote_id = Column(UUID(as_uuid=True), ForeignKey("lotes.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=False)
    precio_venta = Column(Numeric(12, 2), nullable=True)
    cantidad_original = Column(Numeric(18, 6), nullable=False)
    cantidad_restante = Column(Numeric(18, 6), nullable=False)
    presentacion_compra_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id"), nullable=True)
    presentacion_nombre_snapshot = Column(String(100), nullable=True)
    cantidad_presentacion_original = Column(Numeric(18, 6), nullable=True)
    factor_unidad_base_snapshot = Column(Numeric(18, 6), nullable=True)
    costo_presentacion_original = Column(Numeric(12, 2), nullable=True)
    compra_id = Column(UUID(as_uuid=True), ForeignKey("compras.id"), nullable=True)
    fecha_vencimiento = Column(DateTime(timezone=True), nullable=True)

    lote = relationship("Lote", back_populates="items")
    producto = relationship("Producto")
    presentacion_compra = relationship("ProductoPresentacion")


class Producto(Base):
    __tablename__ = "productos"
    __table_args__ = (
        UniqueConstraint('id', 'cuenta_admin_id', name='uq_productos_id_cuenta_admin'),
        UniqueConstraint('cuenta_admin_id', 'codigo', name='uq_productos_cuenta_codigo'),
        Index('ix_productos_cuenta_admin_id', 'cuenta_admin_id'),
        Index('ix_productos_categoria_id', 'categoria_id'),
        Index('ix_productos_proveedor_id', 'proveedor_id'),
        Index('ix_productos_codigo_barras', 'codigo_barras'),
        Index('ix_productos_catalogo_producto_id', 'catalogo_producto_id'),
        Index(
            'uq_productos_cuenta_catalogo_vinculado',
            'cuenta_admin_id',
            'catalogo_producto_id',
            unique=True,
            postgresql_where=text('catalogo_producto_id IS NOT NULL'),
        ),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    catalogo_producto_id = Column(UUID(as_uuid=True), ForeignKey("catalogo_productos.id", ondelete="RESTRICT"), nullable=True)
    codigo = Column(String(50), nullable=False)
    codigo_barras = Column(String(50), nullable=True)
    nombre = Column(String(200), nullable=False)
    marca = Column(String(120), nullable=True)
    color = Column(String(20), default="#E8000E")
    categoria_id = Column(UUID(as_uuid=True), ForeignKey("categorias.id"))
    proveedor_id = Column(UUID(as_uuid=True), ForeignKey("proveedores.id"))
    precio_compra = Column(Numeric(12, 2), nullable=False)
    precio_venta = Column(Numeric(12, 2), nullable=False)
    precio_venta_minimo = Column(Numeric(12, 2), nullable=True)
    margen_minimo_porcentaje = Column(Numeric(5, 2), default=0)
    unidad = Column(String(20), default="unidad")
    stock_minimo = Column(Numeric(12, 3), default=0)
    controlar_stock = Column(Boolean, default=True)
    equivalencia_litros = Column(Numeric(12, 3), nullable=True, default=None)
    usa_conversion = Column(Boolean, default=False)
    unidad_venta = Column(String(20), default="unidad")
    factor_conversion = Column(Numeric(12, 3), default=1.0)
    imagen_url = Column(String(500), nullable=True)
    esta_activo = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    cuenta_admin = relationship("CuentaAdmin")
    catalogo_producto = relationship("CatalogoProducto", back_populates="productos")
    historial_precios = relationship("HistorialPrecio", back_populates="producto")
    categoria = relationship("Categoria")
    proveedor = relationship("Proveedor")
    presentaciones = relationship("ProductoPresentacion", back_populates="producto", cascade="all, delete-orphan")
    componentes_venta = relationship(
        "ProductoComponenteVenta",
        foreign_keys="ProductoComponenteVenta.producto_principal_id",
        back_populates="producto_principal",
        cascade="all, delete-orphan",
    )
    proveedores_asignados = relationship(
        "ProductoProveedor",
        back_populates="producto",
        cascade="all, delete-orphan",
        order_by="ProductoProveedor.es_principal.desc(), ProductoProveedor.creado_en.asc()",
        overlaps="productos_asignados",
    )

    @property
    def proveedores(self):
        return self.proveedores_asignados


class ProductoPresentacion(Base):
    __tablename__ = "producto_presentaciones"
    __table_args__ = (
        Index('ix_producto_presentaciones_producto_id', 'producto_id'),
        Index('ix_producto_presentaciones_cuenta_admin_id', 'cuenta_admin_id'),
        Index('uq_producto_presentacion_base_activa', 'producto_id', unique=True, postgresql_where=text('es_base = true AND esta_activo = true')),
        Index('uq_producto_presentaciones_cuenta_barcode_activo', 'cuenta_admin_id', 'codigo_barras', unique=True, postgresql_where=text("codigo_barras IS NOT NULL AND codigo_barras <> '' AND esta_activo = true")),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    nombre = Column(String(100), nullable=False)
    abreviatura = Column(String(20), nullable=True)
    factor_unidad_base = Column(Numeric(18, 6), nullable=False)
    codigo_barras = Column(String(50), nullable=True)
    permite_compra = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    permite_venta = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    es_base = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    esta_activo = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    orden_visual = Column(Numeric(6, 0), nullable=False, default=0, server_default=text("0"))
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    producto = relationship("Producto", back_populates="presentaciones")
    cuenta_admin = relationship("CuentaAdmin")


class GrupoPrecio(Base):
    """Lista curada de presentaciones para aplicar un precio fijo a todas de una vez
    (ej. 'Sintéticos Monopol 0.9L') -- los filtros normales no pueden aislar un
    conjunto así porque mezclan tamaños/variantes. Ver angets.md."""
    __tablename__ = "grupos_precio"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    nombre = Column(String(120), nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    cuenta_admin = relationship("CuentaAdmin")
    items = relationship("GrupoPrecioItem", cascade="all, delete-orphan", back_populates="grupo")


class GrupoPrecioItem(Base):
    __tablename__ = "grupo_precio_items"
    __table_args__ = (
        Index('uq_grupo_precio_item', 'grupo_id', 'presentacion_id', unique=True),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    grupo_id = Column(UUID(as_uuid=True), ForeignKey("grupos_precio.id", ondelete="CASCADE"), nullable=False)
    presentacion_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id", ondelete="CASCADE"), nullable=False)

    grupo = relationship("GrupoPrecio", back_populates="items")


class SucursalProducto(Base):
    __tablename__ = "sucursal_productos"
    __table_args__ = (
        UniqueConstraint('sucursal_id', 'producto_id', name='uq_sucursal_productos_sucursal_producto'),
        Index('ix_sucursal_productos_cuenta_admin_id', 'cuenta_admin_id'),
        Index('ix_sucursal_productos_sucursal_id', 'sucursal_id'),
        Index('ix_sucursal_productos_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id", ondelete="CASCADE"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    esta_habilitado_venta = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    sucursal = relationship("Sucursal")
    producto = relationship("Producto")
    cuenta_admin = relationship("CuentaAdmin")


class SucursalPresentacionPrecio(Base):
    __tablename__ = "sucursal_presentacion_precios"
    __table_args__ = (
        UniqueConstraint('sucursal_id', 'presentacion_id', name='uq_sucursal_presentacion_precio'),
        Index('ix_sucursal_presentacion_precios_cuenta_admin_id', 'cuenta_admin_id'),
        Index('ix_sucursal_presentacion_precios_sucursal_id', 'sucursal_id'),
        Index('ix_sucursal_presentacion_precios_presentacion_id', 'presentacion_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id", ondelete="CASCADE"), nullable=False)
    presentacion_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id", ondelete="CASCADE"), nullable=False)
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    precio_venta = Column(Numeric(12, 2), nullable=False)
    precio_minimo = Column(Numeric(12, 2), nullable=True)
    esta_activo = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    sucursal = relationship("Sucursal")
    presentacion = relationship("ProductoPresentacion")
    cuenta_admin = relationship("CuentaAdmin")


class HistorialPrecioPresentacion(Base):
    __tablename__ = "historial_precios_presentacion"
    __table_args__ = (
        Index('ix_historial_precios_presentacion_cuenta', 'cuenta_admin_id'),
        Index('ix_historial_precios_presentacion_presentacion', 'presentacion_id'),
        Index('ix_historial_precios_presentacion_sucursal', 'sucursal_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id", ondelete="CASCADE"), nullable=False)
    presentacion_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id", ondelete="CASCADE"), nullable=False)
    precio_venta_anterior = Column(Numeric(12, 2), nullable=True)
    precio_venta_nuevo = Column(Numeric(12, 2), nullable=False)
    precio_minimo_anterior = Column(Numeric(12, 2), nullable=True)
    precio_minimo_nuevo = Column(Numeric(12, 2), nullable=True)
    activo_anterior = Column(Boolean, nullable=True)
    activo_nuevo = Column(Boolean, nullable=False)
    origen = Column(String(30), nullable=False, default="manual")
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    sucursal = relationship("Sucursal")
    presentacion = relationship("ProductoPresentacion")
    cuenta_admin = relationship("CuentaAdmin")


class ProductoComponenteVenta(Base):
    __tablename__ = "producto_componentes_venta"
    __table_args__ = (
        UniqueConstraint('producto_principal_id', 'producto_componente_id', name='uq_producto_componente_venta'),
        Index('ix_producto_componentes_principal', 'producto_principal_id'),
        Index('ix_producto_componentes_componente', 'producto_componente_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_principal_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    producto_componente_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad_por_unidad = Column(Numeric(12, 3), nullable=False, default=1)
    esta_activo = Column(Boolean, default=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    producto_principal = relationship("Producto", foreign_keys=[producto_principal_id], back_populates="componentes_venta")
    producto_componente = relationship("Producto", foreign_keys=[producto_componente_id])

    @property
    def producto_componente_nombre(self):
        return self.producto_componente.nombre if self.producto_componente else None

    @property
    def producto_componente_codigo(self):
        return self.producto_componente.codigo if self.producto_componente else None


class HistorialPrecio(Base):
    __tablename__ = "historial_precios"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    precio_venta = Column(Numeric(12, 2), nullable=False)
    precio_compra = Column(Numeric(12, 2), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    producto = relationship("Producto", back_populates="historial_precios")


class Stock(Base):
    __tablename__ = "stock"
    __table_args__ = (
        UniqueConstraint('producto_id', 'almacen_id', name='uq_stock_producto_almacen'),
        Index('ix_stock_almacen_id', 'almacen_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    cantidad = Column(Numeric(18, 6), nullable=False, default=0)
    ubicacion = Column(String(50), nullable=True)
    alerta_ignorada = Column(Boolean, default=False, server_default=text("false"))
    alerta_ignorada_en = Column(DateTime(timezone=True), nullable=True)
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    producto = relationship("Producto")
    almacen = relationship("Almacen")


class Ubicacion(Base):
    __tablename__ = "ubicaciones"
    __table_args__ = (
        UniqueConstraint('almacen_id', 'nombre', name='uq_ubicaciones_almacen_nombre'),
        Index('ix_ubicaciones_almacen_id', 'almacen_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    nombre = Column(String(50), nullable=False)
    prioridad = Column(Integer, nullable=False, default=0, server_default=text("0"))
    esta_activo = Column(Boolean, default=True, server_default=text("true"))
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    almacen = relationship("Almacen")


class StockUbicacion(Base):
    __tablename__ = "stock_ubicacion"
    __table_args__ = (
        UniqueConstraint('producto_id', 'ubicacion_id', name='uq_stock_ubicacion_producto_ubicacion'),
        Index('ix_stock_ubicacion_producto_id', 'producto_id'),
        Index('ix_stock_ubicacion_ubicacion_id', 'ubicacion_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    ubicacion_id = Column(UUID(as_uuid=True), ForeignKey("ubicaciones.id"), nullable=False)
    cantidad = Column(Numeric(18, 6), nullable=False, default=0)
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    producto = relationship("Producto")
    ubicacion = relationship("Ubicacion")


class DetalleCompra(Base):
    __tablename__ = "detalle_compras"
    __table_args__ = (
        Index('ix_detalle_compras_compra_id', 'compra_id'),
        Index('ix_detalle_compras_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    compra_id = Column(UUID(as_uuid=True), ForeignKey("compras.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    presentacion_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id"), nullable=True)
    presentacion_nombre_snapshot = Column(String(100), nullable=True)
    cantidad = Column(Numeric(18, 6), nullable=False)
    cantidad_presentacion = Column(Numeric(18, 6), nullable=True)
    factor_unidad_base_snapshot = Column(Numeric(18, 6), nullable=True)
    costo_presentacion_original = Column(Numeric(12, 2), nullable=True)
    precio_unitario = Column(Numeric(12, 2), nullable=False)
    subtotal = Column(Numeric(12, 2), nullable=False)
    lote_item_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=True)
    compra = relationship("Compra", back_populates="detalles")
    presentacion = relationship("ProductoPresentacion")


class Compra(Base):
    __tablename__ = "compras"
    __table_args__ = (
        Index('ix_compras_almacen_id', 'almacen_id'),
        Index('ix_compras_proveedor_id', 'proveedor_id'),
        Index('ix_compras_creado_en', 'creado_en'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=True)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=True)
    proveedor_id = Column(UUID(as_uuid=True), ForeignKey("proveedores.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    origen_borrador_id = Column(UUID(as_uuid=True), ForeignKey("operacion_borradores.id"), nullable=True, unique=True)
    numero_factura = Column(String(50))
    total = Column(Numeric(12, 2), nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    detalles = relationship("DetalleCompra", back_populates="compra", cascade="all, delete-orphan")
    origen_borrador = relationship("OperacionBorrador", foreign_keys=[origen_borrador_id])

class Transferencia(Base):
    __tablename__ = "transferencias"
    __table_args__ = (
        Index('ix_transferencias_almacen_origen_id', 'almacen_origen_id'),
        Index('ix_transferencias_almacen_destino_id', 'almacen_destino_id'),
        Index('ix_transferencias_creado_en', 'creado_en'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=True)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    almacen_origen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    almacen_destino_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    estado = Column(String(20), default="pendiente")
    nota = Column(Text)
    numero_operacion = Column(String(20))
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    completado_en = Column(DateTime(timezone=True))
    confirmado_en = Column(DateTime(timezone=True), nullable=True)

class DetalleTransferencia(Base):
    __tablename__ = "detalle_transferencias"
    __table_args__ = (
        Index('ix_detalle_transferencias_transferencia_id', 'transferencia_id'),
        Index('ix_detalle_transferencias_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    transferencia_id = Column(UUID(as_uuid=True), ForeignKey("transferencias.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Numeric(18, 6), nullable=False)
    cantidad_base = Column(Numeric(18, 6), nullable=True)
    presentacion_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id"), nullable=True)
    presentacion_nombre_snapshot = Column(String(100), nullable=True)
    cantidad_presentacion = Column(Numeric(18, 6), nullable=True)
    factor_unidad_base_snapshot = Column(Numeric(18, 6), nullable=True)


class TransferenciaDetalleLote(Base):
    __tablename__ = "transferencia_detalle_lotes"
    __table_args__ = (
        Index('ix_transferencia_detalle_lotes_detalle_id', 'transferencia_detalle_id'),
        Index('ix_transferencia_detalle_lotes_origen_id', 'lote_item_origen_id'),
        Index('ix_transferencia_detalle_lotes_destino_id', 'lote_item_destino_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    transferencia_detalle_id = Column(UUID(as_uuid=True), ForeignKey("detalle_transferencias.id"), nullable=False)
    lote_item_origen_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=False)
    lote_item_destino_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=False)
    cantidad_base = Column(Numeric(18, 6), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    transferencia_detalle = relationship("DetalleTransferencia")
    lote_item_origen = relationship("LoteItem", foreign_keys=[lote_item_origen_id])
    lote_item_destino = relationship("LoteItem", foreign_keys=[lote_item_destino_id])

class MovimientoStock(Base):
    __tablename__ = "movimientos_stock"
    __table_args__ = (
        Index('ix_movimientos_stock_almacen_creado_en', 'almacen_id', 'creado_en'),
        Index('ix_movimientos_stock_producto_creado_en', 'producto_id', 'creado_en'),
        Index('ix_movimientos_stock_tipo_creado_en', 'tipo', 'creado_en'),
        Index('ix_movimientos_stock_operacion_id', 'operacion_id'),
        Index('ix_movimientos_stock_ref_id', 'ref_id'),
        Index('ix_movimientos_stock_anulado', 'anulado'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    lote_item_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=True)
    operacion_id = Column(UUID(as_uuid=True))
    tipo = Column(String(20), nullable=False)  # entrada, salida, transferencia_out, transferencia_in, ajuste
    ref_id = Column(UUID(as_uuid=True))
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    cantidad = Column(Numeric(18, 6), nullable=False)  # positivo=entrada, negativo=salida
    precio_compra = Column(Numeric(12, 2))
    precio_venta = Column(Numeric(12, 2))
    stock_antes = Column(Numeric(12, 3))
    stock_despues = Column(Numeric(12, 3))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    nota = Column(Text)
    anulado = Column(Boolean, default=False)
    anulado_en = Column(DateTime(timezone=True))
    anulado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    anulado_motivo = Column(Text)
    numero_operacion = Column(String(20))
    proveedor_id = Column(UUID(as_uuid=True), ForeignKey("proveedores.id"))
    numero_factura = Column(String(50))
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    producto = relationship("Producto")
    almacen = relationship("Almacen")

class ConversionInventario(Base):
    __tablename__ = "conversiones_inventario"
    __table_args__ = (
        Index("ix_conversiones_inventario_almacen_creado", "almacen_id", "creado_en"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=False)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    producto_origen_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    producto_resultado_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    cantidad_origen = Column(Numeric(18, 6), nullable=False)
    cantidad_resultado = Column(Numeric(18, 6), nullable=False)
    costo_total = Column(Numeric(18, 2), nullable=False)
    precio_venta_aplicado = Column(Numeric(12, 2), nullable=True)
    precio_minimo_aplicado = Column(Numeric(12, 2), nullable=True)
    precios_actualizados = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    numero_operacion = Column(String(20), nullable=False, unique=True)
    nota = Column(Text, nullable=True)
    anulado = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    anulado_en = Column(DateTime(timezone=True), nullable=True)
    anulado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    anulado_motivo = Column(Text, nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    almacen = relationship("Almacen")
    producto_origen = relationship("Producto", foreign_keys=[producto_origen_id])
    producto_resultado = relationship("Producto", foreign_keys=[producto_resultado_id])
    capas = relationship("ConversionInventarioCapa", back_populates="conversion", cascade="all, delete-orphan")

class ConversionInventarioCapa(Base):
    __tablename__ = "conversiones_inventario_capas"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    conversion_id = Column(UUID(as_uuid=True), ForeignKey("conversiones_inventario.id", ondelete="CASCADE"), nullable=False)
    lote_item_origen_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=False)
    lote_item_resultado_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=False)
    cantidad_origen = Column(Numeric(18, 6), nullable=False)
    cantidad_resultado = Column(Numeric(18, 6), nullable=False)
    costo_unitario_origen = Column(Numeric(12, 2), nullable=False)
    costo_unitario_resultado = Column(Numeric(12, 2), nullable=False)

    conversion = relationship("ConversionInventario", back_populates="capas")
    lote_item_origen = relationship("LoteItem", foreign_keys=[lote_item_origen_id])
    lote_item_resultado = relationship("LoteItem", foreign_keys=[lote_item_resultado_id])

class OperacionSecuencia(Base):
    __tablename__ = "operaciones_secuencia"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    operacion_id = Column(UUID(as_uuid=True), nullable=False)
    tipo = Column(String(20), nullable=False)
    numero = Column(String(20), nullable=False)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())


class OperacionBorrador(Base):
    __tablename__ = "operacion_borradores"
    __table_args__ = (
        Index('ix_operacion_borradores_estado', 'estado'),
        Index('ix_operacion_borradores_usuario_estado', 'usuario_id', 'estado'),
        Index('ix_operacion_borradores_tipo_estado', 'tipo_operacion', 'estado'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=True)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=True)
    revisado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    confirmado_en = Column(DateTime(timezone=True), nullable=True)
    almacen_destino_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=True)
    operacion_generada_id = Column(UUID(as_uuid=True), ForeignKey("compras.id"), nullable=True)
    tipo_operacion = Column(String(20), nullable=False)
    estado = Column(String(20), nullable=False, default="borrador")
    titulo = Column(String(160), nullable=False)
    payload = Column(JSONB, nullable=False)
    respuesta = Column(Text, nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    enviado_en = Column(DateTime(timezone=True), nullable=True)
    revisado_en = Column(DateTime(timezone=True), nullable=True)


class ConteoFisico(Base):
    __tablename__ = "conteos_fisicos"
    __table_args__ = (
        Index('ix_conteos_fisicos_almacen_creado', 'almacen_id', 'creado_en'),
        Index('ix_conteos_fisicos_estado', 'estado'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=True)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=False)
    estado = Column(String(20), nullable=False, default="borrador")
    numero = Column(String(30), nullable=True)
    nota = Column(Text)
    motivo = Column(String(50), nullable=True)
    observacion = Column(Text, nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    iniciado_en = Column(DateTime(timezone=True))
    completado_en = Column(DateTime(timezone=True))
    confirmado_en = Column(DateTime(timezone=True))
    anulado_en = Column(DateTime(timezone=True))

    almacen = relationship("Almacen")
    usuario = relationship("Usuario")
    detalles = relationship("ConteoFisicoDetalle", back_populates="conteo", cascade="all, delete-orphan")


class ConteoFisicoDetalle(Base):
    __tablename__ = "conteos_fisicos_detalle"
    __table_args__ = (
        Index('ix_conteos_fisicos_detalle_conteo', 'conteo_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    conteo_id = Column(UUID(as_uuid=True), ForeignKey("conteos_fisicos.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    presentacion_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id"), nullable=True)
    presentacion_nombre_snapshot = Column(String(100), nullable=True)
    factor_unidad_base_snapshot = Column(Numeric(18, 6), nullable=True)
    cantidad_presentacion = Column(Numeric(18, 6), nullable=True)
    stock_sistema = Column(Numeric(12, 3), nullable=False, default=0)
    cantidad_contada = Column(Numeric(12, 3), nullable=True)
    diferencia = Column(Numeric(12, 3), nullable=True)
    costo_unitario = Column(Numeric(12, 2), nullable=True)
    motivo = Column(String(50), nullable=True)
    desglose_ubicaciones = Column(JSONB, nullable=True)

    conteo = relationship("ConteoFisico", back_populates="detalles")
    producto = relationship("Producto")
    presentacion = relationship("ProductoPresentacion")


class AjusteInventario(Base):
    __tablename__ = "ajustes_inventario"
    __table_args__ = (
        Index('ix_ajustes_inventario_almacen_creado', 'almacen_id', 'creado_en'),
        Index('ix_ajustes_inventario_cuenta_almacen', 'cuenta_admin_id', 'almacen_id'),
        Index('ix_ajustes_inventario_estado', 'estado'),
        Index('ix_ajustes_inventario_conteo_id', 'conteo_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cuenta_admin_id = Column(UUID(as_uuid=True), ForeignKey("cuentas_admin.id"), nullable=True)
    almacen_id = Column(UUID(as_uuid=True), ForeignKey("almacenes.id"), nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=True)
    conteo_id = Column(UUID(as_uuid=True), ForeignKey("conteos_fisicos.id"), nullable=True)
    tipo_origen = Column(String(20), nullable=False)  # manual, conteo
    numero_operacion = Column(String(20), nullable=True)
    motivo = Column(String(50), nullable=False)
    observacion = Column(Text, nullable=True)
    estado = Column(String(20), nullable=False, default="confirmado")
    creado_en = Column(DateTime(timezone=True), server_default=func.now())
    confirmado_en = Column(DateTime(timezone=True))

    almacen = relationship("Almacen")
    usuario = relationship("Usuario")
    conteo = relationship("ConteoFisico")
    items = relationship("AjusteInventarioItem", back_populates="ajuste", cascade="all, delete-orphan")


class AjusteInventarioItem(Base):
    __tablename__ = "ajuste_inventario_items"
    __table_args__ = (
        Index('ix_ajuste_inventario_items_ajuste_id', 'ajuste_id'),
        Index('ix_ajuste_inventario_items_producto_id', 'producto_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    ajuste_id = Column(UUID(as_uuid=True), ForeignKey("ajustes_inventario.id"), nullable=False)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False)
    presentacion_id = Column(UUID(as_uuid=True), ForeignKey("producto_presentaciones.id"), nullable=True)
    presentacion_nombre_snapshot = Column(String(100), nullable=True)
    cantidad_presentacion = Column(Numeric(18, 6), nullable=True)
    factor_unidad_base_snapshot = Column(Numeric(18, 6), nullable=True)
    cantidad_base = Column(Numeric(18, 6), nullable=False)  # negativo=salida, positivo=entrada
    costo_unitario = Column(Numeric(12, 2), nullable=True)
    stock_sistema_snapshot = Column(Numeric(12, 3), nullable=True)
    stock_antes = Column(Numeric(12, 3), nullable=True)
    stock_despues = Column(Numeric(12, 3), nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    ajuste = relationship("AjusteInventario", back_populates="items")
    producto = relationship("Producto")
    presentacion = relationship("ProductoPresentacion")
    lotes = relationship("AjusteInventarioLote", back_populates="item", cascade="all, delete-orphan")


class AjusteInventarioLote(Base):
    __tablename__ = "ajuste_inventario_lotes"
    __table_args__ = (
        Index('ix_ajuste_inventario_lotes_detalle_id', 'ajuste_detalle_id'),
        Index('ix_ajuste_inventario_lotes_lote_item_id', 'lote_item_id'),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    ajuste_detalle_id = Column(UUID(as_uuid=True), ForeignKey("ajuste_inventario_items.id"), nullable=False)
    lote_item_id = Column(UUID(as_uuid=True), ForeignKey("lote_items.id"), nullable=False)
    cantidad_base = Column(Numeric(18, 6), nullable=False)
    costo_unitario = Column(Numeric(12, 2), nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    item = relationship("AjusteInventarioItem", back_populates="lotes")
    lote_item = relationship("LoteItem")
