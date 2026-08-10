"""add delivery cliente fields

Revision ID: f8a9b0c1d2e3
Revises: f7a8b9c0d1e2
Create Date: 2026-08-04 01:10:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f8a9b0c1d2e3'
down_revision: Union[str, Sequence[str], None] = 'f7a8b9c0d1e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('delivery_proformas', sa.Column('cliente_id', sa.UUID(), nullable=True))
    op.add_column('delivery_proformas', sa.Column('cliente_nombre', sa.String(length=180), nullable=True))
    op.add_column('delivery_proformas', sa.Column('cliente_telefono', sa.String(length=30), nullable=True))
    op.create_foreign_key('fk_delivery_proformas_cliente', 'delivery_proformas', 'clientes', ['cliente_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint('fk_delivery_proformas_cliente', 'delivery_proformas', type_='foreignkey')
    op.drop_column('delivery_proformas', 'cliente_telefono')
    op.drop_column('delivery_proformas', 'cliente_nombre')
    op.drop_column('delivery_proformas', 'cliente_id')
