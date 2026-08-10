"""equivalencia_litros opcional (nullable) en productos

Revision ID: g1a2b3c4d5e6f
Revises: a5be9588fecc
Create Date: 2026-08-07 12:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'g1a2b3c4d5e6f'
down_revision: Union[str, Sequence[str], None] = 'a5be9588fecc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column('productos', 'equivalencia_litros',
                    existing_type=sa.Numeric(12, 3),
                    nullable=True,
                    existing_server_default=sa.text("1.0"),
                    server_default=None)
    op.execute("""
        UPDATE productos
        SET equivalencia_litros = NULL
        WHERE equivalencia_litros = 1
          AND unidad = 'unidad'
          AND (categoria_id IS NULL OR categoria_id IN
               (SELECT c.id FROM categorias c
                WHERE c.tipo_uso IS NULL OR c.tipo_uso NOT IN ('base', 'catalizador')))
    """)


def downgrade() -> None:
    op.alter_column('productos', 'equivalencia_litros',
                    existing_type=sa.Numeric(12, 3),
                    nullable=False,
                    server_default=sa.text("1.0"))