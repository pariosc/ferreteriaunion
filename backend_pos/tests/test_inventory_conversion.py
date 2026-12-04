import unittest
from decimal import Decimal

from fastapi import HTTPException

from app.modules.inventory.router import _distribuir_cantidad_conversion, _normalizar_cantidad_conversion


class ConversionFifoDistributionTests(unittest.TestCase):
    def test_normalizes_quantities_to_stock_precision(self):
        self.assertEqual(_normalizar_cantidad_conversion(Decimal("1.234567")), Decimal("1.234567"))

    def test_rejects_quantities_below_stock_precision(self):
        with self.assertRaises(HTTPException):
            _normalizar_cantidad_conversion(Decimal("0.0000004"))

    def test_rejects_quantities_outside_stock_column_range(self):
        with self.assertRaises(HTTPException):
            _normalizar_cantidad_conversion(Decimal("1000000000000"))

    def test_distributes_output_proportionally_and_preserves_total(self):
        result = _distribuir_cantidad_conversion(
            Decimal("25"),
            [Decimal("0.2"), Decimal("0.3"), Decimal("0.5")],
            Decimal("1"),
        )

        self.assertEqual(result, [Decimal("5.000000"), Decimal("7.500000"), Decimal("12.500000")])
        self.assertEqual(sum(result), Decimal("25"))

    def test_last_fifo_layer_receives_rounding_remainder(self):
        result = _distribuir_cantidad_conversion(
            Decimal("1"),
            [Decimal("1"), Decimal("1"), Decimal("1")],
            Decimal("3"),
        )

        self.assertEqual(sum(result), Decimal("1"))
        self.assertEqual(result[-1], Decimal("0.333334"))

    def test_rejects_result_too_small_to_represent_all_fifo_layers(self):
        with self.assertRaises(HTTPException) as error:
            _distribuir_cantidad_conversion(
                Decimal("0.000001"),
                [Decimal("1"), Decimal("1")],
                Decimal("2"),
            )

        self.assertEqual(error.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
