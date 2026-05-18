"""add_penalizacion_preparados_pct_to_sucursales

Revision ID: 8b3f1d2c4a11
Revises: 589675ec5a97
Create Date: 2026-05-17

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8b3f1d2c4a11'
down_revision: Union[str, Sequence[str], None] = '589675ec5a97'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'sucursales',
        sa.Column('penalizacion_preparados_pct', sa.Numeric(precision=5, scale=2), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('sucursales', 'penalizacion_preparados_pct')
