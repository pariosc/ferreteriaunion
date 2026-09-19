import json
import os
import threading
import time
import unittest
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.core.timezone import utc_now
from app.modules.auth.models import CuentaAdmin, Permiso, Rol, Usuario
from app.modules.inventory import models
from app.modules.sales import models as sales_models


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
        last_error = None
        for _ in range(20):
            try:
                with urlopen(req, timeout=30) as resp:
                    return HttpResponse(resp.status, resp.read().decode("utf-8"))
            except HTTPError as exc:
                return HttpResponse(exc.code, exc.read().decode("utf-8"))
            except URLError as exc:
                last_error = exc
                time.sleep(0.25)
        raise last_error

    def post(self, path, headers=None, json=None):
        return self.request("POST", path, headers=headers, json_body=json)

    def put(self, path, headers=None, json=None):
        return self.request("PUT", path, headers=headers, json_body=json)

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)


class Phase4BInternalTransfersDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QA4B_{uuid4().hex[:10]}"
        self.client = RealHttpClient()
        self.summary = {}
        self.created = {k: [] for k in ["cuentas", "sucursales", "almacenes", "productos", "presentaciones", "proveedores", "usuarios", "roles"]}
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("PHASE4B_DOCKER_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

    def _perm(self, code):
        perm = self.db.query(Permiso).filter(Permiso.codigo == code).first()
        self.assertIsNotNone(perm, code)
        return perm

    def _role(self, name, perms):
        role = Rol(nombre=f"{self.prefix}_{name}", descripcion="QA Fase 4B")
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
            admin_role = Rol(nombre="admin", descripcion="QA admin")
            admin_role.permisos = [self._perm(p) for p in ["operaciones", "inventario", "stock_ajustar", "ventas"]]
            self.db.add(admin_role)
            self.db.flush()
            self.created["roles"].append(admin_role.id)
        vendor_role = self._role("vendedor", ["operaciones"])

        self.cuenta_a = CuentaAdmin(nombre=f"{self.prefix} Cuenta A", codigo=f"{self.prefix}_A", esta_activo=True)
        self.cuenta_b = CuentaAdmin(nombre=f"{self.prefix} Cuenta B", codigo=f"{self.prefix}_B", esta_activo=True)
        self.db.add_all([self.cuenta_a, self.cuenta_b])
        self.db.flush()
        self.created["cuentas"].extend([self.cuenta_a.id, self.cuenta_b.id])

        self.suc_a = models.Sucursal(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Tienda A")
        self.suc_b = models.Sucursal(cuenta_admin_id=self.cuenta_b.id, nombre=f"{self.prefix} Tienda B")
        self.db.add_all([self.suc_a, self.suc_b])
        self.db.flush()
        self.created["sucursales"].extend([self.suc_a.id, self.suc_b.id])

        self.principal_a = models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Principal A")
        self.sec_a = models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Secundario A")
        self.casa = models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Casa Compartida")
        self.principal_b = models.Almacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, nombre=f"{self.prefix} Principal B")
        self.db.add_all([self.principal_a, self.sec_a, self.casa, self.principal_b])
        self.db.flush()
        self.created["almacenes"].extend([self.principal_a.id, self.sec_a.id, self.casa.id, self.principal_b.id])
        self.suc_a.almacen_principal_id = self.principal_a.id
        self.suc_b.almacen_principal_id = self.principal_b.id
        self.db.add_all([
            models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.principal_a.id, es_principal=True),
            models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.sec_a.id, es_principal=False),
            models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.casa.id, es_principal=False),
            models.SucursalAlmacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, almacen_id=self.principal_b.id, es_principal=True),
        ])

        self.prov_a = models.Proveedor(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Proveedor A")
        self.prov_b = models.Proveedor(cuenta_admin_id=self.cuenta_b.id, nombre=f"{self.prefix} Proveedor B")
        self.db.add_all([self.prov_a, self.prov_b])
        self.db.flush()
        self.created["proveedores"] = [self.prov_a.id, self.prov_b.id]

        self.prod_a = self._producto(self.cuenta_a.id, self.prov_a.id, "A")
        self.prod_b = self._producto(self.cuenta_a.id, self.prov_a.id, "B")
        self.prod_sale = self._producto(self.cuenta_a.id, self.prov_a.id, "SALE")
        self.prod_conc = self._producto(self.cuenta_a.id, self.prov_a.id, "CONC")
        self.prod_tenant_b = self._producto(self.cuenta_b.id, self.prov_b.id, "TENANTB")
        self.db.add_all([self.prod_a, self.prod_b, self.prod_sale, self.prod_conc, self.prod_tenant_b])
        self.db.flush()
        self.created["productos"].extend([self.prod_a.id, self.prod_b.id, self.prod_sale.id, self.prod_conc.id, self.prod_tenant_b.id])

        self.base_a, self.caja_a = self._presentaciones(self.prod_a, self.cuenta_a.id, "A")
        self.base_b, self.caja_b = self._presentaciones(self.prod_b, self.cuenta_a.id, "B")
        self.base_sale, self.caja_sale = self._presentaciones(self.prod_sale, self.cuenta_a.id, "SALE")
        self.base_conc, self.caja_conc = self._presentaciones(self.prod_conc, self.cuenta_a.id, "CONC")
        self.base_tenant_b, self.caja_tenant_b = self._presentaciones(self.prod_tenant_b, self.cuenta_b.id, "TB")
        self.db.add_all([self.base_a, self.caja_a, self.base_b, self.caja_b, self.base_sale, self.caja_sale, self.base_conc, self.caja_conc, self.base_tenant_b, self.caja_tenant_b])
        self.db.flush()
        self.created["presentaciones"].extend([self.base_a.id, self.caja_a.id, self.base_b.id, self.caja_b.id, self.base_sale.id, self.caja_sale.id, self.base_conc.id, self.caja_conc.id, self.base_tenant_b.id, self.caja_tenant_b.id])
        self.db.add_all([
            models.SucursalProducto(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, producto_id=self.prod_a.id, esta_habilitado_venta=True),
            models.SucursalProducto(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, producto_id=self.prod_b.id, esta_habilitado_venta=True),
            models.SucursalProducto(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, producto_id=self.prod_sale.id, esta_habilitado_venta=True),
            models.SucursalProducto(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, producto_id=self.prod_conc.id, esta_habilitado_venta=True),
            models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, presentacion_id=self.base_a.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True),
            models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, presentacion_id=self.base_b.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True),
            models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, presentacion_id=self.base_sale.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True),
            models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, presentacion_id=self.base_conc.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True),
        ])

        self.admin_a = Usuario(nombre_usuario=f"{self.prefix}_admin_a", correo=f"{self.prefix}_admin_a@example.test", password_hash=get_password_hash("secret"), rol_id=admin_role.id, cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True)
        self.admin_b = Usuario(nombre_usuario=f"{self.prefix}_admin_b", correo=f"{self.prefix}_admin_b@example.test", password_hash=get_password_hash("secret"), rol_id=admin_role.id, cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, esta_activo=True)
        self.vendor_a = Usuario(nombre_usuario=f"{self.prefix}_vendor_a", correo=f"{self.prefix}_vendor_a@example.test", password_hash=get_password_hash("secret"), rol_id=vendor_role.id, cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True)
        self.db.add_all([self.admin_a, self.admin_b, self.vendor_a])
        self.db.flush()
        self.created["usuarios"].extend([self.admin_a.id, self.admin_b.id, self.vendor_a.id])
        self.db.commit()
        self.h_admin_a = self._token(self.admin_a)
        self.h_admin_b = self._token(self.admin_b)
        self.h_vendor_a = self._token(self.vendor_a)

    def _producto(self, cuenta_id, proveedor_id, suffix):
        return models.Producto(cuenta_admin_id=cuenta_id, codigo=f"{self.prefix}_{suffix}", nombre=f"{self.prefix} Producto {suffix}", proveedor_id=proveedor_id, precio_compra=Decimal("0.10"), precio_venta=Decimal("1.00"), unidad="unidad", stock_minimo=0, controlar_stock=True, equivalencia_litros=Decimal("1"))

    def _presentaciones(self, producto, cuenta_id, suffix):
        base = models.ProductoPresentacion(producto_id=producto.id, cuenta_admin_id=cuenta_id, nombre=f"Unidad {suffix}", factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True)
        caja = models.ProductoPresentacion(producto_id=producto.id, cuenta_admin_id=cuenta_id, nombre=f"Caja {suffix}", factor_unidad_base=Decimal("20"), permite_compra=False, permite_venta=False, es_base=False)
        return base, caja

    def _seed_lote(self, almacen, producto, cantidad, costo, created_offset=0):
        lote = models.Lote(almacen_id=almacen.id, numero_lote=f"{self.prefix}-LOTE-{uuid4().hex[:6]}", usuario_id=self.admin_a.id, creado_en=utc_now() + timedelta(seconds=created_offset))
        self.db.add(lote)
        self.db.flush()
        item = models.LoteItem(lote_id=lote.id, producto_id=producto.id, costo_unitario=Decimal(str(costo)), precio_venta=Decimal("1.00"), cantidad_original=Decimal(str(cantidad)), cantidad_restante=Decimal(str(cantidad)))
        self.db.add(item)
        stock = self.db.query(models.Stock).filter_by(producto_id=producto.id, almacen_id=almacen.id).first()
        if stock:
            stock.cantidad += Decimal(str(cantidad))
        else:
            self.db.add(models.Stock(producto_id=producto.id, almacen_id=almacen.id, cantidad=Decimal(str(cantidad))))
        self.db.commit()
        return item

    def _stock(self, almacen, producto=None):
        producto = producto or self.prod_a
        stock = self.db.query(models.Stock).filter_by(producto_id=producto.id, almacen_id=almacen.id).first()
        return Decimal(str(stock.cantidad if stock else 0))

    def _transfer(self, origen, destino, detalles, headers=None):
        res = self.client.post("/inventory/transferencias", headers=headers or self.h_admin_a, json={"almacen_origen_id": str(origen.id), "almacen_destino_id": str(destino.id), "nota": self.prefix, "detalles": detalles})
        if res.status_code != 201:
            return res, None
        tr = res.json()
        res2 = self.client.put(f"/inventory/transferencias/{tr['id']}/confirmar", headers=headers or self.h_admin_a, json={})
        return res2, tr

    def test_phase4b_fifo_internal_transfers(self):
        lote_a = self._seed_lote(self.principal_a, self.prod_a, "100", "0.30", 1)
        lote_b = self._seed_lote(self.principal_a, self.prod_a, "200", "0.40", 2)
        res, tr = self._transfer(self.principal_a, self.sec_a, [{"producto_id": str(self.prod_a.id), "cantidad": 150}])
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a), Decimal("150.000000"))
        self.assertEqual(self._stock(self.sec_a), Decimal("150.000000"))
        self.db.refresh(lote_a); self.db.refresh(lote_b)
        self.assertEqual(lote_a.cantidad_restante, Decimal("0.000000"))
        self.assertEqual(lote_b.cantidad_restante, Decimal("150.000000"))
        destino_items = self.db.query(models.LoteItem).join(models.TransferenciaDetalleLote, models.TransferenciaDetalleLote.lote_item_destino_id == models.LoteItem.id).join(models.DetalleTransferencia).filter(models.DetalleTransferencia.transferencia_id == UUID(tr["id"])).order_by(models.LoteItem.costo_unitario.asc()).all()
        self.assertEqual([(i.cantidad_original, i.costo_unitario) for i in destino_items], [(Decimal("100.000000"), Decimal("0.30")), (Decimal("50.000000"), Decimal("0.40"))])
        self.assertEqual(self.db.query(models.TransferenciaDetalleLote).join(models.DetalleTransferencia).filter(models.DetalleTransferencia.transferencia_id == UUID(tr["id"])).count(), 2)
        self.summary["fifo"] = "origen 100@0.30 + 200@0.40, traslado 150 => destino 100@0.30 + 50@0.40"
        self.summary["no_average"] = "destino tiene dos capas; no 150@0.333"

        self.db.add(models.Stock(producto_id=self.prod_b.id, almacen_id=self.principal_a.id, cantidad=Decimal("200")))
        self._seed_lote(self.principal_a, self.prod_b, "100", "0.55", 3)
        before_origin = self._stock(self.principal_a, self.prod_b)
        before_dest = self._stock(self.sec_a, self.prod_b)
        res, _ = self._transfer(self.principal_a, self.sec_a, [{"producto_id": str(self.prod_b.id), "cantidad": 150}])
        self.assertEqual(res.status_code, 409, res.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a, self.prod_b), before_origin)
        self.assertEqual(self._stock(self.sec_a, self.prod_b), before_dest)
        self.summary["stock_lote_inconsistent"] = "stock 300? with lote coverage 100, transfer 150 rejected without synthetic lote"

        rollback_item = self._seed_lote(self.principal_a, self.prod_a, "80", "0.60", 4)
        rb_origin = self._stock(self.principal_a)
        rb_dest = self._stock(self.sec_a)
        self.db.execute(text("""
            CREATE OR REPLACE FUNCTION qa4b_fail_dest_lote_item() RETURNS trigger AS $$
            BEGIN
                IF NEW.producto_id = :producto_id AND NEW.lote_id IN (SELECT id FROM lotes WHERE almacen_id = :almacen_id) THEN
                    RAISE EXCEPTION 'QA4B forced destination lote failure';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """), {"producto_id": str(self.prod_a.id), "almacen_id": str(self.sec_a.id)})
        self.db.execute(text("CREATE TRIGGER qa4b_fail_dest_lote_item_trg BEFORE INSERT ON lote_items FOR EACH ROW EXECUTE FUNCTION qa4b_fail_dest_lote_item()"))
        self.db.commit()
        try:
            res, _ = self._transfer(self.principal_a, self.sec_a, [{"producto_id": str(self.prod_a.id), "cantidad": 10}])
            self.assertGreaterEqual(res.status_code, 400, res.text)
        finally:
            self.db.rollback()
            self.db.execute(text("DROP TRIGGER IF EXISTS qa4b_fail_dest_lote_item_trg ON lote_items"))
            self.db.execute(text("DROP FUNCTION IF EXISTS qa4b_fail_dest_lote_item()"))
            self.db.commit()
        self.db.expire_all(); self.db.refresh(rollback_item)
        self.assertEqual(self._stock(self.principal_a), rb_origin)
        self.assertEqual(self._stock(self.sec_a), rb_dest)
        self.assertEqual(rollback_item.cantidad_restante, Decimal("80.000000"))
        self.summary["rollback"] = "forced destination lote failure rolled back origin stock/lote and destination"

        a_before = self._stock(self.principal_a)
        self._seed_lote(self.principal_a, self.prod_a, "20", "0.70", 5)
        b_before = self._stock(self.principal_a, self.prod_b)
        res, _ = self._transfer(self.principal_a, self.sec_a, [{"producto_id": str(self.prod_a.id), "cantidad": 10}, {"producto_id": str(self.prod_b.id), "cantidad": 9999}])
        self.assertGreaterEqual(res.status_code, 400, res.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a), a_before + Decimal("20.000000"))
        self.assertEqual(self._stock(self.principal_a, self.prod_b), b_before)
        self.summary["multiproduct"] = "producto B falla; producto A tampoco se mueve"

        res, _ = self._transfer(self.principal_a, self.principal_b, [{"producto_id": str(self.prod_a.id), "cantidad": 1}])
        self.assertGreaterEqual(res.status_code, 400)
        res, _ = self._transfer(self.principal_a, self.sec_a, [{"producto_id": str(self.prod_tenant_b.id), "cantidad": 1}])
        self.assertGreaterEqual(res.status_code, 400)
        res, _ = self._transfer(self.principal_a, self.sec_a, [{"producto_id": str(self.prod_a.id), "presentacion_id": str(self.caja_tenant_b.id), "cantidad_presentacion": 1, "cantidad": 20}])
        self.assertGreaterEqual(res.status_code, 400)
        self.summary["cross_tenant"] = "almacen/producto/presentacion de otro tenant rechazados"

        res = self.client.post("/inventory/transferencias", headers=self.h_vendor_a, json={"almacen_origen_id": str(self.principal_a.id), "almacen_destino_id": str(self.sec_a.id), "detalles": [{"producto_id": str(self.prod_a.id), "cantidad": 1}]})
        self.assertEqual(res.status_code, 403, res.text)
        fake_id = str(uuid4())
        res = self.client.put(f"/inventory/transferencias/{fake_id}/confirmar", headers=self.h_vendor_a, json={})
        self.assertEqual(res.status_code, 403, res.text)
        res = self.client.put(f"/inventory/transferencias/{fake_id}/cancelar", headers=self.h_vendor_a, json={})
        self.assertEqual(res.status_code, 403, res.text)
        res = self.client.put(f"/inventory/transferencias/{fake_id}/anular", headers=self.h_vendor_a, json={"motivo": "x"})
        self.assertEqual(res.status_code, 403, res.text)
        res, _ = self._transfer(self.principal_a, self.sec_a, [{"producto_id": str(self.prod_a.id), "cantidad": 1}], headers=self.h_vendor_a)
        self.assertGreaterEqual(res.status_code, 403, res.text)
        self.summary["vendor_permissions"] = "vendedor 403 al crear/confirmar/cancelar/anular transferencias"

        self._seed_lote(self.casa, self.prod_a, "500", "0.80", 6)
        principal_before = self._stock(self.principal_a)
        res, tr_presentacion = self._transfer(self.casa, self.principal_a, [{"producto_id": str(self.prod_a.id), "presentacion_id": str(self.caja_a.id), "cantidad_presentacion": 5, "cantidad": 100}])
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.casa), Decimal("400.000000"))
        self.assertEqual(self._stock(self.principal_a), principal_before + Decimal("100.000000"))
        detalle = self.db.query(models.DetalleTransferencia).filter_by(transferencia_id=UUID(tr_presentacion["id"])).one()
        self.assertEqual(detalle.cantidad_base, Decimal("100.000000"))
        self.assertEqual(detalle.cantidad_presentacion, Decimal("5.000000"))
        self.assertEqual(detalle.factor_unidad_base_snapshot, Decimal("20.000000"))
        res_detalle = self.client.get(f"/inventory/transferencias/{tr_presentacion['id']}/detalle", headers=self.h_admin_a)
        self.assertEqual(res_detalle.status_code, 200, res_detalle.text)
        detalle_api = res_detalle.json()[0]
        self.assertEqual(detalle_api["cantidad_base"], 100.0)
        self.assertEqual(detalle_api["cantidad_presentacion"], 5.0)
        self.assertEqual(detalle_api["factor_unidad_base_snapshot"], 20.0)
        self.assertEqual(detalle_api["presentacion_nombre_snapshot"], "Caja A")
        self.assertEqual(len(detalle_api["lotes"]), 1)
        self.assertEqual(detalle_api["lotes"][0]["cantidad_base"], 100.0)
        self.assertEqual(detalle_api["lotes"][0]["costo_unitario"], 0.80)
        self.summary["detail_traceability"] = "GET /detalle expone snapshot presentacion + lote origen->destino (100@0.80)"
        self.summary["presentation"] = "5 Caja x20 => 100 base with snapshot"
        self.summary["shared_secondary"] = "Casa compartida 500->400; Principal A +100; Principal B unchanged"

        self._seed_lote(self.sec_a, self.prod_sale, "100", "0.90", 7)
        caja = self.client.post("/sales/sesiones-caja", headers=self.h_admin_a, json={"sucursal_id": str(self.suc_a.id), "monto_apertura": 0})
        self.assertIn(caja.status_code, [201, 400], caja.text)
        venta_payload = {"sucursal_id": str(self.suc_a.id), "almacen_id": str(self.principal_a.id), "total": 1, "metodo_pago": "efectivo", "pagos": [{"metodo_pago": "efectivo", "monto": 1, "monto_recibido": 1}], "detalles": [{"producto_id": str(self.prod_sale.id), "presentacion_id": str(self.base_sale.id), "cantidad": 1, "cantidad_presentacion": 1, "precio_unitario": 1, "subtotal": 1}]}
        res = self.client.post("/sales/ventas", headers=self.h_admin_a, json=venta_payload)
        self.assertGreaterEqual(res.status_code, 400, res.text)
        res, _ = self._transfer(self.sec_a, self.principal_a, [{"producto_id": str(self.prod_sale.id), "cantidad": 100}])
        self.assertEqual(res.status_code, 200, res.text)
        res = self.client.post("/sales/ventas", headers=self.h_admin_a, json=venta_payload)
        self.assertEqual(res.status_code, 201, res.text)
        self.summary["sale_after_transfer"] = "venta falla con stock solo en secundario; tras traslado a principal, venta OK"

        self._seed_lote(self.principal_a, self.prod_conc, "100", "1.00", 8)
        origen_id = str(self.principal_a.id)
        destino_id = str(self.sec_a.id)
        producto_conc_id = str(self.prod_conc.id)
        headers = dict(self.h_admin_a)
        results = []
        def run_transfer():
            local = RealHttpClient()
            r = local.post("/inventory/transferencias", headers=headers, json={"almacen_origen_id": origen_id, "almacen_destino_id": destino_id, "detalles": [{"producto_id": producto_conc_id, "cantidad": 80}]})
            if r.status_code == 201:
                tid = r.json()["id"]
                r = local.put(f"/inventory/transferencias/{tid}/confirmar", headers=headers, json={})
            results.append(r.status_code)
        t1 = threading.Thread(target=run_transfer); t2 = threading.Thread(target=run_transfer)
        t1.start(); t2.start(); t1.join(); t2.join()
        self.assertEqual(sum(1 for r in results if r == 200), 1, results)
        self.assertTrue(any(r >= 400 for r in results), results)
        self.assertGreaterEqual(self._stock(self.principal_a, self.prod_conc), Decimal("0"))
        self.summary["concurrency"] = f"two 80 transfers over 100 stock => statuses {results}; no negative stock"

    def _cleanup(self):
        self.db.rollback()
        self.db.execute(text("DROP TRIGGER IF EXISTS qa4b_fail_dest_lote_item_trg ON lote_items"))
        self.db.execute(text("DROP FUNCTION IF EXISTS qa4b_fail_dest_lote_item()"))
        self.db.execute(text("DELETE FROM detalle_venta_lotes WHERE detalle_venta_id IN (SELECT dv.id FROM detalle_ventas dv JOIN ventas v ON v.id=dv.venta_id JOIN productos p ON p.id=dv.producto_id WHERE p.codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM detalle_ventas WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM ventas WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM movimientos_caja WHERE sesion_caja_id IN (SELECT id FROM sesiones_caja WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p))"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM sesiones_caja WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("UPDATE movimientos_stock SET lote_item_id=NULL WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM transferencia_detalle_lotes WHERE transferencia_detalle_id IN (SELECT dt.id FROM detalle_transferencias dt JOIN productos p ON p.id=dt.producto_id WHERE p.codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM detalle_transferencias WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM transferencias WHERE cuenta_admin_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p) OR almacen_origen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p) OR almacen_destino_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM detalle_compras WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM lote_items WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM lotes WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM movimientos_stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM producto_presentaciones WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM sucursal_presentacion_precios WHERE cuenta_admin_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM sucursal_productos WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM productos WHERE codigo LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM proveedores WHERE nombre LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM notificaciones WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM sucursal_almacenes WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p) OR sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("UPDATE sucursales SET almacen_principal_id=NULL WHERE nombre LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM almacenes WHERE nombre LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM usuarios WHERE nombre_usuario LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM sucursales WHERE nombre LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM rol_permisos WHERE rol_id IN (SELECT id FROM roles WHERE nombre LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM roles WHERE nombre LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM cuentas_admin WHERE codigo LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.commit()


if __name__ == "__main__":
    unittest.main()
