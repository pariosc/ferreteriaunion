import os
import unittest
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "postgresql://user:pass@localhost:5432/test")
os.environ.setdefault("SECRET_KEY", "test-secret")

from app.modules.sales import schemas
from app.modules.sales.crud import _calcular_total_autoritativo
from app.modules.sales import models as sales_models
from app.modules.config.models import ConfiguracionSistema


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *args, **kwargs):
        return self

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None


class FakeDb:
    def __init__(self, productos, config=None):
        self.productos = productos
        self.config = config or []

    def query(self, model):
        if model is sales_models.Producto:
            return FakeQuery(self.productos)
        if model is ConfiguracionSistema:
            return FakeQuery(self.config)
        return FakeQuery([])


class SalesSecurityTests(unittest.TestCase):
    def test_sale_total_is_recalculated_from_database_price(self):
        producto_id = uuid4()
        detalle = schemas.DetalleVentaCreate(
            producto_id=producto_id,
            cantidad=Decimal("2"),
            costo_unitario=Decimal("1"),
            precio_unitario=Decimal("0.50"),
            subtotal=Decimal("1.00"),
        )
        producto = SimpleNamespace(
            id=producto_id,
            nombre="Producto seguro",
            esta_activo=True,
            precio_venta=Decimal("100.00"),
        )

        total_bruto, total = _calcular_total_autoritativo(
            FakeDb([producto]),
            [detalle],
            Decimal("0"),
            "bs",
            Decimal("0"),
        )

        self.assertEqual(total_bruto, Decimal("200.00"))
        self.assertEqual(total, Decimal("200.00"))
        self.assertEqual(detalle.precio_unitario, Decimal("100.00"))
        self.assertEqual(detalle.subtotal, Decimal("200.00"))


if __name__ == "__main__":
    unittest.main()
