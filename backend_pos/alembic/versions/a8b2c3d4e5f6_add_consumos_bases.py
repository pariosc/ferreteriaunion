"""Add consumos_bases table for machine consumption tracking

Revision ID: a8b2c3d4e5f6
Revises: 570e52ab28d4
Create Date: 2026-07-17 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a8b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = '570e52ab28d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('consumos_bases',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('producto_id', sa.UUID(), nullable=False),
        sa.Column('almacen_id', sa.UUID(), nullable=False),
        sa.Column('usuario_id', sa.UUID(), nullable=False),
        sa.Column('movimiento_id', sa.UUID(), nullable=True),
        sa.Column('cantidad', sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column('unidad_ingreso', sa.String(length=20), nullable=False, server_default=sa.text("'litro'")),
        sa.Column('cantidad_ingresada', sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column('equivalencia_litros', sa.Numeric(precision=12, scale=3), nullable=False, server_default=sa.text('1.0')),
        sa.Column('nota', sa.Text(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
        sa.Column('anulado', sa.Boolean(), nullable=True, server_default=sa.text('false')),
        sa.Column('anulado_en', sa.DateTime(), nullable=True),
        sa.Column('anulado_por', sa.UUID(), nullable=True),
        sa.Column('anulado_motivo', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['almacen_id'], ['almacenes.id'], ),
        sa.ForeignKeyConstraint(['anulado_por'], ['usuarios.id'], ),
        sa.ForeignKeyConstraint(['movimiento_id'], ['movimientos_stock.id'], ),
        sa.ForeignKeyConstraint(['producto_id'], ['productos.id'], ),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_consumos_bases_almacen_creado', 'consumos_bases', ['almacen_id', 'creado_en'], unique=False)
    op.create_index('ix_consumos_bases_producto_creado', 'consumos_bases', ['producto_id', 'creado_en'], unique=False)
    op.create_index('ix_consumos_bases_movimiento_id', 'consumos_bases', ['movimiento_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_consumos_bases_movimiento_id', table_name='consumos_bases')
    op.drop_index('ix_consumos_bases_producto_creado', table_name='consumos_bases')
    op.drop_index('ix_consumos_bases_almacen_creado', table_name='consumos_bases')
    op.drop_table('consumos_bases')
