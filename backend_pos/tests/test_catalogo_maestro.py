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

    def test_inventory_movements_and_barcode_are_tenant_scoped(self):
        text = (ROOT / "app" / "modules" / "inventory" / "router.py").read_text(encoding="utf-8")
        movements = text.split('@router.get("/movimientos",', 1)[1].split('# === REGISTRAR ENTRADA', 1)[0]
        barcode = text.split('def generar_codigo_barras', 1)[1].split('@router.get("/productos/exportar")', 1)[0]
        self.assertNotIn("elif not is_admin(current_user):", movements)
        self.assertIn("elif not is_superadmin(current_user):", movements)
        self.assertIn('_require_module_action(current_user, ["inventario"], "editar"', barcode)
        self.assertIn("_assert_producto_access(current_user, producto)", barcode)

    def test_private_catalog_import_validates_tenant_relations(self):
        text = (ROOT / "app" / "modules" / "catalog" / "router.py").read_text(encoding="utf-8")
        block = text.split('def importar_configuracion_cuenta', 1)[1].split('@router.get("/productos/plantilla")', 1)[0]
        self.assertIn("model.cuenta_admin_id == cuenta_id", block)
        self.assertIn("no pertenece a esta cuenta", block)
        self.assertNotIn("'precio_venta': 'precio_venta'", block)
        self.assertNotIn("'precio_venta_minimo': 'precio_venta_minimo'", block)


if __name__ == "__main__":
    unittest.main()
