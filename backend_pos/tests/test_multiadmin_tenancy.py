import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.core.scope import assert_almacen_access
from app.modules.inventory import models as inventory_models


class FakeQuery:
    def __init__(self, row):
        self.row = row

    def filter(self, *args, **kwargs):
        return self

    def outerjoin(self, *args, **kwargs):
        return self

    def first(self):
        return self.row


class FakeDb:
    def __init__(self, almacen, relacion=None):
        self.almacen = almacen
        self.relacion = relacion

    def query(self, model):
        if model is inventory_models.Almacen:
            return FakeQuery(self.almacen)
        return FakeQuery(self.relacion)


def user(role, cuenta_admin_id=None, sucursal_id=None):
    return SimpleNamespace(
        id=uuid4(),
        rol=SimpleNamespace(nombre=role),
        cuenta_admin_id=cuenta_admin_id,
        sucursal_id=sucursal_id,
    )


class MultiadminTenancyTests(unittest.TestCase):
    def test_admin_a_can_access_own_warehouse(self):
        cuenta_a = UUID("10000000-0000-0000-0000-000000000001")
        almacen = SimpleNamespace(id=uuid4(), cuenta_admin_id=cuenta_a, sucursal_id=uuid4())

        assert_almacen_access(FakeDb(almacen), user("admin", cuenta_a), almacen.id)

    def test_admin_a_cannot_access_admin_b_warehouse(self):
        cuenta_a = UUID("10000000-0000-0000-0000-000000000001")
        cuenta_b = UUID("10000000-0000-0000-0000-000000000002")
        almacen = SimpleNamespace(id=uuid4(), cuenta_admin_id=cuenta_b, sucursal_id=uuid4())

        with self.assertRaises(HTTPException) as ctx:
            assert_almacen_access(FakeDb(almacen), user("admin", cuenta_a), almacen.id)

        self.assertEqual(ctx.exception.status_code, 403)

    def test_vendor_can_access_shared_secondary_warehouse_in_own_store(self):
        cuenta_a = UUID("10000000-0000-0000-0000-000000000001")
        sucursal_a1 = UUID("20000000-0000-0000-0000-000000000001")
        sucursal_a2 = UUID("20000000-0000-0000-0000-000000000002")
        almacen_x = SimpleNamespace(id=uuid4(), cuenta_admin_id=cuenta_a, sucursal_id=sucursal_a1)
        relacion_a2 = SimpleNamespace(id=uuid4())

        assert_almacen_access(FakeDb(almacen_x, relacion_a2), user("vendedor", cuenta_a, sucursal_a2), almacen_x.id)

    def test_vendor_cannot_access_other_admin_warehouse(self):
        cuenta_a = UUID("10000000-0000-0000-0000-000000000001")
        cuenta_b = UUID("10000000-0000-0000-0000-000000000002")
        sucursal_a = UUID("20000000-0000-0000-0000-000000000001")
        almacen_b = SimpleNamespace(id=uuid4(), cuenta_admin_id=cuenta_b, sucursal_id=uuid4())

        with self.assertRaises(HTTPException) as ctx:
            assert_almacen_access(FakeDb(almacen_b), user("vendedor", cuenta_a, sucursal_a), almacen_b.id)

        self.assertEqual(ctx.exception.status_code, 403)

    def test_vendor_seed_does_not_include_stock_ajustar(self):
        seed_text = Path("app/core/seed.py").read_text(encoding="utf-8")
        vendedor_block = seed_text.split('{"nombre": "vendedor"', 1)[1].split('{"nombre": "superadmin"', 1)[0]

        self.assertNotIn('"stock_ajustar"', vendedor_block)

    def test_migration_assigns_existing_records_to_initial_cuenta(self):
        migration_text = Path("alembic/versions/l1a2b3c4d5e6_add_multiadmin_tenancy.py").read_text(encoding="utf-8")

        self.assertIn("UPDATE usuarios", migration_text)
        self.assertIn("UPDATE sucursales", migration_text)
        self.assertIn("UPDATE almacenes", migration_text)
        self.assertIn("INSERT INTO sucursal_almacenes", migration_text)


if __name__ == "__main__":
    unittest.main()
