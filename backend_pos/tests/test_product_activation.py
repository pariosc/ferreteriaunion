import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "postgresql://user:pass@localhost:5432/test")
os.environ.setdefault("SECRET_KEY", "test-secret")

from fastapi import BackgroundTasks

from app.core.websocket_manager import manager
from app.modules.inventory.product_state import (
    programar_eventos_estado_producto,
    set_producto_activo,
)


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT.parent / "frontend_pos" / "src" / "app"


class ProductActivationTests(unittest.TestCase):
    def test_change_state_preserves_inventory_data(self):
        product = SimpleNamespace(
            id=uuid4(),
            cuenta_admin_id=uuid4(),
            esta_activo=True,
            stock=500,
            history=["sale"],
        )

        self.assertTrue(set_producto_activo(product, False))
        self.assertFalse(product.esta_activo)
        self.assertEqual(product.stock, 500)
        self.assertEqual(product.history, ["sale"])
        self.assertFalse(set_producto_activo(product, False))
        self.assertTrue(set_producto_activo(product, True))

    def test_websocket_events_are_grouped_by_tenant_and_contain_ids(self):
        account_a, account_b = uuid4(), uuid4()
        products = [
            SimpleNamespace(id=uuid4(), cuenta_admin_id=account_a),
            SimpleNamespace(id=uuid4(), cuenta_admin_id=account_a),
            SimpleNamespace(id=uuid4(), cuenta_admin_id=account_b),
        ]
        tasks = BackgroundTasks()

        programar_eventos_estado_producto(tasks, products, False, uuid4())

        self.assertEqual(len(tasks.tasks), 2)
        for task in tasks.tasks:
            self.assertEqual(task.func, manager.broadcast_cuenta)
            self.assertEqual(task.args[1], "productos_estado_actualizado")
            payload = task.args[2]
            self.assertFalse(payload["esta_activo"])
            self.assertEqual(payload["actualizados"], len(payload["producto_ids"]))
            self.assertEqual(payload["cuenta_admin_id"], task.args[0])

    def test_pos_and_checkout_keep_authoritative_active_guards(self):
        pos_router = (ROOT / "app/modules/sales/router.py").read_text(encoding="utf-8")
        sales_crud = (ROOT / "app/modules/sales/crud.py").read_text(encoding="utf-8")
        self.assertIn("inv_models.Producto.esta_activo == True", pos_router)
        self.assertIn("if not producto.esta_activo", sales_crud)

    def test_all_product_state_entrypoints_use_central_policy(self):
        inventory_router = (ROOT / "app/modules/inventory/router.py").read_text(encoding="utf-8")
        catalog_router = (ROOT / "app/modules/catalog/router.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(inventory_router.count("set_producto_activo("), 4)
        self.assertIn("set_producto_activo(product", catalog_router)
        self.assertNotIn("Ajuste el stock a 0 antes de proceder", inventory_router.split('@router.patch("/productos/estado"', 1)[1].split('@router.get("/sugerencia-pedido"', 1)[0])

    def test_frontend_invalidates_cache_and_refreshes_open_pos(self):
        if not FRONTEND.exists():
            self.skipTest("El contenedor backend no incluye las fuentes Angular")
        sync_service = (FRONTEND / "services/product-state-sync.service.ts").read_text(encoding="utf-8")
        pos = (FRONTEND / "pages/venta-rapida/venta-rapida.ts").read_text(encoding="utf-8")
        self.assertIn("productos_estado_actualizado", sync_service)
        self.assertIn("invalidateMany(['productos', 'stock'])", sync_service)
        self.assertIn("onProductosEstadoActualizado", pos)
        self.assertIn("producto_ids", pos)

    def test_migration_enforces_non_null_default_and_tenant_index(self):
        migration = (ROOT / "alembic/versions/ab2c3d4e5f6a_harden_product_active_state.py").read_text(encoding="utf-8")
        self.assertIn("nullable=False", migration)
        self.assertIn('server_default=sa.text("true")', migration)
        self.assertIn("ix_productos_cuenta_activo", migration)


if __name__ == "__main__":
    unittest.main()
