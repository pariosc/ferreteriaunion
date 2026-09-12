import io
import os
import unittest

os.environ.setdefault("DATABASE_URL", "postgresql://user:pass@localhost:5432/test")
os.environ.setdefault("SECRET_KEY", "test-secret")

from openpyxl import load_workbook

from app.modules.catalog.router import CATALOG_IMPORT_COLUMNS, _crear_plantilla_catalogo


class CatalogImportTemplateTests(unittest.TestCase):
    def setUp(self):
        buffer = io.BytesIO()
        _crear_plantilla_catalogo().save(buffer)
        buffer.seek(0)
        self.workbook = load_workbook(buffer)

    def test_marks_required_and_optional_columns(self):
        sheet = self.workbook["Catalogo"]
        headers = {cell.value: cell for cell in sheet[1]}

        self.assertEqual(list(headers), [meta["key"] for meta in CATALOG_IMPORT_COLUMNS])
        self.assertNotIn("id", headers)
        self.assertEqual(headers["codigo"].fill.fgColor.rgb, "00DC2626")
        self.assertIn("[OBLIGATORIO]", headers["codigo"].comment.text)
        self.assertEqual(headers["nombre"].fill.fgColor.rgb, "00DC2626")
        self.assertIn("[OBLIGATORIO]", headers["nombre"].comment.text)

        for key in ("marca", "descripcion", "codigo_barras_global", "imagen_url", "estado"):
            self.assertEqual(headers[key].fill.fgColor.rgb, "002563EB")
            self.assertIn("[OPCIONAL]", headers[key].comment.text)

    def test_instructions_explain_how_to_create_and_update(self):
        text = "\n".join(
            str(cell.value or "")
            for row in self.workbook["Instrucciones"].iter_rows()
            for cell in row
        )
        self.assertIn("ROJO = obligatorio. AZUL = opcional", text)
        self.assertIn("UUID interno se genera automáticamente", text)
        self.assertIn("Si codigo ya existe, se actualiza", text)
        self.assertIn("fila 2 es solo un ejemplo", text)

    def test_state_has_a_dropdown_with_supported_values(self):
        validations = self.workbook["Catalogo"].data_validations.dataValidation
        self.assertEqual(len(validations), 1)
        self.assertEqual(validations[0].formula1, '"pendiente,verificado,inactivo"')
        self.assertIn("G2:G10001", str(validations[0].sqref))


if __name__ == "__main__":
    unittest.main()
