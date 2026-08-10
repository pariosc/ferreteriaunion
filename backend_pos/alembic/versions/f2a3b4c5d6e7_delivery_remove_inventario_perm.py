"""delivery remove inventario perm

Revision ID: f2a3b4c5d6e7
Revises: e2f3a4b5c6d8
Create Date: 2026-08-01 12:30:00.000000
"""

from typing import Sequence, Union

from alembic import op


revision: str = 'f2a3b4c5d6e7'
down_revision: Union[str, Sequence[str], None] = 'e2f3a4b5c6d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        DELETE FROM rol_permisos rp
        USING roles r, permisos p
        WHERE rp.rol_id = r.id
          AND rp.permiso_id = p.id
          AND r.nombre = 'delivery'
          AND p.codigo = 'inventario'
    """)


def downgrade() -> None:
    op.execute("""
        INSERT INTO rol_permisos (rol_id, permiso_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permisos p ON p.codigo = 'inventario'
        WHERE r.nombre = 'delivery'
        ON CONFLICT DO NOTHING
    """)
