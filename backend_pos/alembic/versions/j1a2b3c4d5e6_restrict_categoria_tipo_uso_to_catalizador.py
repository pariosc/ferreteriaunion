"""Restrict categoria tipo_uso to catalizador

Revision ID: j1a2b3c4d5e6
Revises: i1a2b3c4d5e6
Create Date: 2026-08-14 01:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "j1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "i1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("ALTER TABLE categorias DROP CONSTRAINT IF EXISTS ck_categorias_tipo_uso"))
    bind.execute(sa.text("UPDATE categorias SET tipo_uso = NULL WHERE tipo_uso IN ('preparado', 'base')"))
    bind.execute(sa.text("UPDATE categorias SET controlar_stock_default = true WHERE tipo_uso IS NULL"))
    op.create_check_constraint(
        "ck_categorias_tipo_uso",
        "categorias",
        "tipo_uso IS NULL OR tipo_uso IN ('catalizador')",
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("ALTER TABLE categorias DROP CONSTRAINT IF EXISTS ck_categorias_tipo_uso"))
    op.create_check_constraint(
        "ck_categorias_tipo_uso",
        "categorias",
        "tipo_uso IS NULL OR tipo_uso IN ('preparado', 'base', 'catalizador')",
    )
