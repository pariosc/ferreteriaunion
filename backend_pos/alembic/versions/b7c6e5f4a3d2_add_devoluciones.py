"""Add devoluciones, detalle_devoluciones, cantidad_devuelta to detalle_ventas

Revision ID: b7c6e5f4a3d2
Revises: a8b2c3d4e5f6
Create Date: 2026-07-19 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7c6e5f4a3d2'
down_revision: Union[str, Sequence[str], None] = 'a8b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('devoluciones',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('numero_nota', sa.Integer(), nullable=False),
        sa.Column('venta_id', sa.UUID(), nullable=False),
        sa.Column('sucursal_id', sa.UUID(), nullable=False),
        sa.Column('usuario_id', sa.UUID(), nullable=False),
        sa.Column('total', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('motivo', sa.String(length=500), nullable=False),
        sa.Column('tipo_reembolso', sa.String(length=20), nullable=True, server_default=sa.text("'efectivo'")),
        sa.Column('anulada', sa.Boolean(), nullable=True, server_default=sa.text('false')),
        sa.Column('anulada_en', sa.DateTime(), nullable=True),
        sa.Column('anulada_por', sa.UUID(), nullable=True),
        sa.Column('anulada_motivo', sa.String(length=500), nullable=True),
        sa.Column('creado_en', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['anulada_por'], ['usuarios.id'], ),
        sa.ForeignKeyConstraint(['sucursal_id'], ['sucursales.id'], ),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], ),
        sa.ForeignKeyConstraint(['venta_id'], ['ventas.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('numero_nota')
    )
    op.create_index('ix_devoluciones_sucursal_creado_en', 'devoluciones', ['sucursal_id', 'creado_en'], unique=False)
    op.create_index('ix_devoluciones_venta_id', 'devoluciones', ['venta_id'], unique=False)

    op.create_table('detalle_devoluciones',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('devolucion_id', sa.UUID(), nullable=False),
        sa.Column('detalle_venta_id', sa.UUID(), nullable=False),
        sa.Column('producto_id', sa.UUID(), nullable=False),
        sa.Column('cantidad', sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column('costo_unitario', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('precio_unitario', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('subtotal', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.ForeignKeyConstraint(['devolucion_id'], ['devoluciones.id'], ),
        sa.ForeignKeyConstraint(['detalle_venta_id'], ['detalle_ventas.id'], ),
        sa.ForeignKeyConstraint(['producto_id'], ['productos.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_detalle_devoluciones_devolucion_id', 'detalle_devoluciones', ['devolucion_id'], unique=False)
    op.create_index('ix_detalle_devoluciones_producto_id', 'detalle_devoluciones', ['producto_id'], unique=False)

    op.add_column('detalle_ventas', sa.Column('cantidad_devuelta', sa.Numeric(precision=12, scale=3), nullable=True, server_default=sa.text('0')))

    op.execute(sa.text("CREATE SEQUENCE IF NOT EXISTS devolucion_numero_seq START 1"))
    op.execute(sa.text("SELECT setval('devolucion_numero_seq', GREATEST(COALESCE(1, 1), 1), false)"))


def downgrade() -> None:
    op.execute(sa.text("DROP SEQUENCE IF EXISTS devolucion_numero_seq"))
    op.drop_column('detalle_ventas', 'cantidad_devuelta')
    op.drop_index('ix_detalle_devoluciones_producto_id', table_name='detalle_devoluciones')
    op.drop_index('ix_detalle_devoluciones_devolucion_id', table_name='detalle_devoluciones')
    op.drop_table('detalle_devoluciones')
    op.drop_index('ix_devoluciones_venta_id', table_name='devoluciones')
    op.drop_index('ix_devoluciones_sucursal_creado_en', table_name='devoluciones')
    op.drop_table('devoluciones')
