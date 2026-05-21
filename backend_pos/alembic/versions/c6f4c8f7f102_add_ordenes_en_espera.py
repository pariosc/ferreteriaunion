"""add ordenes en espera

Revision ID: c6f4c8f7f102
Revises: 74d1feab1c2a
Create Date: 2026-05-19 16:05:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = 'c6f4c8f7f102'
down_revision = '74d1feab1c2a'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'ordenes_en_espera',
        sa.Column('id', postgresql.UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('usuario_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('sucursal_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('cliente_payload', sa.Text(), nullable=True),
        sa.Column('items_payload', sa.Text(), nullable=False),
        sa.Column('total', sa.Numeric(12, 2), nullable=False),
        sa.Column('descuento', sa.Numeric(12, 2), nullable=True),
        sa.Column('descuento_tipo', sa.String(length=10), nullable=True),
        sa.Column('metodo_pago', sa.String(length=20), nullable=True),
        sa.Column('creado_en', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['sucursal_id'], ['sucursales.id']),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('ordenes_en_espera')
