"""add delivery proformas

Revision ID: e2f3a4b5c6d8
Revises: a4b5c6d7e8f9, d2e3f4a5b6c7, 74d1feab1c2a
Create Date: 2026-08-01 12:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e2f3a4b5c6d8'
down_revision: Union[str, Sequence[str], None] = ('a4b5c6d7e8f9', 'd2e3f4a5b6c7', '74d1feab1c2a')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'delivery_proformas',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('offline_id', sa.String(length=80), nullable=False),
        sa.Column('usuario_id', sa.UUID(), nullable=False),
        sa.Column('sucursal_id', sa.UUID(), nullable=False),
        sa.Column('almacen_id', sa.UUID(), nullable=False),
        sa.Column('nombre_referencial', sa.String(length=180), nullable=False),
        sa.Column('total_bruto', sa.Numeric(12, 2), nullable=False, server_default=sa.text('0')),
        sa.Column('descuento', sa.Numeric(12, 2), nullable=False, server_default=sa.text('0')),
        sa.Column('descuento_tipo', sa.String(length=10), nullable=True, server_default=sa.text("'bs'")),
        sa.Column('total', sa.Numeric(12, 2), nullable=False),
        sa.Column('metodo_pago', sa.String(length=20), nullable=True, server_default=sa.text("'efectivo'")),
        sa.Column('estado', sa.String(length=20), nullable=False, server_default=sa.text("'sincronizada'")),
        sa.Column('latitud', sa.Numeric(10, 7), nullable=True),
        sa.Column('longitud', sa.Numeric(10, 7), nullable=True),
        sa.Column('accuracy', sa.Numeric(10, 2), nullable=True),
        sa.Column('ubicacion_registrada_en', sa.DateTime(), nullable=True),
        sa.Column('nota_ubicacion', sa.String(length=250), nullable=True),
        sa.Column('venta_id', sa.UUID(), nullable=True),
        sa.Column('convertido_por', sa.UUID(), nullable=True),
        sa.Column('convertido_en', sa.DateTime(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column('sincronizado_en', sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['almacen_id'], ['almacenes.id']),
        sa.ForeignKeyConstraint(['convertido_por'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['sucursal_id'], ['sucursales.id']),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['venta_id'], ['ventas.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('offline_id', name='uq_delivery_proformas_offline_id')
    )
    op.create_index('ix_delivery_proformas_creado_en', 'delivery_proformas', ['creado_en'], unique=False)
    op.create_index('ix_delivery_proformas_sucursal_estado', 'delivery_proformas', ['sucursal_id', 'estado'], unique=False)
    op.create_index('ix_delivery_proformas_usuario_estado', 'delivery_proformas', ['usuario_id', 'estado'], unique=False)
    op.create_table(
        'delivery_proforma_detalles',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('proforma_id', sa.UUID(), nullable=False),
        sa.Column('producto_id', sa.UUID(), nullable=False),
        sa.Column('cantidad', sa.Numeric(12, 3), nullable=False),
        sa.Column('costo_unitario', sa.Numeric(12, 2), nullable=False, server_default=sa.text('0')),
        sa.Column('precio_unitario', sa.Numeric(12, 2), nullable=False),
        sa.Column('subtotal', sa.Numeric(12, 2), nullable=False),
        sa.Column('nota_adicional', sa.String(length=200), nullable=True),
        sa.Column('es_componente_auto', sa.Boolean(), nullable=True, server_default=sa.text('false')),
        sa.Column('producto_principal_id', sa.UUID(), nullable=True),
        sa.Column('componente_desemparejado', sa.Boolean(), nullable=True, server_default=sa.text('false')),
        sa.ForeignKeyConstraint(['producto_id'], ['productos.id']),
        sa.ForeignKeyConstraint(['producto_principal_id'], ['productos.id']),
        sa.ForeignKeyConstraint(['proforma_id'], ['delivery_proformas.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_delivery_proforma_detalles_producto_id', 'delivery_proforma_detalles', ['producto_id'], unique=False)
    op.create_index('ix_delivery_proforma_detalles_proforma_id', 'delivery_proforma_detalles', ['proforma_id'], unique=False)

    op.execute("""
        INSERT INTO permisos (codigo, nombre, descripcion)
        VALUES
            ('delivery', 'Delivery', 'Acceso al módulo delivery'),
            ('delivery_proformas', 'Proformas Delivery', 'Crear y sincronizar proformas delivery')
        ON CONFLICT (codigo) DO NOTHING
    """)
    op.execute("""
        INSERT INTO roles (nombre, descripcion)
        VALUES ('delivery', 'Delivery de proformas')
        ON CONFLICT (nombre) DO NOTHING
    """)
    op.execute("""
        INSERT INTO rol_permisos (rol_id, permiso_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permisos p ON p.codigo IN ('delivery', 'delivery_proformas', 'inventario')
        WHERE r.nombre = 'delivery'
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    op.drop_index('ix_delivery_proforma_detalles_proforma_id', table_name='delivery_proforma_detalles')
    op.drop_index('ix_delivery_proforma_detalles_producto_id', table_name='delivery_proforma_detalles')
    op.drop_table('delivery_proforma_detalles')
    op.drop_index('ix_delivery_proformas_usuario_estado', table_name='delivery_proformas')
    op.drop_index('ix_delivery_proformas_sucursal_estado', table_name='delivery_proformas')
    op.drop_index('ix_delivery_proformas_creado_en', table_name='delivery_proformas')
    op.drop_table('delivery_proformas')
