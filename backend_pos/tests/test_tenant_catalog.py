import unittest
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.core.scope import assert_catalog_entity_access


class TenantCatalogTests(unittest.TestCase):
    def user(self, role="admin", cuenta_admin_id=None):
        return SimpleNamespace(
            rol=SimpleNamespace(nombre=role),
            cuenta_admin_id=cuenta_admin_id,
            sucursal_id=None,
        )

    def test_admin_a_can_access_own_catalog_entity(self):
        cuenta_a = UUID("10000000-0000-0000-0000-000000000001")
        entity = SimpleNamespace(cuenta_admin_id=cuenta_a)

        assert_catalog_entity_access(self.user(cuenta_admin_id=cuenta_a), entity, "producto")

    def test_admin_a_cannot_access_catalog_b(self):
        cuenta_a = UUID("10000000-0000-0000-0000-000000000001")
        cuenta_b = UUID("10000000-0000-0000-0000-000000000002")
        entity = SimpleNamespace(cuenta_admin_id=cuenta_b)

        with self.assertRaises(HTTPException) as ctx:
            assert_catalog_entity_access(self.user(cuenta_admin_id=cuenta_a), entity, "producto")

        self.assertEqual(ctx.exception.status_code, 403)

    def test_superadmin_can_access_catalog_entity(self):
        entity = SimpleNamespace(cuenta_admin_id=uuid4())

        assert_catalog_entity_access(self.user(role="superadmin", cuenta_admin_id=None), entity, "producto")

    def test_migration_contains_catalog_guardrails(self):
        from pathlib import Path

        text = Path("alembic/versions/n1a2b3c4d5e6_tenant_catalog_entities.py").read_text(encoding="utf-8")

        self.assertIn("uq_productos_cuenta_codigo", text)
        self.assertIn("uq_categorias_cuenta_nombre", text)
        self.assertIn("trg_validar_producto_catalogo_cuenta", text)
        self.assertIn("trg_validar_stock_producto_almacen_cuenta", text)
        self.assertIn("trg_validar_lote_item_producto_cuenta", text)
        self.assertIn("trg_validar_venta_catalogo_cuenta", text)
        self.assertIn("trg_validar_producto_componente_cuenta", text)


if __name__ == "__main__":
    unittest.main()
