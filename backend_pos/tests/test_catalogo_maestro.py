import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CatalogoMaestroTests(unittest.TestCase):
    def test_migration_is_additive_and_backfills_without_replacing_product_ids(self):
        text = (ROOT / "alembic" / "versions" / "aa1b2c3d4e5f_catalogo_maestro_productos.py").read_text(encoding="utf-8")
        self.assertIn('op.create_table(\n        "catalogo_productos"', text)
        self.assertIn('sa.Column("catalogo_producto_id"', text)
        self.assertIn('WHERE catalogo_producto_id IS NULL', text)
        self.assertNotIn('op.drop_table("productos")', text)
        self.assertNotIn('op.drop_column("productos", "id")', text)

    def test_catalog_code_migration_is_additive_and_unique(self):
        text = (ROOT / "alembic" / "versions" / "bd5e6f7a8b9c_catalogo_codigo_producto.py").read_text(encoding="utf-8")
        self.assertIn('op.add_column("catalogo_productos"', text)
        self.assertIn('sa.Column("codigo", sa.String(length=50), nullable=True)', text)
        self.assertIn('"uq_catalogo_productos_codigo"', text)
        self.assertIn("unique=True", text)
        self.assertIn('"ck_catalogo_productos_codigo_normalizado"', text)

    def test_catalog_router_has_tenant_and_superadmin_guards(self):
        text = (ROOT / "app" / "modules" / "catalog" / "router.py").read_text(encoding="utf-8")
        self.assertIn("assert_admin(current_user)", text)
        self.assertIn("assert_superadmin(current_user)", text)
        self.assertIn("assert_catalog_entity_access(current_user, producto, \"producto\")", text)
        self.assertIn("No se puede fusionar: una cuenta", text)

    def test_pos_catalog_does_not_expose_purchase_cost(self):
        text = (ROOT / "app" / "modules" / "sales" / "router.py").read_text(encoding="utf-8")
        pos_block = text.split("def _format_pos_catalog", 1)[1].split("@router.get(\"/pos/catalogo\")", 1)[0]
        self.assertNotIn('"precio_compra"', pos_block)
        self.assertNotIn('"costo"', pos_block)
        self.assertIn('"precio_venta"', pos_block)


if __name__ == "__main__":
    unittest.main()
