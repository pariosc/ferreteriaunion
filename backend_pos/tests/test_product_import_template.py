import os
import unittest

os.environ.setdefault("DATABASE_URL", "postgresql://user:pass@localhost:5432/test")
os.environ.setdefault("SECRET_KEY", "test-secret")

from openpyxl import Workbook

from app.modules.inventory.router import (
    IMPORT_HEADERS,
    SIMPLE_IMPORT_COLUMNS,
    SIMPLE_IMPORT_KEYS,
    _agregar_hoja_instrucciones,
    _agregar_hoja_listas,
    _escribir_encabezados_import,
)


class ProductImportTemplateTests(unittest.TestCase):
    def build_workbook(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "Productos"
        _escribir_encabezados_import(ws, SIMPLE_IMPORT_COLUMNS)
        _agregar_hoja_instrucciones(wb, SIMPLE_IMPORT_COLUMNS)
        _agregar_hoja_listas(wb, ["Pinturas"], ["Proveedor Uno"])
        return wb

    def test_official_columns_include_stock_policy_and_active_state(self):
        self.assertEqual(IMPORT_HEADERS[:4], ["codigo", "nombre", "categoria", "proveedor"])
        self.assertIn("controlar_stock", IMPORT_HEADERS)
        self.assertIn("esta_activo", IMPORT_HEADERS)
        self.assertNotIn("stock", IMPORT_HEADERS, "el stock físico no se carga como atributo de producto")
        self.assertEqual(len(IMPORT_HEADERS), len(set(IMPORT_HEADERS)))

    def test_products_sheet_is_empty_and_simple(self):
        wb = self.build_workbook()
        self.assertEqual(wb.sheetnames, ["Productos", "Instrucciones", "Listas de la cuenta"])
        self.assertEqual(wb["Productos"].max_row, 1)
        self.assertEqual([cell.value for cell in wb["Productos"][1]], list(SIMPLE_IMPORT_KEYS))
        self.assertLess(len(SIMPLE_IMPORT_KEYS), len(IMPORT_HEADERS))

        fills = {cell.value: cell.fill.fgColor.rgb for cell in wb["Productos"][1]}
        self.assertEqual(fills["codigo"], "00DC2626")
        self.assertEqual(fills["nombre"], "00DC2626")
        self.assertEqual(fills["precio_venta"], "002563EB")

    def test_template_documents_safe_update_and_stock_rules(self):
        wb = self.build_workbook()
        instrucciones = "\n".join(
            str(cell.value or "")
            for row in wb["Instrucciones"].iter_rows()
            for cell in row
        )
        self.assertIn("celda opcional vacía conserva", instrucciones)
        self.assertIn("BORRAR", instrucciones)
        self.assertIn("No incluya stock físico", instrucciones)
        self.assertIn("esta_activo=false", instrucciones)
        self.assertIn("ROJO = obligatorio", instrucciones)

    def test_template_contains_excel_validations_and_account_lists(self):
        wb = self.build_workbook()
        self.assertGreaterEqual(len(wb["Productos"].data_validations.dataValidation), 3)
        listas = wb["Listas de la cuenta"]
        self.assertEqual(listas["A2"].value, "Pinturas")
        self.assertEqual(listas["B2"].value, "Proveedor Uno")
        self.assertEqual(listas["C2"].value, "true")
        self.assertEqual(listas["D2"].value, "unidad")


if __name__ == "__main__":
    unittest.main()
