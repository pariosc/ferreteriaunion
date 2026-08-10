"""Add product sales components

Revision ID: a2b3c4d5e6f7
Revises: f1a2b3c4d5e6
Create Date: 2026-07-31 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a2b3c4d5e6f7'
down_revision: Union[str, Sequence[str], None] = 'f1a2b3c4d5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'producto_componentes_venta',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('producto_principal_id', sa.UUID(), nullable=False),
        sa.Column('producto_componente_id', sa.UUID(), nullable=False),
        sa.Column('cantidad_por_unidad', sa.Numeric(precision=12, scale=3), nullable=False, server_default=sa.text('1')),
        sa.Column('esta_activo', sa.Boolean(), nullable=True, server_default=sa.text('true')),
        sa.Column('creado_en', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['producto_componente_id'], ['productos.id']),
        sa.ForeignKeyConstraint(['producto_principal_id'], ['productos.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('producto_principal_id', 'producto_componente_id', name='uq_producto_componente_venta'),
    )
    op.create_index('ix_producto_componentes_principal', 'producto_componentes_venta', ['producto_principal_id'], unique=False)
    op.create_index('ix_producto_componentes_componente', 'producto_componentes_venta', ['producto_componente_id'], unique=False)

    op.add_column('detalle_ventas', sa.Column('es_componente_auto', sa.Boolean(), nullable=True, server_default=sa.text('false')))
    op.add_column('detalle_ventas', sa.Column('producto_principal_id', sa.UUID(), nullable=True))
    op.create_foreign_key('fk_detalle_ventas_producto_principal', 'detalle_ventas', 'productos', ['producto_principal_id'], ['id'])

    op.add_column('pos_session_items', sa.Column('es_componente_auto', sa.Boolean(), nullable=True, server_default=sa.text('false')))
    op.add_column('pos_session_items', sa.Column('producto_principal_id', sa.UUID(), nullable=True))
    op.add_column('pos_session_items', sa.Column('componente_desemparejado', sa.Boolean(), nullable=True, server_default=sa.text('false')))
    op.create_foreign_key('fk_pos_session_items_producto_principal', 'pos_session_items', 'productos', ['producto_principal_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint('fk_pos_session_items_producto_principal', 'pos_session_items', type_='foreignkey')
    op.drop_column('pos_session_items', 'componente_desemparejado')
    op.drop_column('pos_session_items', 'producto_principal_id')
    op.drop_column('pos_session_items', 'es_componente_auto')

    op.drop_constraint('fk_detalle_ventas_producto_principal', 'detalle_ventas', type_='foreignkey')
    op.drop_column('detalle_ventas', 'producto_principal_id')
    op.drop_column('detalle_ventas', 'es_componente_auto')

    op.drop_index('ix_producto_componentes_componente', table_name='producto_componentes_venta')
    op.drop_index('ix_producto_componentes_principal', table_name='producto_componentes_venta')
    op.drop_table('producto_componentes_venta')
