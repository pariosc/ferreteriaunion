import os
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "postgresql://user:pass@localhost:5432/test")
os.environ.setdefault("SECRET_KEY", "test-secret")

from app.modules.sales import schemas
from fastapi import HTTPException

from app.modules.sales.crud import (
    _calcular_total_autoritativo,
    _preparar_detalles_autoritativos,
    _resolver_precio_negociado,
)
from app.modules.sales import models as sales_models
from app.modules.sales.router import _assert_orden_destino_same_sucursal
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
    def test_saved_quote_recipient_must_match_quote_branch_even_for_admin_flow(self):
        orden = SimpleNamespace(sucursal_id=uuid4())
        destino = SimpleNamespace(sucursal_id=uuid4())
        with self.assertRaises(HTTPException) as raised:
            _assert_orden_destino_same_sucursal(orden, destino)
        self.assertEqual(raised.exception.status_code, 403)

    def test_saved_quote_without_branch_cannot_be_sent(self):
        with self.assertRaises(HTTPException) as raised:
            _assert_orden_destino_same_sucursal(
                SimpleNamespace(sucursal_id=None),
                SimpleNamespace(sucursal_id=uuid4()),
            )
        self.assertEqual(raised.exception.status_code, 400)

    def test_saved_quote_accepts_recipient_from_same_branch(self):
        sucursal_id = uuid4()
        self.assertIsNone(_assert_orden_destino_same_sucursal(
            SimpleNamespace(sucursal_id=sucursal_id),
            SimpleNamespace(sucursal_id=sucursal_id),
        ))

    def test_negotiated_price_accepts_value_above_minimum(self):
        self.assertEqual(
            _resolver_precio_negociado("85", "70", "Producto"),
            Decimal("85.00"),
        )

    def test_negotiated_price_rejects_value_below_minimum(self):
        for price in ("69.99", "-1"):
            with self.subTest(price=price), self.assertRaises(HTTPException) as raised:
                _resolver_precio_negociado(price, "70", "Producto")
            self.assertEqual(raised.exception.status_code, 400)

    def test_price_can_exceed_reference_sale_price(self):
        self.assertEqual(
            _resolver_precio_negociado("130", "70", "Producto"),
            Decimal("130.00"),
        )

    def test_admin_can_sell_below_minimum(self):
        self.assertEqual(
            _resolver_precio_negociado("60", "70", "Producto", validar_minimo=False),
            Decimal("60.00"),
        )

    def test_authoritative_sale_detail_preserves_negotiated_price(self):
        product_id = uuid4()
        presentation_id = uuid4()
        detail = schemas.DetalleVentaCreate(
            producto_id=product_id,
            presentacion_id=presentation_id,
            cantidad=Decimal("2"),
            precio_unitario=Decimal("85"),
            subtotal=Decimal("1"),
        )
        product = SimpleNamespace(
            id=product_id,
            nombre="Producto",
            codigo="PROD-1",
            unidad="unidad",
        )
        presentation = SimpleNamespace(
            id=presentation_id,
            nombre="Unidad",
            factor_unidad_base=Decimal("1"),
        )

        with patch(
            "app.modules.sales.crud._resolver_item_comercial",
            return_value=(product, presentation, Decimal("100"), Decimal("70")),
        ):
            details, total = _preparar_detalles_autoritativos(None, [detail], uuid4())

        self.assertEqual(details[0].precio_unitario, Decimal("85.00"))
        self.assertEqual(details[0].subtotal, Decimal("170.00"))
        self.assertEqual(total, Decimal("170.00"))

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
        )

        self.assertEqual(total_bruto, Decimal("200.00"))
        self.assertEqual(total, Decimal("200.00"))
        self.assertEqual(detalle.precio_unitario, Decimal("100.00"))
        self.assertEqual(detalle.subtotal, Decimal("200.00"))


if __name__ == "__main__":
    unittest.main()
