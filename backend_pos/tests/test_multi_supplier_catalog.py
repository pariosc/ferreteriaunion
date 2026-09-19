import os
import unittest
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.modules.auth.models import CuentaAdmin
from app.modules.catalog.models import CatalogoProducto, ProveedorGlobal
from app.modules.catalog.router import _serialize
from app.modules.catalog.router import CATALOG_IMPORT_COLUMNS
from app.modules.inventory import models
from app.modules.inventory import schemas as inventory_schemas
from app.modules.inventory.router import _asegurar_producto_proveedor, _sync_producto_proveedores


class MultiSupplierContractTests(unittest.TestCase):
    def test_models_expose_referential_and_tenant_supplier_relations(self):
        self.assertIn("proveedor_global_id", CatalogoProducto.__table__.c)
        self.assertEqual(models.ProductoProveedor.__tablename__, "producto_proveedores")
        self.assertIn("proveedores_asignados", models.Producto.__mapper__.relationships)
        self.assertIn("proveedores", dir(models.Producto))

    def test_catalog_serializer_exposes_referential_supplier(self):
        proveedor_global = ProveedorGlobal(codigo="DIST-REF", nombre="Distribuidora Referencial", esta_activo=True)
        row = CatalogoProducto(
            nombre="Taladro",
            proveedor_global=proveedor_global,
            estado="pendiente",
            esta_activo=True,
        )
        result = _serialize(row)
        self.assertEqual(result["proveedor_global_nombre"], "Distribuidora Referencial")
        self.assertIn("proveedor", [column["key"] for column in CATALOG_IMPORT_COLUMNS])

    def test_migration_backfills_and_enforces_tenant_scope(self):
        text = Path("alembic/versions/g7a8b9c0d1e2_productos_multi_proveedor.py").read_text(encoding="utf-8")
        self.assertIn("producto_proveedores", text)
        self.assertIn("fk_producto_proveedores_producto_tenant", text)
        self.assertIn("fk_producto_proveedores_proveedor_tenant", text)
        self.assertIn("SELECT p.cuenta_admin_id, p.id, p.proveedor_id, true, true", text)
        self.assertIn("SET proveedor_id = NULL", text)
        self.assertIn("uq_producto_proveedores_principal_activo", text)


@unittest.skipUnless(os.getenv("RUN_DB_INTEGRATION") == "1", "requiere PostgreSQL temporal")
class MultiSupplierDatabaseTests(unittest.TestCase):
    def test_multiple_suppliers_keep_one_principal_and_reject_cross_tenant(self):
        db = SessionLocal()
        suffix = uuid4().hex[:10]
        try:
            cuenta = CuentaAdmin(nombre=f"Cuenta {suffix}", codigo=f"MP-{suffix}", esta_activo=True)
            otra_cuenta = CuentaAdmin(nombre=f"Otra {suffix}", codigo=f"OT-{suffix}", esta_activo=True)
            db.add_all([cuenta, otra_cuenta])
            db.flush()
            proveedor_a = models.Proveedor(cuenta_admin_id=cuenta.id, nombre=f"Proveedor A {suffix}", esta_activo=True)
            proveedor_b = models.Proveedor(cuenta_admin_id=cuenta.id, nombre=f"Proveedor B {suffix}", esta_activo=True)
            proveedor_ajeno = models.Proveedor(cuenta_admin_id=otra_cuenta.id, nombre=f"Ajeno {suffix}", esta_activo=True)
            db.add_all([proveedor_a, proveedor_b, proveedor_ajeno])
            db.flush()
            producto = models.Producto(
                cuenta_admin_id=cuenta.id,
                codigo=f"PROD-{suffix}",
                nombre="Producto multiproveedor",
                precio_compra=Decimal("10"),
                precio_venta=Decimal("15"),
                unidad="unidad",
                esta_activo=True,
            )
            db.add(producto)
            db.flush()

            _sync_producto_proveedores(db, producto, [
                {"proveedor_id": proveedor_a.id, "es_principal": True},
                {"proveedor_id": proveedor_b.id, "es_principal": False},
            ], proveedor_a.id)
            self.assertEqual(producto.proveedor_id, proveedor_a.id)
            relaciones = db.query(models.ProductoProveedor).filter_by(producto_id=producto.id).all()
            self.assertEqual(len(relaciones), 2)
            self.assertEqual(sum(1 for row in relaciones if row.es_principal), 1)

            _asegurar_producto_proveedor(db, producto, proveedor_b.id, Decimal("9.50"))
            self.assertEqual(producto.proveedor_id, proveedor_a.id)
            relacion_b = db.query(models.ProductoProveedor).filter_by(
                producto_id=producto.id,
                proveedor_id=proveedor_b.id,
            ).one()
            self.assertEqual(relacion_b.costo_referencial, Decimal("9.50"))
            serialized = inventory_schemas.ProductoProveedorAsignacion.model_validate(relacion_b)
            self.assertEqual(serialized.proveedor_nombre, proveedor_b.nombre)

            with self.assertRaises(HTTPException):
                _sync_producto_proveedores(db, producto, [
                    {"proveedor_id": proveedor_ajeno.id, "es_principal": True},
                ], proveedor_ajeno.id)

            nested = db.begin_nested()
            try:
                db.add(models.ProductoProveedor(
                    cuenta_admin_id=cuenta.id,
                    producto_id=producto.id,
                    proveedor_id=proveedor_ajeno.id,
                    es_principal=False,
                    esta_activo=True,
                ))
                with self.assertRaises(IntegrityError):
                    db.flush()
            finally:
                nested.rollback()
        finally:
            db.rollback()
            db.close()


if __name__ == "__main__":
    unittest.main()
