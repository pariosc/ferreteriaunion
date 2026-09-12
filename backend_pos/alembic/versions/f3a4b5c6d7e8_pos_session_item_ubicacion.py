"""ubicacion_id opcional en pos_session_items (picker manual del POS).

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
Create Date: 2026-09-05 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f3a4b5c6d7e8"
down_revision: Union[str, Sequence[str], None] = "e2f3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "pos_session_items",
        sa.Column("ubicacion_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_pos_session_items_ubicacion_id",
        "pos_session_items",
        "ubicaciones",
        ["ubicacion_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_pos_session_items_ubicacion_id", "pos_session_items", type_="foreignkey")
    op.drop_column("pos_session_items", "ubicacion_id")
