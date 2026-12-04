"""Flujo integral del centro de precios.

Se ejecuta contra un backend real definido por PRICE_CENTER_BASE_URL. Los datos
QA usan un prefijo único y se eliminan al finalizar, incluso si una aserción falla.
"""
import os
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.core.seed import seed_roles
from app.modules.auth.models import CuentaAdmin, Rol, Usuario
from app.modules.inventory import models
from tests.test_catalogo_integraciones_docker import RealHttpClient


def cleanup_price_center_fixture(prefix):
    """Elimina de forma explícita un fixture QA conservado para pruebas UI."""
    if not prefix.startswith("QAPRC_"):
        raise ValueError("Solo se permite limpiar fixtures con prefijo QAPRC_")

    db = SessionLocal()
    try:
        accounts = db.query(CuentaAdmin).filter(
            CuentaAdmin.codigo.in_([f"{prefix}_A", f"{prefix}_B"])
        ).all()
        if not accounts:
            return 0

        account_ids = [row.id for row in accounts]
        product_ids = [row[0] for row in db.query(models.Producto.id).filter(
            models.Producto.cuenta_admin_id.in_(account_ids)
        ).all()]
        branch_ids = [row[0] for row in db.query(models.Sucursal.id).filter(
            models.Sucursal.cuenta_admin_id.in_(account_ids)
        ).all()]
        warehouse_ids = [row[0] for row in db.query(models.Almacen.id).filter(
            models.Almacen.cuenta_admin_id.in_(account_ids)
        ).all()]
        lot_ids = [row[0] for row in db.query(models.Lote.id).filter(
            models.Lote.almacen_id.in_(warehouse_ids)
        ).all()]
        movement_rows = db.query(models.MovimientoStock.id, models.MovimientoStock.operacion_id).filter(
            models.MovimientoStock.almacen_id.in_(warehouse_ids)
        ).all()
        movement_ids = [row[0] for row in movement_rows]
        operation_ids = [row[1] for row in movement_rows if row[1] is not None]
        execute = lambda statement, **params: db.execute(text(statement), params)
        execute("DELETE FROM notificaciones WHERE usuario_id IN (SELECT id FROM usuarios WHERE cuenta_admin_id IN :ids)", ids=tuple(account_ids))
        execute("DELETE FROM pos_session_items WHERE session_id IN (SELECT id FROM pos_sessions WHERE usuario_id IN (SELECT id FROM usuarios WHERE cuenta_admin_id IN :ids))", ids=tuple(account_ids))
        execute("DELETE FROM pos_sessions WHERE usuario_id IN (SELECT id FROM usuarios WHERE cuenta_admin_id IN :ids)", ids=tuple(account_ids))
        execute("DELETE FROM sucursal_presentacion_precios WHERE cuenta_admin_id IN :ids", ids=tuple(account_ids))
        execute("DELETE FROM sucursal_productos WHERE cuenta_admin_id IN :ids", ids=tuple(account_ids))
        if movement_ids:
            execute("UPDATE movimientos_stock SET lote_item_id = NULL WHERE id IN :ids", ids=tuple(movement_ids))
        if product_ids:
            execute("DELETE FROM detalle_compras WHERE producto_id IN :ids", ids=tuple(product_ids))
        if lot_ids:
            execute("DELETE FROM lote_items WHERE lote_id IN :ids", ids=tuple(lot_ids))
            execute("DELETE FROM lotes WHERE id IN :ids", ids=tuple(lot_ids))
        if operation_ids:
            execute("DELETE FROM operaciones_secuencia WHERE operacion_id IN :ids", ids=tuple(operation_ids))
        if movement_ids:
            execute("DELETE FROM movimientos_stock WHERE id IN :ids", ids=tuple(movement_ids))
        execute("DELETE FROM compras WHERE almacen_id IN :ids", ids=tuple(warehouse_ids))
        execute("DELETE FROM stock WHERE almacen_id IN :ids", ids=tuple(warehouse_ids))
        if product_ids:
            execute("DELETE FROM historial_precios WHERE producto_id IN :ids", ids=tuple(product_ids))
        execute("DELETE FROM producto_presentaciones WHERE producto_id IN :ids", ids=tuple(product_ids))
        execute("DELETE FROM productos WHERE id IN :ids", ids=tuple(product_ids))
        execute("DELETE FROM categorias WHERE cuenta_admin_id IN :ids", ids=tuple(account_ids))
        execute("DELETE FROM proveedores WHERE cuenta_admin_id IN :ids", ids=tuple(account_ids))
        execute("DELETE FROM sucursal_almacenes WHERE almacen_id IN :ids", ids=tuple(warehouse_ids))
        execute("UPDATE sucursales SET almacen_principal_id = NULL WHERE id IN :ids", ids=tuple(branch_ids))
        execute("DELETE FROM almacenes WHERE id IN :ids", ids=tuple(warehouse_ids))
        execute("DELETE FROM usuarios WHERE cuenta_admin_id IN :ids", ids=tuple(account_ids))
        execute("DELETE FROM sucursales WHERE id IN :ids", ids=tuple(branch_ids))
        execute("DELETE FROM cuentas_admin WHERE id IN :ids", ids=tuple(account_ids))
        db.commit()
        return len(account_ids)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


class PriceCenterFlowTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_roles(self.db)
        self.prefix = os.getenv("PRICE_CENTER_PREFIX") or f"QAPRC_{uuid4().hex[:8]}"
        self.password = "PrecioSeguro123!"
        self.client = RealHttpClient(os.getenv("PRICE_CENTER_BASE_URL", "http://127.0.0.1:8015"))
        self._create_fixture()

    def tearDown(self):
        try:
            if os.getenv("PRICE_CENTER_KEEP") != "1":
                self._cleanup()
        finally:
            self.db.close()

    def _create_fixture(self):
        admin_role = self.db.query(Rol).filter(Rol.nombre == "admin").one()
        vendor_role = self.db.query(Rol).filter(Rol.nombre == "vendedor").one()
        p = self.prefix

        self.account_a = CuentaAdmin(nombre=f"{p} Cuenta A", codigo=f"{p}_A", esta_activo=True)
        self.account_b = CuentaAdmin(nombre=f"{p} Cuenta B", codigo=f"{p}_B", esta_activo=True)
        self.db.add_all([self.account_a, self.account_b])
        self.db.flush()

        self.branch_a = models.Sucursal(cuenta_admin_id=self.account_a.id, nombre=f"{p} Tienda Central", esta_activo=True)
        self.branch_a2 = models.Sucursal(cuenta_admin_id=self.account_a.id, nombre=f"{p} Tienda Sur", esta_activo=True)
        self.branch_b = models.Sucursal(cuenta_admin_id=self.account_b.id, nombre=f"{p} Tienda Secreta", esta_activo=True)
        self.db.add_all([self.branch_a, self.branch_a2, self.branch_b])
        self.db.flush()

        self.warehouses = []
        for branch, account, suffix in ((self.branch_a, self.account_a, "A"), (self.branch_a2, self.account_a, "A2"), (self.branch_b, self.account_b, "B")):
            warehouse = models.Almacen(cuenta_admin_id=account.id, sucursal_id=branch.id, nombre=f"{p} Almacén {suffix}", esta_activo=True)
            self.db.add(warehouse)
            self.db.flush()
            branch.almacen_principal_id = warehouse.id
            self.db.add(models.SucursalAlmacen(cuenta_admin_id=account.id, sucursal_id=branch.id, almacen_id=warehouse.id, es_principal=True, esta_activo=True))
            self.warehouses.append(warehouse)

        self.category = models.Categoria(cuenta_admin_id=self.account_a.id, nombre=f"{p} Pinturas")
        category_b = models.Categoria(cuenta_admin_id=self.account_b.id, nombre=f"{p} Privada")
        self.provider_a = models.Proveedor(cuenta_admin_id=self.account_a.id, nombre=f"{p} Proveedor A", esta_activo=True)
        provider_b = models.Proveedor(cuenta_admin_id=self.account_b.id, nombre=f"{p} Proveedor B", esta_activo=True)
        self.db.add_all([self.category, category_b, self.provider_a, provider_b])
        self.db.flush()

        self.paint = models.Producto(
            cuenta_admin_id=self.account_a.id, codigo=f"{p}-PINT", nombre=f"{p} Pintura",
            marca=f"{p} Marca Pinturas",
            categoria_id=self.category.id, proveedor_id=self.provider_a.id, precio_compra=Decimal("10"), precio_venta=Decimal("15"),
            precio_venta_minimo=Decimal("12"), margen_minimo_porcentaje=Decimal("20"),
            unidad="unidad", stock_minimo=0, controlar_stock=True, esta_activo=True,
        )
        self.nail = models.Producto(
            cuenta_admin_id=self.account_a.id, codigo=f"{p}-CLAV", nombre=f"{p} Clavo",
            categoria_id=self.category.id, precio_compra=Decimal("5"), precio_venta=Decimal("4"),
            margen_minimo_porcentaje=Decimal("10"), unidad="unidad", stock_minimo=0,
            controlar_stock=True, esta_activo=True,
        )
        self.secret = models.Producto(
            cuenta_admin_id=self.account_b.id, codigo=f"{p}-SECRET", nombre=f"{p} Secreto",
            categoria_id=category_b.id, proveedor_id=provider_b.id, precio_compra=Decimal("50"), precio_venta=Decimal("99"),
            margen_minimo_porcentaje=0, unidad="unidad", stock_minimo=0,
            controlar_stock=True, esta_activo=True,
        )
        self.db.add_all([self.paint, self.nail, self.secret])
        self.db.flush()

        self.paint_unit = self._presentation(self.paint, "Unidad", 1, True)
        self.paint_box = self._presentation(self.paint, "Caja x10", 10, False)
        self.nail_unit = self._presentation(self.nail, "Unidad", 1, True)
        self.secret_unit = self._presentation(self.secret, "Unidad", 1, True)

        for product in (self.paint, self.nail):
            for branch in (self.branch_a, self.branch_a2):
                self.db.add(models.SucursalProducto(
                    cuenta_admin_id=self.account_a.id, sucursal_id=branch.id,
                    producto_id=product.id, esta_habilitado_venta=True,
                ))
        self.db.add(models.SucursalProducto(
            cuenta_admin_id=self.account_b.id, sucursal_id=self.branch_b.id,
            producto_id=self.secret.id, esta_habilitado_venta=True,
        ))
        self.db.add_all([
            self._price(self.account_a, self.branch_a, self.paint_unit, "15", "12"),
            self._price(self.account_a, self.branch_a, self.nail_unit, "4", None),
            self._price(self.account_a, self.branch_a2, self.paint_unit, "20", "14"),
            self._price(self.account_b, self.branch_b, self.secret_unit, "99", "70"),
        ])
        now = datetime.now(timezone.utc)
        self._lot(self.warehouses[0], self.paint, "A-001", "8", "5", "2", now - timedelta(days=10))
        self._lot(self.warehouses[0], self.paint, "A-002", "12", "10", "10", now - timedelta(days=2))
        self._lot(self.warehouses[1], self.paint, "A2-001", "30", "4", "4", now - timedelta(days=1))
        self._lot(self.warehouses[2], self.secret, "B-SECRET", "99", "3", "3", now)

        self.admin = Usuario(
            nombre_usuario=f"{p}_admin", nombre_completo=f"{p} Admin",
            correo=f"{p.lower()}_admin@example.test", password_hash=get_password_hash(self.password),
            rol_id=admin_role.id, cuenta_admin_id=self.account_a.id,
            sucursal_id=self.branch_a.id, esta_activo=True,
        )
        self.vendor = Usuario(
            nombre_usuario=f"{p}_vendor", nombre_completo=f"{p} Vendedor",
            correo=f"{p.lower()}_vendor@example.test", password_hash=get_password_hash(self.password),
            rol_id=vendor_role.id, cuenta_admin_id=self.account_a.id,
            sucursal_id=self.branch_a.id, esta_activo=True,
        )
        self.db.add_all([self.admin, self.vendor])
        self.db.commit()

    def _lot(self, warehouse, product, number, cost, original, remaining, created):
        lot = models.Lote(
            almacen_id=warehouse.id, numero_lote=f"{self.prefix}-{number}",
            nota="Fixture centro de precios", esta_activo=True, creado_en=created,
        )
        self.db.add(lot)
        self.db.flush()
        self.db.add(models.LoteItem(
            lote_id=lot.id, producto_id=product.id, costo_unitario=Decimal(cost),
            cantidad_original=Decimal(original), cantidad_restante=Decimal(remaining),
        ))

    def _presentation(self, product, name, factor, base):
        row = models.ProductoPresentacion(
            producto_id=product.id, cuenta_admin_id=product.cuenta_admin_id, nombre=name,
            factor_unidad_base=factor, permite_compra=True, permite_venta=True,
            es_base=base, esta_activo=True,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def _price(self, account, branch, presentation, sale, minimum):
        return models.SucursalPresentacionPrecio(
            cuenta_admin_id=account.id, sucursal_id=branch.id,
            presentacion_id=presentation.id, precio_venta=Decimal(sale),
            precio_minimo=Decimal(minimum) if minimum is not None else None,
            esta_activo=True,
        )

    def _login(self, user):
        response = self.client.request(
            "POST", "/auth/login",
            data=f"username={user.nombre_usuario}&password={self.password}".encode(),
            content_type="application/x-www-form-urlencoded",
        )
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    def _center(self, headers, branch=None, **params):
        query = {
            "sucursal_id": str((branch or self.branch_a).id), "estado": "todos",
            "ordenar_por": "producto", "orden": "asc", "pagina": 1, "por_pagina": 10,
            **params,
        }
        from urllib.parse import urlencode
        return self.client.get(f"/inventory/precios/centro?{urlencode(query)}", headers=headers)

    def _update(self, headers, items):
        return self.client.post("/inventory/precios/centro/actualizar", headers=headers, json={"items": items})

    def _item(self, presentation, sale, minimum=None, active=True, branch=None):
        return {
            "sucursal_id": str((branch or self.branch_a).id),
            "presentacion_id": str(presentation.id), "precio_venta": sale,
            "precio_minimo": minimum, "esta_activo": active,
        }

    def test_full_price_center_flow(self):
        admin_headers = self._login(self.admin)
        vendor_headers = self._login(self.vendor)

        response = self._center(admin_headers)
        self.assertEqual(response.status_code, 200, response.text)
        center = response.json()
        self.assertEqual(center["total"], 3)
        self.assertEqual(center["resumen"], {
            "total": 3, "sin_precio": 1, "bajo_costo": 1,
            "margen_bajo": 1, "no_disponibles": 1,
        })
        self.assertNotIn(str(self.secret.id), {row["producto_id"] for row in center["items"]})
        box = next(row for row in center["items"] if row["presentacion_id"] == str(self.paint_box.id))
        self.assertEqual(box["costo"], 120)
        self.assertEqual(box["costo_promedio_global"], 100)
        self.assertEqual(box["costo_promedio_sucursal"], 113.3)
        self.assertEqual(box["costo_fifo"], 80)
        self.assertEqual(box["costo_ultimo"], 120)
        self.assertEqual(box["costo_maximo_vigente"], 120)
        self.assertEqual(box["costo_referencia_origen"], "mayor_promedio_ultimo")
        self.assertEqual(box["precio_sugerido_minimo"], 144)
        self.assertGreaterEqual(box["precio_sugerido_venta"], 144)
        self.assertGreaterEqual(box["margen_objetivo"], 20)
        self.assertEqual(box["proveedor_id"], str(self.provider_a.id))
        self.assertEqual(box["proveedor_nombre"], self.provider_a.nombre)
        self.assertEqual(box["marca"], self.paint.marca)

        by_provider = self._center(admin_headers, proveedor_id=str(self.provider_a.id))
        self.assertEqual(by_provider.status_code, 200, by_provider.text)
        self.assertEqual(by_provider.json()["total"], 2)
        without_provider = self._center(admin_headers, proveedor_id=str(uuid4()))
        self.assertEqual(without_provider.json()["total"], 0)
        by_brand = self._center(admin_headers, marca=self.paint.marca)
        self.assertEqual(by_brand.status_code, 200, by_brand.text)
        self.assertEqual(by_brand.json()["total"], 2)
        self.assertEqual({row["producto_id"] for row in by_brand.json()["items"]}, {str(self.paint.id)})

        lots = self.client.get(
            f"/inventory/precios/centro/lotes?sucursal_id={self.branch_a.id}&producto_id={self.paint.id}",
            headers=admin_headers,
        )
        self.assertEqual(lots.status_code, 200, lots.text)
        lot_data = lots.json()
        self.assertEqual([row["numero_lote"] for row in lot_data["items"]], [f"{self.prefix}-A-001", f"{self.prefix}-A-002"])
        self.assertEqual(lot_data["resumen"], {
            "costo_promedio_global": 10.0,
            "costo_promedio_sucursal": 11.33,
            "proximo_costo_fifo": 8.0,
            "ultimo_costo": 12.0,
            "costo_maximo_vigente": 12.0,
            "costo_referencia": 12.0,
            "stock_en_lotes": 12.0,
            "lotes_vigentes": 2,
            "lotes_totales": 2,
        })

        searched = self._center(admin_headers, q=self.paint.nombre)
        self.assertEqual(searched.status_code, 200, searched.text)
        self.assertEqual(searched.json()["total"], 2)
        searched_brand = self._center(admin_headers, q=self.paint.marca)
        self.assertEqual(searched_brand.json()["total"], 2)
        risk = self._center(admin_headers, estado="bajo_costo", ordenar_por="precio")
        self.assertEqual(risk.json()["total"], 1)
        self.assertEqual(risk.json()["items"][0]["producto_id"], str(self.nail.id))

        saved = self._update(admin_headers, [
            self._item(self.paint_unit, 18, 13), self._item(self.paint_box, 140, None),
        ])
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["actualizados"], 2)

        catalog = self.client.get(f"/sales/pos/catalogo?sucursal_id={self.branch_a.id}", headers=admin_headers)
        self.assertEqual(catalog.status_code, 200, catalog.text)
        paint_pos = next(row for row in catalog.json() if row["id"] == str(self.paint.id))
        self.assertEqual({p["nombre"]: p["precio_venta"] for p in paint_pos["presentaciones"]}, {"Unidad": 18.0, "Caja x10": 140.0})

        invalid = self._update(admin_headers, [
            self._item(self.paint_unit, 19, 13), self._item(self.paint_box, 100, 101),
        ])
        self.assertEqual(invalid.status_code, 400, invalid.text)
        self.db.expire_all()
        unit_price = self.db.query(models.SucursalPresentacionPrecio).filter_by(
            sucursal_id=self.branch_a.id, presentacion_id=self.paint_unit.id,
        ).one()
        self.assertEqual(unit_price.precio_venta, Decimal("18.00"), "el lote inválido no fue atómico")

        cleared = self._update(admin_headers, [self._item(self.paint_unit, 18, None)])
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.db.expire_all()
        self.assertIsNone(self.db.query(models.SucursalPresentacionPrecio).filter_by(
            sucursal_id=self.branch_a.id, presentacion_id=self.paint_unit.id,
        ).one().precio_minimo)

        self.assertEqual(self._center(admin_headers, branch=self.branch_b).status_code, 403)
        self.assertEqual(self.client.get(
            f"/inventory/precios/centro/lotes?sucursal_id={self.branch_b.id}&producto_id={self.secret.id}",
            headers=admin_headers,
        ).status_code, 403)
        self.assertEqual(self.client.get(
            f"/inventory/precios/centro/lotes?sucursal_id={self.branch_a.id}&producto_id={self.secret.id}",
            headers=admin_headers,
        ).status_code, 403)
        self.assertEqual(self._update(admin_headers, [self._item(
            self.secret_unit, 777, 70, branch=self.branch_b,
        )]).status_code, 403)
        self.assertEqual(self._update(vendor_headers, [self._item(self.paint_unit, 777)]).status_code, 403)
        self.db.expire_all()
        self.assertEqual(self.db.query(models.SucursalPresentacionPrecio).filter_by(
            sucursal_id=self.branch_b.id, presentacion_id=self.secret_unit.id,
        ).one().precio_venta, Decimal("99.00"))

    def test_center_ignores_active_lot_from_annulled_entry(self):
        headers = self._login(self.admin)
        movement = models.MovimientoStock(
            operacion_id=uuid4(), tipo="entrada", producto_id=self.paint.id,
            almacen_id=self.warehouses[0].id, cantidad=Decimal("50"),
            precio_compra=Decimal("1"), usuario_id=self.admin.id,
            anulado=True, anulado_en=datetime.now(timezone.utc),
            anulado_por=self.admin.id, anulado_motivo="QA: anulación",
            numero_operacion=f"{self.prefix}-ANULADA",
        )
        self.db.add(movement)
        self.db.flush()
        lot = models.Lote(
            almacen_id=self.warehouses[0].id, numero_lote=f"{self.prefix}-ANULADA",
            movimiento_id=movement.id, nota="Debe ignorarse", esta_activo=True,
        )
        self.db.add(lot)
        self.db.flush()
        item = models.LoteItem(
            lote_id=lot.id, producto_id=self.paint.id, costo_unitario=Decimal("1"),
            cantidad_original=Decimal("50"), cantidad_restante=Decimal("50"),
        )
        self.db.add(item)
        movement.lote_item_id = item.id
        self.db.commit()

        response = self.client.get(
            f"/inventory/precios/centro/lotes?sucursal_id={self.branch_a.id}&producto_id={self.paint.id}",
            headers=headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertNotIn(f"{self.prefix}-ANULADA", {row["numero_lote"] for row in data["items"]})
        self.assertEqual(data["resumen"]["stock_en_lotes"], 12.0)
        center = self._center(headers)
        self.assertEqual(center.status_code, 200, center.text)
        paint_box = next(row for row in center.json()["items"] if row["presentacion_id"] == str(self.paint_box.id))
        self.assertEqual(paint_box["costo_fifo"], 80)

        # El editor individual usa la misma fuente canónica que el Centro y el POS.
        direct_invalid = self.client.post(
            "/inventory/sucursal-presentacion-precios",
            headers=admin_headers,
            json=self._item(self.paint_box, 145, 146),
        )
        self.assertEqual(direct_invalid.status_code, 400, direct_invalid.text)
        direct_zero = self.client.post(
            "/inventory/sucursal-presentacion-precios",
            headers=admin_headers,
            json=self._item(self.paint_box, 0, None, active=True),
        )
        self.assertEqual(direct_zero.status_code, 400, direct_zero.text)
        direct_saved = self.client.post(
            "/inventory/sucursal-presentacion-precios",
            headers=admin_headers,
            json=self._item(self.paint_box, 145, 130),
        )
        self.assertEqual(direct_saved.status_code, 201, direct_saved.text)
        center_after_direct = self._center(admin_headers).json()
        box_after_direct = next(row for row in center_after_direct["items"] if row["presentacion_id"] == str(self.paint_box.id))
        self.assertEqual((box_after_direct["precio_venta"], box_after_direct["precio_minimo"]), (145.0, 130.0))
        catalog_after_direct = self.client.get(
            f"/sales/pos/catalogo?sucursal_id={self.branch_a.id}", headers=admin_headers,
        ).json()
        box_pos = next(
            presentation
            for product in catalog_after_direct if product["id"] == str(self.paint.id)
            for presentation in product["presentaciones"] if presentation["id"] == str(self.paint_box.id)
        )
        self.assertEqual((box_pos["precio_venta"], box_pos["precio_minimo"]), (145.0, 130.0))

        # El POS conserva un precio negociado por encima del precio de venta de referencia.
        pos_session = self.client.get(
            f"/sales/pos-session/active?sucursal_id={self.branch_a.id}&almacen_id={self.warehouses[0].id}",
            headers=vendor_headers,
        )
        self.assertEqual(pos_session.status_code, 200, pos_session.text)
        session_id = pos_session.json()["id"]
        cart = self.client.post(
            f"/sales/pos-session/{session_id}/items",
            headers=vendor_headers,
            json={
                "producto_id": str(self.paint.id),
                "presentacion_id": str(self.paint_box.id),
                "cantidad": 1,
                "precio_unitario": 145,
                "subtotal": 145,
            },
        )
        self.assertEqual(cart.status_code, 201, cart.text)
        cart_item = cart.json()["items"][0]
        negotiated = self.client.request(
            "PATCH",
            f"/sales/pos-session/{session_id}/items/{cart_item['id']}",
            headers=vendor_headers,
            json_body={"precio_unitario": 160, "version": cart.json()["version"]},
        )
        self.assertEqual(negotiated.status_code, 200, negotiated.text)
        self.assertEqual(float(negotiated.json()["items"][0]["precio_unitario"]), 160.0)
        self.assertEqual(float(negotiated.json()["items"][0]["subtotal"]), 160.0)

        # Si luego el mínimo sube por encima del negociado, el checkout obliga a actualizar.
        changed_while_in_cart = self._update(admin_headers, [self._item(self.paint_box, 180, 170)])
        self.assertEqual(changed_while_in_cart.status_code, 200, changed_while_in_cart.text)
        stale_checkout = self.client.post(
            f"/sales/pos-session/{session_id}/checkout",
            headers=vendor_headers,
            json={"version": negotiated.json()["version"]},
        )
        self.assertEqual(stale_checkout.status_code, 409, stale_checkout.text)
        self.assertIn("cambió", stale_checkout.text)

        history = self.client.get(
            f"/inventory/productos/{self.paint.id}/historial-precios-presentacion?sucursal_id={self.branch_a.id}",
            headers=admin_headers,
        )
        self.assertEqual(history.status_code, 200, history.text)
        self.assertTrue(any(row["origen"] == "presentaciones" for row in history.json()))

        legacy_write = self.client.put(
            f"/inventory/productos/{self.paint.id}", headers=admin_headers, json={"precio_venta": 999},
        )
        self.assertEqual(legacy_write.status_code, 409, legacy_write.text)

        new_branch = self.client.post(
            "/inventory/sucursales",
            headers=admin_headers,
            json={"nombre": f"{self.prefix} Nueva sin configurar"},
        )
        self.assertEqual(new_branch.status_code, 201, new_branch.text)
        commercial = self.client.get(
            f"/inventory/productos/{self.paint.id}/comercial", headers=admin_headers,
        ).json()
        relation = next(row for row in commercial["sucursal_productos"] if row["sucursal_id"] == new_branch.json()["id"])
        self.assertFalse(relation["esta_habilitado_venta"])

        print(f"PRICE_CENTER_FIXTURE={self.prefix};BRANCH={self.branch_a.id};USER={self.admin.nombre_usuario}")

    def _cleanup(self):
        self.db.close()
        cleanup_price_center_fixture(self.prefix)


if __name__ == "__main__":
    unittest.main()
