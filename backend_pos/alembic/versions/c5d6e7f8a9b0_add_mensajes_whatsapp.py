"""add mensajes whatsapp

Revision ID: c5d6e7f8a9b0
Revises: c4d5e6f7a8b9
Create Date: 2026-07-20 00:20:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c5d6e7f8a9b0'
down_revision: Union[str, Sequence[str], None] = 'c4d5e6f7a8b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'mensajes_whatsapp',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('cliente_id', sa.UUID(), nullable=True),
        sa.Column('orden_preparado_id', sa.UUID(), nullable=False),
        sa.Column('telefono', sa.String(30), nullable=True),
        sa.Column('tipo', sa.String(40), nullable=False),
        sa.Column('mensaje_preview', sa.Text(), nullable=True),
        sa.Column('estado', sa.String(20), nullable=False, server_default=sa.text("'pendiente'")),
        sa.Column('provider_message_id', sa.String(120), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.Column('enviado_en', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['cliente_id'], ['clientes.id']),
        sa.ForeignKeyConstraint(['orden_preparado_id'], ['ordenes_preparados.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_mensajes_whatsapp_orden_tipo', 'mensajes_whatsapp', ['orden_preparado_id', 'tipo'], unique=False)
    op.create_index('ix_mensajes_whatsapp_cliente_creado', 'mensajes_whatsapp', ['cliente_id', 'creado_en'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_mensajes_whatsapp_cliente_creado', table_name='mensajes_whatsapp')
    op.drop_index('ix_mensajes_whatsapp_orden_tipo', table_name='mensajes_whatsapp')
    op.drop_table('mensajes_whatsapp')
