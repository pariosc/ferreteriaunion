import io
import unittest
from unittest.mock import MagicMock
from pathlib import Path

from openpyxl import load_workbook

from app.modules.catalog import router as catalog_router
from app.modules.catalog.models import CategoriaGlobal, CatalogoProducto
from app.modules.catalog.schemas import CategoriaGlobalSyncRequest
from app.modules.inventory.models import Categoria


class GlobalTaxonomyTests(unittest.TestCase):
    def test_models_expose_global_taxonomy_relationships(self):
        self.assertEqual(CategoriaGlobal.__tablename__, "categorias_globales")
        self.assertIn("categoria_global_id", Categoria.__table__.c)
        self.assertIn("categoria_global_id", CatalogoProducto.__table__.c)
        self.assertIn("categoria_global", CatalogoProducto.__mapper__.relationships)

    def test_sync_contract_defaults_to_safe_mode(self):
        request = CategoriaGlobalSyncRequest()
        self.assertTrue(request.solo_sin_clasificar)
        self.assertFalse(request.aplicar)
        self.assertTrue(any(route.path.endswith("/categorias-globales/sincronizar") for route in catalog_router.router.routes))

    def test_migration_has_tenant_mapping_and_depth_guard(self):
        path = Path("alembic/versions/d3e4f5a6b7c8_add_global_catalog_taxonomy.py")
        text = path.read_text(encoding="utf-8")
        self.assertIn("categorias_globales", text)
        self.assertIn("categoria_global_id", text)
        self.assertIn("trg_validar_categoria_global_jerarquia", text)
        self.assertIn("nivel IN (0, 1)", text)

    def test_category_template_uses_names_and_hides_optional_internal_code(self):
        buffer = io.BytesIO()
        catalog_router._crear_plantilla_categorias_globales().save(buffer)
        buffer.seek(0)
        workbook = load_workbook(buffer)
        sheet = workbook["CategoriasGlobales"]
        headers = [cell.value for cell in sheet[1]]

        self.assertEqual(headers[0:2], ["nombre", "categoria_padre"])
        self.assertIn("codigo", headers)
        code_letter = sheet.cell(row=1, column=headers.index("codigo") + 1).column_letter
        self.assertTrue(sheet.column_dimensions[code_letter].hidden)
        self.assertEqual(sheet.max_row, 1)

        code_meta = next(item for item in catalog_router.GLOBAL_CATEGORY_IMPORT_COLUMNS if item["key"] == "codigo")
        self.assertFalse(code_meta["obligatoria"])

    def test_category_name_normalization_ignores_accents_case_and_spacing(self):
        self.assertEqual(
            catalog_router._normalize_category_name("  HERRAMÍENTAS   Eléctricas "),
            "herramientas electricas",
        )

    def test_generated_subcategory_code_does_not_repeat_parent_name(self):
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = None
        code = catalog_router._generar_codigo_categoria_global(
            db,
            "Herramientas eléctricas",
            padre_id=MagicMock(),
        )
        self.assertEqual(code, "HERRAMIENTAS-ELECTRICAS")


if __name__ == "__main__":
    unittest.main()
