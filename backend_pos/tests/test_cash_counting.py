import unittest
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException

from app.modules.sales.crud import calcular_arqueo_efectivo


MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "z1a2b3c4d5e6_arqueo_efectivo_caja.py"


class CashCountingTests(unittest.TestCase):
    def test_calculates_bolivian_bills_and_coins(self):
        billetes, monedas, total = calcular_arqueo_efectivo({
            "billetes": {"200": 2, "100": 1, "50": 1, "20": 1, "10": 1},
            "monedas": {"5": 1, "2": 1, "1": 1, "0.50": 1, "0.20": 1, "0.10": 1},
        })
        self.assertEqual(billetes, Decimal("580"))
        self.assertEqual(monedas, Decimal("8.80"))
        self.assertEqual(total, Decimal("588.80"))

    def test_rejects_unknown_denomination(self):
        with self.assertRaises(HTTPException):
            calcular_arqueo_efectivo({"billetes": {"500": 1}, "monedas": {}})

    def test_rejects_negative_or_fractional_quantities(self):
        for invalid in (-1, 1.5, True):
            with self.subTest(invalid=invalid), self.assertRaises(HTTPException):
                calcular_arqueo_efectivo({"billetes": {"200": invalid}, "monedas": {}})

    def test_migration_creates_one_to_one_audit_record(self):
        sql = MIGRATION.read_text()
        self.assertIn('"arqueos_caja"', sql)
        self.assertIn('"uq_arqueos_caja_sesion_caja_id"', sql)
        self.assertIn('postgresql.JSONB', sql)


if __name__ == "__main__":
    unittest.main()
