import unittest
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException

from app.modules.inventory.router import _cantidades_base_compra


MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "o1a2b3c4d5e6_product_presentations_store_pricing.py"
GOODS_RECEIPT_MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "p1a2b3c4d5e6_goods_receipt_approval_workflow.py"


class ProductPresentationTests(unittest.TestCase):
    def test_presentacion_to_base_conversion(self):
        self.assertEqual(_cantidades_base_compra(Decimal("1"), Decimal("1"))[1], Decimal("1.000000"))
        self.assertEqual(_cantidades_base_compra(Decimal("2"), Decimal("100"))[1], Decimal("200.000000"))
        self.assertEqual(_cantidades_base_compra(Decimal("3"), Decimal("2000"))[1], Decimal("6000.000000"))

    def test_cantidad_presentacion_must_be_positive(self):
        with self.assertRaises(HTTPException):
            _cantidades_base_compra(Decimal("0"), Decimal("1"))
        with self.assertRaises(HTTPException):
            _cantidades_base_compra(Decimal("-1"), Decimal("1"))

    def test_migration_contains_required_guardrails(self):
        sql = MIGRATION.read_text()
        self.assertIn("ck_producto_presentaciones_factor_positive", sql)
        self.assertIn("ck_producto_presentaciones_base_factor_1", sql)
        self.assertIn("uq_producto_presentacion_base_activa", sql)
        self.assertIn("uq_producto_presentaciones_cuenta_barcode_activo", sql)
        self.assertIn("trg_validar_producto_presentacion_cuenta", sql)
        self.assertIn("trg_validar_sucursal_producto_cuenta", sql)
        self.assertIn("trg_validar_sucursal_presentacion_precio_cuenta", sql)
        self.assertIn("trg_validar_detalle_venta_presentacion_producto", sql)

    def test_inventory_router_contains_admin_endpoints(self):
        router = (Path(__file__).resolve().parents[1] / "app" / "modules" / "inventory" / "router.py").read_text()
        self.assertIn('@router.put("/productos/{producto_id}/presentaciones/{presentacion_id}"', router)
        self.assertIn('@router.get("/productos/{producto_id}/comercial")', router)
        self.assertIn('@router.post("/sucursal-productos"', router)
        self.assertIn('@router.post("/sucursal-presentacion-precios"', router)
        self.assertIn('catalogo_actualizado', router)
        self.assertIn('precios_actualizados', router)
        self.assertIn('_guardar_precio_presentacion', router)
        self.assertIn('HistorialPrecioPresentacion', router)
        self.assertIn('_require_module_action(current_user, ["inventario"], "editar"', router)

    def test_legacy_factor_is_inverted_for_legacy_sale_presentation(self):
        sql = MIGRATION.read_text()
        self.assertIn("(1 / factor_conversion::numeric)", sql)

    def test_goods_receipt_approval_migration_has_idempotency(self):
        sql = GOODS_RECEIPT_MIGRATION.read_text()
        self.assertIn('op.add_column("compras", sa.Column("origen_borrador_id"', sql)
        self.assertIn('op.create_unique_constraint("uq_compras_origen_borrador_id"', sql)
        self.assertIn('op.add_column("operacion_borradores", sa.Column("almacen_destino_id"', sql)
        self.assertIn('op.add_column("operacion_borradores", sa.Column("operacion_generada_id"', sql)

    def test_inventory_router_confirms_goods_receipt_from_draft(self):
        router = (Path(__file__).resolve().parents[1] / "app" / "modules" / "inventory" / "router.py").read_text()
        self.assertIn("def _confirmar_entrada_borrador", router)
        self.assertIn("models.Compra", router)
        self.assertIn("origen_borrador_id=borrador.id", router)
        self.assertIn("La presentación de", router)
        self.assertIn("almacen_destino_id requerido", router)


if __name__ == "__main__":
    unittest.main()
