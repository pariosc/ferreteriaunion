"""Prueba de integración de la plantilla de productos contra PostgreSQL."""

import io
import unittest
import uuid
from decimal import Decimal

from fastapi import BackgroundTasks, UploadFile
from openpyxl import Workbook
from sqlalchemy.exc import OperationalError

from app.core.database import SessionLocal
from app.modules.auth.models import Rol, Usuario
from app.modules.catalog.models import CatalogoProducto
from app.modules.inventory import models
from app.modules.inventory.router import importar_productos_excel


class ProductImportIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.user = None
        self.db = SessionLocal()
        try:
            self.user = self.db.query(Usuario).join(Rol).filter(
                Rol.nombre == "admin",
                Usuario.cuenta_admin_id.isnot(None),
            ).first()
        except OperationalError as exc:
            self.db.close()
            self.skipTest(f"PostgreSQL de integración no disponible: {exc.orig}")
        if not self.user:
            self.skipTest("La base de pruebas no tiene un administrador de cuenta")
        self.codigo = f"QAIMP-{uuid.uuid4().hex[:10]}"
        self.nombre = f"Producto importación {self.codigo}"

    def tearDown(self):
        try:
            self.db.rollback()
            producto = self.db.query(models.Producto).filter(
                models.Producto.cuenta_admin_id == self.user.cuenta_admin_id,
                models.Producto.codigo == self.codigo,
            ).first() if self.user else None
            if producto:
                catalogo_id = producto.catalogo_producto_id
                self.db.query(models.HistorialPrecio).filter(
                    models.HistorialPrecio.producto_id == producto.id
                ).delete(synchronize_session=False)
                self.db.delete(producto)
                self.db.flush()
                if catalogo_id:
                    vinculos = self.db.query(models.Producto.id).filter(
                        models.Producto.catalogo_producto_id == catalogo_id
                    ).first()
                    if not vinculos:
                        catalogo = self.db.query(CatalogoProducto).filter(CatalogoProducto.id == catalogo_id).first()
                        if catalogo:
                            self.db.delete(catalogo)
                self.db.commit()
        finally:
            self.db.close()

    @staticmethod
    def xlsx(headers, rows, *, products_is_active=True):
        wb = Workbook()
        if products_is_active:
            ws = wb.active
            ws.title = "Productos"
        else:
            wb.active.title = "Ejemplos"
            ws = wb.create_sheet("Productos")
        ws.append(headers)
        for row in rows:
            ws.append(row)
        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()

    def importar(self, payload):
        upload = UploadFile(
            file=io.BytesIO(payload),
            filename="productos.xlsx",
            size=len(payload),
        )
        return importar_productos_excel(
            background_tasks=BackgroundTasks(),
            file=upload,
            db=self.db,
            current_user=self.user,
        )

    def producto(self):
        self.db.expire_all()
        return self.db.query(models.Producto).filter(
            models.Producto.cuenta_admin_id == self.user.cuenta_admin_id,
            models.Producto.codigo == self.codigo,
        ).one()

    def test_create_safe_update_validation_clear_and_state(self):
        created = self.importar(self.xlsx(
            ["codigo", "nombre", "precio_compra", "precio_venta", "stock_minimo", "controlar_stock", "precio_venta_minimo"],
            [[self.codigo, self.nombre, 12.5, 20, 3, False, 18]],
            products_is_active=False,
        ))
        self.assertEqual(created["creados"], 1)
        producto = self.producto()
        self.assertEqual(producto.precio_compra, Decimal("12.50"))
        self.assertEqual(producto.precio_venta, Decimal("20.00"))
        self.assertFalse(producto.controlar_stock)
        self.assertTrue(producto.esta_activo)

        # Las celdas/columnas opcionales ausentes conservan los valores.
        updated = self.importar(self.xlsx(
            ["codigo", "nombre"],
            [[self.codigo, self.nombre]],
        ))
        self.assertEqual(updated["actualizados"], 1)
        producto = self.producto()
        self.assertEqual(producto.precio_compra, Decimal("12.50"))
        self.assertEqual(producto.precio_venta, Decimal("20.00"))
        self.assertEqual(producto.stock_minimo, Decimal("3.000"))

        # Una fila inválida se rechaza y no convierte el precio a cero.
        invalid = self.importar(self.xlsx(
            ["codigo", "nombre", "precio_venta"],
            [[self.codigo, self.nombre, -1]],
        ))
        self.assertEqual(invalid["total_errores"], 1)
        self.assertEqual(self.producto().precio_venta, Decimal("20.00"))

        # BORRAR limpia campos anulables y esta_activo usa la política central.
        changed = self.importar(self.xlsx(
            ["codigo", "nombre", "precio_venta_minimo", "esta_activo"],
            [[self.codigo, self.nombre, "BORRAR", False]],
        ))
        self.assertEqual(changed["actualizados"], 1)
        producto = self.producto()
        self.assertIsNone(producto.precio_venta_minimo)
        self.assertFalse(producto.esta_activo)


if __name__ == "__main__":
    unittest.main()
