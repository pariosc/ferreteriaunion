import unittest
from decimal import Decimal
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import ANY, patch
from uuid import uuid4

from fastapi import HTTPException

from app.modules.inventory.router import (
    _ajuste_to_response,
    _aplicar_ajuste_inventario,
    obtener_ajuste,
)


class FakeWriteDb:
    def add(self, _value):
        return None

    def flush(self):
        return None


class FakeReadQuery:
    def __init__(self, value):
        self.value = value

    def options(self, *_args):
        return self

    def filter(self, *_args):
        return self

    def first(self):
        return self.value


class FakeReadDb:
    def __init__(self, value):
        self.value = value

    def query(self, _model):
        return FakeReadQuery(self.value)


class InventoryAdjustmentTests(unittest.TestCase):
    def setUp(self):
        self.almacen = SimpleNamespace(
            id=uuid4(),
            cuenta_admin_id=uuid4(),
            sucursal_id=uuid4(),
        )
        self.user = SimpleNamespace(id=uuid4())

    def test_non_finite_quantity_is_rejected_as_client_error(self):
        with patch("app.modules.inventory.router._generar_numero_ajuste", return_value="AJU-00001"), self.assertRaises(HTTPException) as ctx:
            _aplicar_ajuste_inventario(
                FakeWriteDb(),
                self.user,
                self.almacen,
                "merma",
                None,
                [{"producto_id": uuid4(), "cantidad_base": Decimal("NaN")}],
            )

        self.assertEqual(ctx.exception.status_code, 400)

    def test_duplicate_product_is_rejected(self):
        producto_id = uuid4()
        with patch("app.modules.inventory.router._generar_numero_ajuste", return_value="AJU-00001"), self.assertRaises(HTTPException) as ctx:
            _aplicar_ajuste_inventario(
                FakeWriteDb(),
                self.user,
                self.almacen,
                "merma",
                None,
                [
                    {"producto_id": producto_id, "cantidad_base": Decimal("0")},
                    {"producto_id": producto_id, "cantidad_base": Decimal("1"), "costo_unitario": Decimal("1")},
                ],
            )

        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("repetido", ctx.exception.detail)

    def test_list_response_reports_count_without_embedding_items(self):
        ajuste = SimpleNamespace(
            id=uuid4(),
            cuenta_admin_id=uuid4(),
            almacen_id=uuid4(),
            almacen=SimpleNamespace(nombre="Principal"),
            usuario_id=uuid4(),
            usuario=SimpleNamespace(nombre_completo="Administración"),
            sucursal_id=uuid4(),
            conteo_id=None,
            tipo_origen="manual",
            numero_operacion="AJU-00001",
            motivo="merma",
            observacion=None,
            estado="confirmado",
            creado_en=datetime.now(timezone.utc),
            confirmado_en=datetime.now(timezone.utc),
            items=[SimpleNamespace(), SimpleNamespace()],
        )

        response = _ajuste_to_response(ajuste, incluir_items=False)

        self.assertEqual(response.total_items, 2)
        self.assertEqual(response.items, [])

    def test_detail_checks_warehouse_scope_before_returning(self):
        ajuste = SimpleNamespace(almacen_id=uuid4())
        expected = SimpleNamespace(id=uuid4())
        with (
            patch("app.modules.inventory.router._require_module_action") as require_permission,
            patch("app.modules.inventory.router.assert_almacen_access") as assert_access,
            patch("app.modules.inventory.router._ajuste_to_response", return_value=expected),
        ):
            response = obtener_ajuste(uuid4(), FakeReadDb(ajuste), self.user)

        require_permission.assert_called_once()
        assert_access.assert_called_once_with(ANY, self.user, ajuste.almacen_id)
        self.assertIs(response, expected)


if __name__ == "__main__":
    unittest.main()
