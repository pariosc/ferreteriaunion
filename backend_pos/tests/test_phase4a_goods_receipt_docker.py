import json
import os
import unittest
from decimal import Decimal
from uuid import UUID
from uuid import uuid4
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.modules.auth.models import CuentaAdmin, Permiso, Rol, Usuario
from app.modules.inventory import models


class HttpResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text

    def json(self):
        return json.loads(self.text) if self.text else None


class RealHttpClient:
    def __init__(self, base_url=None):
        self.base_url = (base_url or os.getenv("TEST_API_BASE_URL", "http://127.0.0.1:8000")).rstrip("/")

    def request(self, method, path, headers=None, json_body=None):
        data = None
        req_headers = {"Content-Type": "application/json"}
        if headers:
            req_headers.update(headers)
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
        req = Request(f"{self.base_url}{path}", data=data, headers=req_headers, method=method)
        try:
            with urlopen(req, timeout=30) as resp:
                return HttpResponse(resp.status, resp.read().decode("utf-8"))
        except HTTPError as exc:
            return HttpResponse(exc.code, exc.read().decode("utf-8"))

    def post(self, path, headers=None, json=None):
        return self.request("POST", path, headers=headers, json_body=json)

    def put(self, path, headers=None, json=None):
        return self.request("PUT", path, headers=headers, json_body=json)

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)


class Phase4AGoodsReceiptDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QA4A_{uuid4().hex[:10]}"
        self.client = RealHttpClient()
        self.summary = {}
        self.created = {
            "borradores": [],
            "compras": [],
            "productos": [],
            "presentaciones": [],
            "proveedores": [],
            "almacenes": [],
            "sucursales": [],
            "cuentas": [],
            "usuarios": [],
            "roles": [],
        }
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("PHASE4A_DOCKER_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

    def _perm(self, code):
        perm = self.db.query(Permiso).filter(Permiso.codigo == code).first()
        self.assertIsNotNone(perm, code)
        return perm

    def _role(self, name, perms):
        role = Rol(nombre=f"{self.prefix}_{name}", descripcion="QA Fase 4A")
        role.permisos = [self._perm(p) for p in perms]
        self.db.add(role)
        self.db.flush()
        self.created["roles"].append(role.id)
        return role

    def _token(self, user):
        return {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}

    def _setup_base_data(self):
        admin_role = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        if not admin_role:
            admin_role = Rol(nombre="admin", descripcion="QA Fase 4A admin")
            admin_role.permisos = [self._perm(p) for p in ["operaciones", "inventario", "stock_ajustar", "editar"]]
            self.db.add(admin_role)
            self.db.flush()
            self.created["roles"].append(admin_role.id)
        vendor_role = self._role("vendedor", ["operaciones"])

        self.cuenta_a = CuentaAdmin(nombre=f"{self.prefix} Cuenta A", codigo=f"{self.prefix}_A", esta_activo=True)
        self.cuenta_b = CuentaAdmin(nombre=f"{self.prefix} Cuenta B", codigo=f"{self.prefix}_B", esta_activo=True)
        self.db.add_all([self.cuenta_a, self.cuenta_b])
        self.db.flush()
        self.created["cuentas"].extend([self.cuenta_a.id, self.cuenta_b.id])

        self.suc_a = models.Sucursal(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Sucursal A")
        self.suc_b = models.Sucursal(cuenta_admin_id=self.cuenta_b.id, nombre=f"{self.prefix} Sucursal B")
        self.db.add_all([self.suc_a, self.suc_b])
        self.db.flush()
        self.created["sucursales"].extend([self.suc_a.id, self.suc_b.id])

        self.alm_a = models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Principal A")
        self.alm_a_sec = models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Secundario A")
        self.alm_b = models.Almacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, nombre=f"{self.prefix} Principal B")
        self.db.add_all([self.alm_a, self.alm_a_sec, self.alm_b])
        self.db.flush()
        self.created["almacenes"].extend([self.alm_a.id, self.alm_a_sec.id, self.alm_b.id])
        self.suc_a.almacen_principal_id = self.alm_a.id
        self.suc_b.almacen_principal_id = self.alm_b.id
        self.db.add_all([
            models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.alm_a.id, es_principal=True),
            models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.alm_a_sec.id, es_principal=False),
            models.SucursalAlmacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, almacen_id=self.alm_b.id, es_principal=True),
        ])

        self.prov_a = models.Proveedor(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Proveedor A")
        self.prov_b = models.Proveedor(cuenta_admin_id=self.cuenta_b.id, nombre=f"{self.prefix} Proveedor B")
        self.db.add_all([self.prov_a, self.prov_b])
        self.db.flush()
        self.created["proveedores"].extend([self.prov_a.id, self.prov_b.id])

        self.prod_a = models.Producto(
            cuenta_admin_id=self.cuenta_a.id,
            codigo=f"{self.prefix}_PROD_A",
            nombre=f"{self.prefix} Producto A",
            proveedor_id=self.prov_a.id,
            precio_compra=Decimal("0.40"),
            precio_venta=Decimal("1.00"),
            unidad="unidad",
            stock_minimo=Decimal("0"),
            controlar_stock=True,
            equivalencia_litros=Decimal("1"),
        )
        self.prod_b = models.Producto(
            cuenta_admin_id=self.cuenta_b.id,
            codigo=f"{self.prefix}_PROD_B",
            nombre=f"{self.prefix} Producto B",
            proveedor_id=self.prov_b.id,
            precio_compra=Decimal("0.40"),
            precio_venta=Decimal("1.00"),
            unidad="unidad",
            stock_minimo=Decimal("0"),
            controlar_stock=True,
            equivalencia_litros=Decimal("1"),
        )
        self.db.add_all([self.prod_a, self.prod_b])
        self.db.flush()
        self.created["productos"].extend([self.prod_a.id, self.prod_b.id])

        self.base_a = models.ProductoPresentacion(producto_id=self.prod_a.id, cuenta_admin_id=self.cuenta_a.id, nombre="Unidad", factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True)
        self.bolsa_a = models.ProductoPresentacion(producto_id=self.prod_a.id, cuenta_admin_id=self.cuenta_a.id, nombre="Bolsa", factor_unidad_base=Decimal("100"), permite_compra=True, permite_venta=True)
        self.no_compra_a = models.ProductoPresentacion(producto_id=self.prod_a.id, cuenta_admin_id=self.cuenta_a.id, nombre="No compra", factor_unidad_base=Decimal("5"), permite_compra=False, permite_venta=True)
        self.base_b = models.ProductoPresentacion(producto_id=self.prod_b.id, cuenta_admin_id=self.cuenta_b.id, nombre="Unidad B", factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True)
        self.bolsa_b = models.ProductoPresentacion(producto_id=self.prod_b.id, cuenta_admin_id=self.cuenta_b.id, nombre="Bolsa B", factor_unidad_base=Decimal("100"), permite_compra=True, permite_venta=True)
        self.db.add_all([self.base_a, self.bolsa_a, self.no_compra_a, self.base_b, self.bolsa_b])
        self.db.flush()
        self.created["presentaciones"].extend([self.base_a.id, self.bolsa_a.id, self.no_compra_a.id, self.base_b.id, self.bolsa_b.id])

        self.admin_a = Usuario(nombre_usuario=f"{self.prefix}_admin_a", correo=f"{self.prefix}_admin_a@example.test", password_hash=get_password_hash("secret"), rol_id=admin_role.id, cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True)
        self.admin_b = Usuario(nombre_usuario=f"{self.prefix}_admin_b", correo=f"{self.prefix}_admin_b@example.test", password_hash=get_password_hash("secret"), rol_id=admin_role.id, cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, esta_activo=True)
        self.vendor_a = Usuario(nombre_usuario=f"{self.prefix}_vendor_a", correo=f"{self.prefix}_vendor_a@example.test", password_hash=get_password_hash("secret"), rol_id=vendor_role.id, cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True)
        self.vendor_b = Usuario(nombre_usuario=f"{self.prefix}_vendor_b", correo=f"{self.prefix}_vendor_b@example.test", password_hash=get_password_hash("secret"), rol_id=vendor_role.id, cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True)
        self.db.add_all([self.admin_a, self.admin_b, self.vendor_a, self.vendor_b])
        self.db.flush()
        self.created["usuarios"].extend([self.admin_a.id, self.admin_b.id, self.vendor_a.id, self.vendor_b.id])

        self.db.add(models.Stock(producto_id=self.prod_a.id, almacen_id=self.alm_a.id, cantidad=Decimal("100")))
        self.db.commit()

        self.h_admin_a = self._token(self.admin_a)
        self.h_admin_b = self._token(self.admin_b)
        self.h_vendor_a = self._token(self.vendor_a)
        self.h_vendor_b = self._token(self.vendor_b)

    def _item(self, producto=None, presentacion=None, cantidad="10", costo="50", factor="100"):
        producto = producto or self.prod_a
        presentacion = presentacion or self.bolsa_a
        return {
            "id": str(uuid4()),
            "producto_id": str(producto.id),
            "presentacion_id": str(presentacion.id),
            "presentacion_nombre": presentacion.nombre,
            "factor_unidad_base": float(Decimal(str(factor))),
            "codigo": producto.codigo,
            "nombre": producto.nombre,
            "cantidad": float(Decimal(str(cantidad))),
            "cantidad_presentacion": float(Decimal(str(cantidad))),
            "precio_compra": float(Decimal(str(costo))),
            "precio_venta": 1,
        }

    def _payload(self, **kw):
        payload = {
            "proveedor_id": str(kw.get("proveedor", self.prov_a).id),
            "numero_factura": kw.get("factura", f"{self.prefix}-FAC-{uuid4().hex[:6]}"),
            "observaciones": kw.get("nota", f"{self.prefix} entrada preliminar"),
            "actualizar_precios": False,
            "crear_lote": True,
            "items": kw.get("items", [self._item()]),
        }
        if kw.get("almacen_id"):
            payload["almacen_id"] = str(kw["almacen_id"])
        return payload

    def _create_draft(self, payload=None, headers=None, send=True, expected=201):
        payload = payload or self._payload()
        res = self.client.post("/inventory/operacion-borradores", headers=headers or self.h_vendor_a, json={"tipo_operacion": "entrada", "titulo": f"{self.prefix} draft", "payload": payload, "estado": "borrador"})
        self.assertEqual(res.status_code, expected, res.text)
        if expected != 201:
            return res
        draft = res.json()
        self.created["borradores"].append(UUID(draft["id"]))
        if send:
            res = self.client.post(f"/inventory/operacion-borradores/{draft['id']}/enviar", headers=headers or self.h_vendor_a, json={})
            self.assertEqual(res.status_code, 200, res.text)
            draft = res.json()
        return draft

    def _approve(self, draft_id, almacen=None, headers=None, payload_confirmado=None):
        body = {"respuesta": "QA aprobado", "almacen_destino_id": str((almacen or self.alm_a).id)}
        if payload_confirmado is not None:
            body["payload_confirmado"] = payload_confirmado
        return self.client.post(f"/inventory/operacion-borradores/{draft_id}/aprobar", headers=headers or self.h_admin_a, json=body)

    def _stock(self, almacen=None, producto=None):
        stock = self.db.query(models.Stock).filter_by(producto_id=(producto or self.prod_a).id, almacen_id=(almacen or self.alm_a).id).first()
        return Decimal(str(stock.cantidad if stock else 0))

    def _counts_for_draft(self, draft_id):
        compra = self.db.query(models.Compra).filter(models.Compra.origen_borrador_id == draft_id).first()
        if not compra:
            return {"compras": 0, "detalles": 0, "lotes": 0, "lote_items": 0, "movimientos": 0}
        detalle_count = self.db.query(models.DetalleCompra).filter(models.DetalleCompra.compra_id == compra.id).count()
        lote_item_count = self.db.query(models.LoteItem).filter(models.LoteItem.compra_id == compra.id).count()
        mov_count = self.db.query(models.MovimientoStock).filter(models.MovimientoStock.lote_item_id.in_(self.db.query(models.LoteItem.id).filter(models.LoteItem.compra_id == compra.id))).count()
        lote_count = self.db.query(models.Lote).filter(models.Lote.items.any(models.LoteItem.compra_id == compra.id)).count()
        return {"compras": 1, "detalles": detalle_count, "lotes": lote_count, "lote_items": lote_item_count, "movimientos": mov_count}

    def test_phase4a_real_docker_flow(self):
        self.assertEqual(self._stock(), Decimal("100.000000"))

        draft = self._create_draft()
        self.db.expire_all()
        self.assertEqual(self._stock(), Decimal("100.000000"))
        self.assertEqual(self._counts_for_draft(draft["id"]), {"compras": 0, "detalles": 0, "lotes": 0, "lote_items": 0, "movimientos": 0})
        self.summary["draft_no_inventory_effect"] = "stock=100, compras/detalles/lotes/lote_items/movs=0"

        res = self._approve(draft["id"])
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        self.assertEqual(self._stock(), Decimal("1100.000000"))
        counts = self._counts_for_draft(draft["id"])
        self.assertEqual(counts, {"compras": 1, "detalles": 1, "lotes": 1, "lote_items": 1, "movimientos": 1})
        compra = self.db.query(models.Compra).filter(models.Compra.origen_borrador_id == draft["id"]).one()
        self.created["compras"].append(compra.id)
        detalle = self.db.query(models.DetalleCompra).filter_by(compra_id=compra.id).one()
        lote_item = self.db.query(models.LoteItem).filter_by(compra_id=compra.id).one()
        borrador = self.db.query(models.OperacionBorrador).filter_by(id=draft["id"]).one()
        self.assertEqual(borrador.estado, "aprobado")
        self.assertEqual(borrador.operacion_generada_id, compra.id)
        self.assertEqual(borrador.almacen_destino_id, self.alm_a.id)
        self.assertIsNotNone(borrador.confirmado_en)
        self.assertEqual(borrador.revisado_por, self.admin_a.id)
        self.assertEqual(detalle.cantidad, Decimal("1000.000000"))
        self.assertEqual(detalle.cantidad_presentacion, Decimal("10.000000"))
        self.assertEqual(detalle.factor_unidad_base_snapshot, Decimal("100.000000"))
        self.assertEqual(detalle.costo_presentacion_original, Decimal("50.00"))
        self.assertEqual(lote_item.costo_unitario, Decimal("0.50"))
        self.summary["confirmation"] = "stock 100->1100, compra/detalle/lote/lote_item/movimiento=1, costo_base=0.50"

        before = (self._stock(), self._counts_for_draft(draft["id"]))
        res = self._approve(draft["id"])
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        after = (self._stock(), self._counts_for_draft(draft["id"]))
        self.assertEqual(before, after)
        with self.assertRaises(IntegrityError):
            self.db.add(models.Compra(usuario_id=self.admin_a.id, cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, proveedor_id=self.prov_a.id, almacen_id=self.alm_a.id, origen_borrador_id=draft["id"], total=Decimal("0")))
            self.db.commit()
        self.db.rollback()
        self.summary["idempotency"] = "second approve unchanged; UNIQUE compras.origen_borrador_id enforced"

        atomic_draft = self._create_draft(self._payload(factura=f"{self.prefix}-ATOMIC"))
        stock_before = self._stock()
        self.db.execute(text("""
            CREATE OR REPLACE FUNCTION qa4a_fail_lote_item() RETURNS trigger AS $$
            BEGIN
                IF NEW.producto_id = :producto_id THEN
                    RAISE EXCEPTION 'QA4A forced lote item failure';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """), {"producto_id": str(self.prod_a.id)})
        self.db.execute(text("CREATE TRIGGER qa4a_fail_lote_item_trg BEFORE INSERT ON lote_items FOR EACH ROW EXECUTE FUNCTION qa4a_fail_lote_item()"))
        self.db.commit()
        try:
            res = self._approve(atomic_draft["id"])
            self.assertGreaterEqual(res.status_code, 400, res.text)
        finally:
            self.db.rollback()
            self.db.execute(text("DROP TRIGGER IF EXISTS qa4a_fail_lote_item_trg ON lote_items"))
            self.db.execute(text("DROP FUNCTION IF EXISTS qa4a_fail_lote_item()"))
            self.db.commit()
        self.db.expire_all()
        self.assertEqual(self._stock(), stock_before)
        self.assertEqual(self._counts_for_draft(atomic_draft["id"]), {"compras": 0, "detalles": 0, "lotes": 0, "lote_items": 0, "movimientos": 0})
        self.assertEqual(self.db.query(models.OperacionBorrador).filter_by(id=atomic_draft["id"]).one().estado, "enviado")
        self.summary["atomicity"] = "forced trigger failure rolled back stock/compra/lote/movimiento; borrador stayed enviado"

        reject_draft = self._create_draft(self._payload(factura=f"{self.prefix}-REJECT"))
        stock_before = self._stock()
        res = self.client.post(f"/inventory/operacion-borradores/{reject_draft['id']}/rechazar", headers=self.h_admin_a, json={"respuesta": "QA rechazo"})
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        self.assertEqual(self._stock(), stock_before)
        self.assertEqual(self._counts_for_draft(reject_draft["id"]), {"compras": 0, "detalles": 0, "lotes": 0, "lote_items": 0, "movimientos": 0})
        self.assertEqual(self.db.query(models.OperacionBorrador).filter_by(id=reject_draft["id"]).one().respuesta, "QA rechazo")
        res = self.client.get("/inventory/operacion-borradores", headers=self.h_vendor_a)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertTrue(any(b["id"] == reject_draft["id"] and b["estado"] == "rechazado" for b in res.json()))
        self.summary["rejection"] = "stock unchanged; no effects; respuesta preserved; vendor can list rejected"

        factor_draft = self._create_draft(self._payload(factura=f"{self.prefix}-FACTOR"))
        self.bolsa_a.factor_unidad_base = Decimal("120")
        self.db.commit()
        stock_before = self._stock()
        res = self._approve(factor_draft["id"])
        self.assertEqual(res.status_code, 409, res.text)
        self.assertIn("presentación", res.text.lower())
        self.db.expire_all()
        self.assertEqual(self._stock(), stock_before)
        corrected = self._payload(factura=f"{self.prefix}-FACTOR-CORR", items=[self._item(cantidad="10", costo="50", factor="120")])
        res = self._approve(factor_draft["id"], payload_confirmado=corrected)
        self.assertEqual(res.status_code, 200, res.text)
        self.summary["factor_changed"] = "factor 100->120 rejected; explicit confirmed payload with factor 120 succeeded"
        self.bolsa_a.factor_unidad_base = Decimal("100")
        self.bolsa_a.nombre = "Bolsa"
        self.db.commit()

        original_payload = self._payload(factura=f"{self.prefix}-ORIG", items=[self._item(cantidad="10", costo="50", factor="100")])
        original_draft = self._create_draft(original_payload)
        confirmed_payload = self._payload(factura=f"{self.prefix}-ORIG", items=[self._item(cantidad="12", costo="48", factor="100")])
        res = self._approve(original_draft["id"], payload_confirmado=confirmed_payload)
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        b = self.db.query(models.OperacionBorrador).filter_by(id=original_draft["id"]).one()
        c = self.db.query(models.Compra).filter_by(origen_borrador_id=original_draft["id"]).one()
        d = self.db.query(models.DetalleCompra).filter_by(compra_id=c.id).one()
        self.assertEqual(Decimal(str(b.payload["items"][0]["cantidad"])), Decimal("10.0"))
        self.assertEqual(Decimal(str(b.payload["items"][0]["precio_compra"])), Decimal("50.0"))
        self.assertEqual(d.cantidad_presentacion, Decimal("12.000000"))
        self.assertEqual(d.costo_presentacion_original, Decimal("48.00"))
        self.summary["original_vs_confirmed"] = "payload original 10/50 preserved; confirmed detalle 12/48"

        snapshot_draft = self._create_draft(self._payload(factura=f"{self.prefix}-SNAP"))
        res = self._approve(snapshot_draft["id"])
        self.assertEqual(res.status_code, 200, res.text)
        c = self.db.query(models.Compra).filter_by(origen_borrador_id=snapshot_draft["id"]).one()
        d = self.db.query(models.DetalleCompra).filter_by(compra_id=c.id).one()
        li = self.db.query(models.LoteItem).filter_by(compra_id=c.id).one()
        self.bolsa_a.nombre = "Bolsa NUEVA"
        self.bolsa_a.factor_unidad_base = Decimal("120")
        self.db.commit()
        self.db.refresh(d)
        self.db.refresh(li)
        self.assertEqual(d.presentacion_nombre_snapshot, "Bolsa")
        self.assertEqual(d.factor_unidad_base_snapshot, Decimal("100.000000"))
        self.assertEqual(d.cantidad_presentacion, Decimal("10.000000"))
        self.assertEqual(d.costo_presentacion_original, Decimal("50.00"))
        self.assertEqual(li.presentacion_nombre_snapshot, "Bolsa")
        self.assertEqual(li.factor_unidad_base_snapshot, Decimal("100.000000"))
        self.summary["historical_snapshots"] = "DetalleCompra/LoteItem keep Bolsa, 10, factor 100, costo 50 after presentation mutation"
        self.bolsa_a.nombre = "Bolsa"
        self.bolsa_a.factor_unidad_base = Decimal("100")
        self.db.commit()

        e1 = self._create_draft(self._payload(factura=f"{self.prefix}-FIFO1", items=[self._item(cantidad="10", costo="50")]))
        e2 = self._create_draft(self._payload(factura=f"{self.prefix}-FIFO2", items=[self._item(cantidad="10", costo="65")]))
        self.assertEqual(self._approve(e1["id"]).status_code, 200)
        self.assertEqual(self._approve(e2["id"]).status_code, 200)
        costs = []
        for did in [e1["id"], e2["id"]]:
            c = self.db.query(models.Compra).filter_by(origen_borrador_id=did).one()
            costs.append(self.db.query(models.LoteItem).filter_by(compra_id=c.id).one().costo_unitario)
        self.assertEqual(costs, [Decimal("0.50"), Decimal("0.65")])
        self.summary["fifo_costs"] = "10 bolsas costo 50 => costo_unitario 0.50; second lot cost 0.65 kept separately"

        tenant_draft = self._create_draft(self._payload(factura=f"{self.prefix}-TENANT"))
        self.assertEqual(self._approve(tenant_draft["id"], almacen=self.alm_a, headers=self.h_admin_b).status_code, 403)
        self.assertEqual(self._approve(tenant_draft["id"], almacen=self.alm_b, headers=self.h_admin_a).status_code, 403)
        bad_product = self._create_draft(self._payload(factura=f"{self.prefix}-PRODB", items=[self._item(producto=self.prod_b, presentacion=self.bolsa_b)]))
        self.assertGreaterEqual(self._approve(bad_product["id"]).status_code, 400)
        bad_provider = self._create_draft(self._payload(factura=f"{self.prefix}-PROVB", proveedor=self.prov_b))
        self.assertGreaterEqual(self._approve(bad_provider["id"]).status_code, 400)
        bad_pres = self._create_draft(self._payload(factura=f"{self.prefix}-PRESB", items=[self._item(producto=self.prod_a, presentacion=self.bolsa_b)]))
        self.assertGreaterEqual(self._approve(bad_pres["id"]).status_code, 400)
        self.summary["cross_tenant"] = "adminB/adminA wrong warehouse/product/provider/presentation rejected without stock effects"

        draft_edit = self._create_draft(self._payload(factura=f"{self.prefix}-EDIT"), send=False)
        res = self.client.put(f"/inventory/operacion-borradores/{draft_edit['id']}", headers=self.h_vendor_a, json={"titulo": f"{self.prefix} editado"})
        self.assertEqual(res.status_code, 200, res.text)
        res = self.client.post(f"/inventory/operacion-borradores/{draft_edit['id']}/enviar", headers=self.h_vendor_a, json={})
        self.assertEqual(res.status_code, 200, res.text)
        res = self.client.get("/inventory/operacion-borradores", headers=self.h_vendor_a)
        self.assertEqual(res.status_code, 200, res.text)
        forbidden_calls = [
            self.client.post("/inventory/movimientos/entradas", headers=self.h_vendor_a, json={"producto_id": str(self.prod_a.id), "almacen_id": str(self.alm_a.id), "cantidad": 1}),
            self.client.post("/inventory/movimientos/salidas", headers=self.h_vendor_a, json={"producto_id": str(self.prod_a.id), "almacen_id": str(self.alm_a.id), "cantidad": 1}),
            self.client.post("/inventory/ajustes", headers=self.h_vendor_a, json={"almacen_id": str(self.alm_a.id), "motivo": "merma", "items": [{"producto_id": str(self.prod_a.id), "cantidad_base": -1}]}),
            self.client.post("/inventory/transferencias", headers=self.h_vendor_a, json={"almacen_origen_id": str(self.alm_a.id), "almacen_destino_id": str(self.alm_a_sec.id), "detalles": [{"producto_id": str(self.prod_a.id), "cantidad": 1}]}),
            self._approve(draft_edit["id"], headers=self.h_vendor_a),
            self.client.post(f"/inventory/operacion-borradores/{draft_edit['id']}/rechazar", headers=self.h_vendor_a, json={"respuesta": "no"}),
        ]
        self.assertTrue(all(r.status_code == 403 for r in forbidden_calls), [r.status_code for r in forbidden_calls])
        vendor_perms = {p.codigo for p in self.db.query(Usuario).filter_by(id=self.vendor_a.id).one().rol.permisos}
        self.assertNotIn("stock_ajustar", vendor_perms)
        self.summary["vendor_permissions"] = "vendor can create/edit draft/send/list; 403 on real stock/approve/reject; no stock_ajustar"

        own_draft = self._create_draft(self._payload(factura=f"{self.prefix}-OWNER"), send=False)
        res = self.client.put(f"/inventory/operacion-borradores/{own_draft['id']}", headers=self.h_vendor_b, json={"titulo": "bad"})
        self.assertEqual(res.status_code, 403, res.text)
        res = self.client.get(f"/inventory/operacion-borradores/{own_draft['id']}", headers=self.h_admin_a)
        self.assertEqual(res.status_code, 200, res.text)
        self.summary["vendor_ownership"] = "vendorB cannot edit vendorA draft; adminA can read"

        direct_before = self._stock()
        factura_directa = f"{self.prefix}-DIRECT"
        res = self.client.post("/inventory/movimientos/entradas-bulk", headers=self.h_admin_a, json={
            "almacen_id": str(self.alm_a.id),
            "proveedor_id": str(self.prov_a.id),
            "numero_factura": factura_directa,
            "items": [{"producto_id": str(self.prod_a.id), "presentacion_id": str(self.bolsa_a.id), "cantidad": 1, "cantidad_presentacion": 1, "precio_compra": 50, "precio_venta": 1, "actualizar_precios": False, "crear_lote": True}],
        })
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        self.assertEqual(self._stock(), direct_before + Decimal("100.000000"))
        direct_compra = self.db.query(models.Compra).filter_by(numero_factura=factura_directa).one()
        self.assertIsNone(direct_compra.origen_borrador_id)
        original_mov = self.db.query(models.MovimientoStock).filter_by(numero_factura=factura_directa).one()
        original_note = original_mov.nota
        original_operation_id = original_mov.operacion_id
        corrected_quantity = Decimal(str(original_mov.cantidad)) + Decimal("20")
        edit_response = self.client.put(
            f"/inventory/movimientos/operacion/{original_operation_id}",
            headers=self.h_admin_a,
            json={"motivo": "Corrección QA de cantidad", "items": [{
                "producto_id": str(self.prod_a.id),
                "cantidad": str(corrected_quantity),
                "precio_compra": str(original_mov.precio_compra),
                "precio_venta": str(original_mov.precio_venta or 0),
            }]},
        )
        self.assertEqual(edit_response.status_code, 200, edit_response.text)
        self.db.expire_all()
        self.assertEqual(self._stock(), direct_before + Decimal("120.000000"))
        self.assertTrue(self.db.query(models.MovimientoStock).filter_by(id=original_mov.id).one().anulado)
        self.assertEqual(self.db.query(models.MovimientoStock).filter_by(id=original_mov.id).one().nota, original_note)
        active_mov = self.db.query(models.MovimientoStock).filter_by(operacion_id=original_operation_id, anulado=False).one()
        self.assertIsNotNone(active_mov.lote_item_id)
        lot_item = self.db.query(models.LoteItem).filter_by(id=active_mov.lote_item_id).one()
        self.assertEqual(lot_item.cantidad_original, corrected_quantity)
        self.assertEqual(lot_item.cantidad_restante, corrected_quantity)
        self.assertEqual(self.db.query(models.MovimientoStock).filter_by(id=original_mov.id).one().anulado_motivo, "Editado - original: Corrección QA de cantidad")

        # Fallo después de haber revertido stock/lote: toda la edición debe hacer rollback.
        self.db.execute(text(f"""
            CREATE OR REPLACE FUNCTION qa4a_fail_edit_movement() RETURNS trigger AS $$
            BEGIN
              IF NEW.operacion_id = '{original_operation_id}'::uuid THEN
                RAISE EXCEPTION 'qa forced movement failure';
              END IF;
              RETURN NEW;
            END; $$ LANGUAGE plpgsql;
            DROP TRIGGER IF EXISTS qa4a_fail_edit_movement_trg ON movimientos_stock;
            CREATE TRIGGER qa4a_fail_edit_movement_trg BEFORE INSERT ON movimientos_stock
            FOR EACH ROW EXECUTE FUNCTION qa4a_fail_edit_movement();
        """))
        self.db.commit()
        failed_edit = self.client.put(
            f"/inventory/movimientos/operacion/{original_operation_id}",
            headers=self.h_admin_a,
            json={"motivo": "Prueba de rollback", "items": [{
                "producto_id": str(self.prod_a.id),
                "cantidad": str(corrected_quantity + Decimal("10")),
                "precio_compra": str(original_mov.precio_compra),
            }]},
        )
        self.assertEqual(failed_edit.status_code, 500, failed_edit.text)
        self.db.execute(text("DROP TRIGGER IF EXISTS qa4a_fail_edit_movement_trg ON movimientos_stock"))
        self.db.execute(text("DROP FUNCTION IF EXISTS qa4a_fail_edit_movement()"))
        self.db.commit()
        self.db.expire_all()
        self.assertEqual(self._stock(), direct_before + Decimal("120.000000"))
        self.assertFalse(self.db.query(models.MovimientoStock).filter_by(id=active_mov.id).one().anulado)

        annul_response = self.client.post(
            "/inventory/movimientos/anular-grupo",
            headers=self.h_admin_a,
            json={"operacion_id": str(original_operation_id), "motivo": "Anulación QA de entrada"},
        )
        self.assertEqual(annul_response.status_code, 200, annul_response.text)
        self.db.expire_all()
        self.assertEqual(self._stock(), direct_before)
        self.assertFalse(self.db.query(models.Lote).filter(models.Lote.items.any(models.LoteItem.compra_id == direct_compra.id), models.Lote.esta_activo == True).count())
        self.summary["direct_admin_entry"] = "entrada bulk admin creates stock/lote/movimiento/compra with origen_borrador_id NULL"

        primary_before = self._stock(self.alm_a)
        secondary_before = self._stock(self.alm_a_sec)
        primary = self._create_draft(self._payload(factura=f"{self.prefix}-PRIMARY"))
        secondary = self._create_draft(self._payload(factura=f"{self.prefix}-SECONDARY"))
        self.assertEqual(self._approve(primary["id"], almacen=self.alm_a).status_code, 200)
        self.assertEqual(self._approve(secondary["id"], almacen=self.alm_a_sec).status_code, 200)
        self.db.expire_all()
        self.assertEqual(self._stock(self.alm_a), primary_before + Decimal("1000.000000"))
        self.assertEqual(self._stock(self.alm_a_sec), secondary_before + Decimal("1000.000000"))
        self.summary["principal_secondary"] = "admin confirmed to principal and secondary; stock changed only selected warehouse"

        no_compra = self._create_draft(self._payload(factura=f"{self.prefix}-NOCOMPRA", items=[self._item(presentacion=self.no_compra_a, factor="5")]))
        self.assertGreaterEqual(self._approve(no_compra["id"]).status_code, 400)
        self.summary["permite_compra"] = "backend rejects confirmation with presentacion permite_compra=false"

        res = self.client.put(f"/inventory/operacion-borradores/{draft['id']}", headers=self.h_vendor_a, json={"titulo": "bad"})
        self.assertEqual(res.status_code, 400, res.text)
        res = self.client.put(f"/inventory/operacion-borradores/{draft_edit['id']}", headers=self.h_vendor_a, json={"titulo": "bad"})
        self.assertEqual(res.status_code, 400, res.text)
        res = self._approve(reject_draft["id"])
        self.assertEqual(res.status_code, 400, res.text)
        self.summary["workflow_states"] = "approved not editable; sent not editable; rejected not confirmable; repeated approved idempotent"

        priced_entry = self.client.post("/inventory/movimientos/entradas-bulk", headers=self.h_admin_a, json={
            "almacen_id": str(self.alm_a.id),
            "proveedor_id": str(self.prov_a.id),
            "numero_factura": f"{self.prefix}-MINIMO",
            "items": [{
                "producto_id": str(self.prod_a.id),
                "presentacion_id": str(self.bolsa_a.id),
                "cantidad": 1,
                "cantidad_presentacion": 1,
                "precio_compra": 50,
                "precio_venta": 110,
                "precio_venta_minimo": 90,
                "actualizar_precios": True,
                "crear_lote": True,
            }],
        })
        self.assertEqual(priced_entry.status_code, 200, priced_entry.text)
        self.db.expire_all()
        precio_entrada = self.db.query(models.SucursalPresentacionPrecio).filter_by(
            sucursal_id=self.sucursal_a.id,
            presentacion_id=self.bolsa_a.id,
        ).one()
        self.assertEqual(precio_entrada.precio_venta, Decimal("110.00"))
        self.assertEqual(precio_entrada.precio_minimo, Decimal("90.00"))
        self.summary["entry_minimum_price"] = "bulk entry updates sale and minimum only when actualizar_precios is enabled"

    def _cleanup(self):
        self.db.rollback()
        self.db.execute(text("DROP TRIGGER IF EXISTS qa4a_fail_edit_movement_trg ON movimientos_stock"))
        self.db.execute(text("DROP FUNCTION IF EXISTS qa4a_fail_edit_movement()"))
        self.db.execute(text("DROP TRIGGER IF EXISTS qa4a_fail_lote_item_trg ON lote_items"))
        self.db.execute(text("DROP FUNCTION IF EXISTS qa4a_fail_lote_item()"))
        if self.created["borradores"]:
            self.db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id.in_(self.created["borradores"])).update({models.OperacionBorrador.operacion_generada_id: None}, synchronize_session=False)
            self.db.query(models.Compra).filter(models.Compra.origen_borrador_id.in_(self.created["borradores"])).update({models.Compra.origen_borrador_id: None}, synchronize_session=False)
        self.db.query(models.OperacionBorrador).filter(models.OperacionBorrador.titulo.like(f"{self.prefix}%")).update({models.OperacionBorrador.operacion_generada_id: None}, synchronize_session=False)
        self.db.query(models.Compra).filter(models.Compra.numero_factura.like(f"{self.prefix}%")).update({models.Compra.origen_borrador_id: None}, synchronize_session=False)
        producto_ids = self.created["productos"] or ["00000000-0000-0000-0000-000000000000"]
        self.db.query(models.MovimientoStock).filter(models.MovimientoStock.producto_id.in_(producto_ids)).update({models.MovimientoStock.lote_item_id: None}, synchronize_session=False)
        self.db.query(models.DetalleTransferencia).filter(models.DetalleTransferencia.producto_id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(models.Transferencia).filter((models.Transferencia.almacen_origen_id.in_(self.created["almacenes"] or [])) | (models.Transferencia.almacen_destino_id.in_(self.created["almacenes"] or []))).delete(synchronize_session=False)
        self.db.query(models.DetalleCompra).filter(models.DetalleCompra.producto_id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(models.LoteItem).filter(models.LoteItem.producto_id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(models.Lote).filter(models.Lote.almacen_id.in_(self.created["almacenes"] or [])).delete(synchronize_session=False)
        self.db.query(models.MovimientoStock).filter(models.MovimientoStock.producto_id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(models.Compra).filter((models.Compra.numero_factura.like(f"{self.prefix}%")) | (models.Compra.almacen_id.in_(self.created["almacenes"] or []))).delete(synchronize_session=False)
        self.db.query(models.Stock).filter(models.Stock.producto_id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(models.OperacionBorrador).filter(models.OperacionBorrador.titulo.like(f"{self.prefix}%")).delete(synchronize_session=False)
        self.db.query(models.SucursalPresentacionPrecio).filter(models.SucursalPresentacionPrecio.presentacion_id.in_(self.created["presentaciones"] or [])).delete(synchronize_session=False)
        self.db.query(models.SucursalProducto).filter(models.SucursalProducto.producto_id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(models.ProductoPresentacion).filter(models.ProductoPresentacion.id.in_(self.created["presentaciones"] or [])).delete(synchronize_session=False)
        self.db.query(models.Producto).filter(models.Producto.id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(models.Proveedor).filter(models.Proveedor.id.in_(self.created["proveedores"] or [])).delete(synchronize_session=False)
        self.db.query(models.SucursalAlmacen).filter(models.SucursalAlmacen.almacen_id.in_(self.created["almacenes"] or [])).delete(synchronize_session=False)
        self.db.query(models.Almacen).filter(models.Almacen.id.in_(self.created["almacenes"] or [])).delete(synchronize_session=False)
        self.db.execute(text("DELETE FROM notificaciones WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.query(Usuario).filter(Usuario.id.in_(self.created["usuarios"] or [])).delete(synchronize_session=False)
        self.db.query(models.Sucursal).filter(models.Sucursal.id.in_(self.created["sucursales"] or [])).delete(synchronize_session=False)
        for role_id in self.created["roles"]:
            role = self.db.query(Rol).filter_by(id=role_id).first()
            if role:
                role.permisos = []
                self.db.delete(role)
        self.db.query(CuentaAdmin).filter(CuentaAdmin.id.in_(self.created["cuentas"] or [])).delete(synchronize_session=False)
        self.db.commit()


if __name__ == "__main__":
    unittest.main()
