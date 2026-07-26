"""add pos sessions

Revision ID: d4e5f6a7b8c9
Revises: d1e2f3a4b5c6
Create Date: 2026-07-24 13:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, Sequence[str], None] = 'd1e2f3a4b5c6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'pos_sessions',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('usuario_id', sa.UUID(), nullable=False),
        sa.Column('sucursal_id', sa.UUID(), nullable=False),
        sa.Column('almacen_id', sa.UUID(), nullable=False),
        sa.Column('cliente_id', sa.UUID(), nullable=True),
        sa.Column('metodo_pago', sa.String(20), nullable=True, server_default=sa.text("'efectivo'")),
        sa.Column('descuento', sa.Numeric(12, 2), nullable=True),
        sa.Column('descuento_tipo', sa.String(10), nullable=True, server_default=sa.text("'bs'")),
        sa.Column('estado', sa.String(20), nullable=False, server_default=sa.text("'abierta'")),
        sa.Column('version', sa.Integer(), nullable=False, server_default=sa.text('1')),
        sa.Column('creado_en', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.Column('actualizado_en', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['almacen_id'], ['almacenes.id']),
        sa.ForeignKeyConstraint(['cliente_id'], ['clientes.id']),
        sa.ForeignKeyConstraint(['sucursal_id'], ['sucursales.id']),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_pos_sessions_usuario_scope_estado', 'pos_sessions', ['usuario_id', 'sucursal_id', 'almacen_id', 'estado'], unique=False)
    op.create_table(
        'pos_session_items',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('session_id', sa.UUID(), nullable=False),
        sa.Column('producto_id', sa.UUID(), nullable=False),
        sa.Column('cantidad', sa.Numeric(12, 3), nullable=False),
        sa.Column('costo_unitario', sa.Numeric(12, 2), nullable=False, server_default=sa.text('0')),
        sa.Column('precio_unitario', sa.Numeric(12, 2), nullable=False),
        sa.Column('subtotal', sa.Numeric(12, 2), nullable=False),
        sa.Column('nota_adicional', sa.String(200), nullable=True),
        sa.Column('codigo_manual', sa.String(100), nullable=True),
        sa.Column('cantidad_libre_litros', sa.Boolean(), nullable=True, server_default=sa.text('false')),
        sa.Column('line_id', sa.String(80), nullable=True),
        sa.Column('creado_en', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.Column('actualizado_en', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['producto_id'], ['productos.id']),
        sa.ForeignKeyConstraint(['session_id'], ['pos_sessions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_pos_session_items_producto_id', 'pos_session_items', ['producto_id'], unique=False)
    op.create_index('ix_pos_session_items_session_id', 'pos_session_items', ['session_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_pos_session_items_session_id', table_name='pos_session_items')
    op.drop_index('ix_pos_session_items_producto_id', table_name='pos_session_items')
    op.drop_table('pos_session_items')
    op.drop_index('ix_pos_sessions_usuario_scope_estado', table_name='pos_sessions')
    op.drop_table('pos_sessions')
