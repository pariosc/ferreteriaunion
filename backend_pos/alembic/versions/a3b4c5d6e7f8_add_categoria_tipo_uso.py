"""Add category usage type

Revision ID: a3b4c5d6e7f8
Revises: a2b3c4d5e6f7
Create Date: 2026-07-31 14:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a3b4c5d6e7f8'
down_revision: Union[str, Sequence[str], None] = 'a2b3c4d5e6f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('categorias', sa.Column('tipo_uso', sa.String(length=20), nullable=True))
    op.create_check_constraint(
        'ck_categorias_tipo_uso',
        'categorias',
        "tipo_uso IS NULL OR tipo_uso IN ('preparado', 'base', 'catalizador')",
    )

    op.execute("""
        INSERT INTO categorias (nombre, controlar_stock_default, tipo_uso, color_pastel)
        SELECT 'Preparados', false, 'preparado', '#FDE68A'
        WHERE NOT EXISTS (SELECT 1 FROM categorias WHERE lower(nombre) = 'preparados')
    """)
    op.execute("""
        INSERT INTO categorias (nombre, controlar_stock_default, tipo_uso, color_pastel)
        SELECT 'Bases', true, 'base', '#BFDBFE'
        WHERE NOT EXISTS (SELECT 1 FROM categorias WHERE lower(nombre) = 'bases')
    """)
    op.execute("""
        INSERT INTO categorias (nombre, controlar_stock_default, tipo_uso, color_pastel)
        SELECT 'Catalizadores', true, 'catalizador', '#DDD6FE'
        WHERE NOT EXISTS (SELECT 1 FROM categorias WHERE lower(nombre) = 'catalizadores')
    """)

    op.execute("""
        UPDATE categorias
        SET tipo_uso = 'preparado'
        WHERE tipo_uso IS NULL AND controlar_stock_default = false
    """)
    op.execute("""
        UPDATE categorias
        SET tipo_uso = 'catalizador'
        WHERE tipo_uso IS NULL AND lower(nombre) LIKE '%catalizador%'
    """)
    op.execute("""
        UPDATE categorias
        SET tipo_uso = 'base'
        WHERE tipo_uso IS NULL AND lower(nombre) LIKE '%base%'
    """)


def downgrade() -> None:
    op.drop_constraint('ck_categorias_tipo_uso', 'categorias', type_='check')
    op.drop_column('categorias', 'tipo_uso')
