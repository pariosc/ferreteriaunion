"""add_dashboard_indexes

Revision ID: dca3a81df501
Revises: fc480934d148
Create Date: 2026-05-16 23:04:52.640826

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'dca3a81df501'
down_revision: Union[str, Sequence[str], None] = 'fc480934d148'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("idx_ventas_almacen_creado", "ventas", ["almacen_id", "creado_en"])
    op.create_index("idx_ventas_anulada", "ventas", ["anulada"],
                    postgresql_where=sa.text("anulada = false"))
    op.create_index("idx_ventas_cliente", "ventas", ["cliente_id"])
    op.create_index("idx_detalle_ventas_venta_id", "detalle_ventas", ["venta_id"])
    op.create_index("idx_detalle_ventas_producto_id", "detalle_ventas", ["producto_id"])
    op.create_index("idx_productos_categoria", "productos", ["categoria_id"])
    op.create_index("idx_productos_proveedor", "productos", ["proveedor_id"])


def downgrade() -> None:
    op.drop_index("idx_productos_proveedor", table_name="productos")
    op.drop_index("idx_productos_categoria", table_name="productos")
    op.drop_index("idx_detalle_ventas_producto_id", table_name="detalle_ventas")
    op.drop_index("idx_detalle_ventas_venta_id", table_name="detalle_ventas")
    op.drop_index("idx_ventas_cliente", table_name="ventas")
    op.drop_index("idx_ventas_anulada", table_name="ventas")
    op.drop_index("idx_ventas_almacen_creado", table_name="ventas")
