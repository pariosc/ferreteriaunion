import unittest

from fastapi import HTTPException

from app.modules.inventory.barcodes import normalize_barcode
from app.modules.scanner.router import BarcodeEnvio, ScannerPairRequest
from app.main import app


class BarcodeContractTests(unittest.TestCase):
    def test_normalize_preserves_case_and_leading_zeroes(self):
        self.assertEqual(normalize_barcode("  0012AbC  "), "0012AbC")

    def test_empty_barcode_becomes_none(self):
        self.assertIsNone(normalize_barcode("   "))

    def test_control_characters_and_oversize_values_are_rejected(self):
        with self.assertRaises(HTTPException):
            normalize_barcode("ABC\n123")
        with self.assertRaises(HTTPException):
            normalize_barcode("A" * 51)

    def test_remote_payload_requires_session_and_safe_lengths(self):
        payload = BarcodeEnvio(barcode="001234", session_id="00000000-0000-0000-0000-000000000001")
        self.assertEqual(payload.barcode, "001234")
        with self.assertRaises(Exception):
            BarcodeEnvio(barcode="12", session_id="00000000-0000-0000-0000-000000000001")
        with self.assertRaises(Exception):
            ScannerPairRequest(pairing_code="123")

    def test_durable_scanner_routes_are_registered(self):
        paths = app.openapi()["paths"]
        self.assertIn("/scanner/sesiones", paths)
        self.assertIn("/scanner/sesiones/vincular", paths)
        self.assertIn("/scanner/sesiones/{session_id}/eventos", paths)
        self.assertIn("/scanner/eventos/{event_id}/confirmar", paths)


if __name__ == "__main__":
    unittest.main()
