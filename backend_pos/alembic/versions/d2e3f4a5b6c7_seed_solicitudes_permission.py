"""seed solicitudes permission

Revision ID: d2e3f4a5b6c7
Revises: d4e5f6a7b8c9
Create Date: 2026-07-26 02:15:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd2e3f4a5b6c7'
down_revision: Union[str, Sequence[str], None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("""
        INSERT INTO permisos (codigo, nombre, descripcion)
        VALUES ('solicitudes', 'Solicitudes', 'Acceso al buzón de solicitudes')
        ON CONFLICT (codigo) DO NOTHING
    """))
    conn.execute(sa.text("""
        INSERT INTO rol_permisos (rol_id, permiso_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permisos p ON p.codigo = 'solicitudes'
        WHERE r.nombre IN ('admin', 'vendedor')
        ON CONFLICT DO NOTHING
    """))


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("""
        DELETE FROM rol_permisos
        WHERE permiso_id IN (SELECT id FROM permisos WHERE codigo = 'solicitudes')
          AND rol_id IN (SELECT id FROM roles WHERE nombre IN ('admin', 'vendedor'))
    """))
