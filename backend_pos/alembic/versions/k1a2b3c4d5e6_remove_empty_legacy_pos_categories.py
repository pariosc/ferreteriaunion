"""Remove empty legacy POS categories

Revision ID: k1a2b3c4d5e6
Revises: j1a2b3c4d5e6
Create Date: 2026-08-14 13:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "k1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "j1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("""
        DELETE FROM categorias c
        WHERE lower(c.nombre) IN ('bases', 'preparados')
          AND NOT EXISTS (
            SELECT 1 FROM productos p WHERE p.categoria_id = c.id
          )
    """))


def downgrade() -> None:
    # Data-only cleanup; do not recreate legacy categories on downgrade.
    pass
