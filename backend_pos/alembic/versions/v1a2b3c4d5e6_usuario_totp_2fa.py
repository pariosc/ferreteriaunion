"""usuario totp 2fa

Revision ID: v1a2b3c4d5e6
Revises: u1a2b3c4d5e6
Create Date: 2026-08-24 12:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "v1a2b3c4d5e6"
down_revision = "u1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usuarios", sa.Column("totp_secret", sa.String(length=64), nullable=True))
    op.add_column("usuarios", sa.Column("totp_habilitado", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("usuarios", sa.Column("totp_backup_codes", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("usuarios", "totp_backup_codes")
    op.drop_column("usuarios", "totp_habilitado")
    op.drop_column("usuarios", "totp_secret")
