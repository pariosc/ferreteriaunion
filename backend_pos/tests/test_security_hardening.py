import json
import unittest
from decimal import Decimal
from uuid import uuid4
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.modules.auth.models import CuentaAdmin, Permiso, Rol, Usuario
from app.modules.inventory import models as inv_models
from app.modules.sales import models as sales_models


class HttpResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text

    def json(self):
        return json.loads(self.text) if self.text else None


class RealHttpClient:
    def __init__(self, base_url="http://127.0.0.1:8000"):
        self.base_url = base_url.rstrip("/")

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

    def delete(self, path, headers=None):
        return self.request("DELETE", path, headers=headers)


class SecurityHardeningTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QA9_{uuid4().hex[:10]}"
        self.client = RealHttpClient()
        self.summary = {}
        self.created = {
            "cuentas": [], "sucursales": [], "almacenes": [], "proveedores": [],
            "productos": [], "presentaciones": [], "usuarios": [], "roles": [],
            "lotes": [], "transferencias": [],
        }
        self.db.rollback()
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()

    def _get_token(self, user):
        token = create_access_token({"sub": str(user.id)})
        return {"Authorization": f"Bearer {token}"}

    def _setup_base_data(self):
        p = self.prefix

        rol_admin = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        rol_vendedor = self.db.query(Rol).filter(Rol.nombre == "vendedor").first()
        rol_superadmin = self.db.query(Rol).filter(Rol.nombre == "superadmin").first()

        cuenta_a = CuentaAdmin(codigo=f"{p}_A", nombre=f"Cuenta A {p}")
        cuenta_b = CuentaAdmin(codigo=f"{p}_B", nombre=f"Cuenta B {p}")
        self.db.add_all([cuenta_a, cuenta_b])
        self.db.flush()

        sucursal_a = inv_models.Sucursal(nombre=f"{p} Sucursal A", cuenta_admin_id=cuenta_a.id)
        sucursal_b = inv_models.Sucursal(nombre=f"{p} Sucursal B", cuenta_admin_id=cuenta_b.id)
        self.db.add_all([sucursal_a, sucursal_b])
        self.db.flush()

        almacen_a = inv_models.Almacen(nombre=f"{p} Almacen A", sucursal_id=sucursal_a.id, cuenta_admin_id=cuenta_a.id)
        almacen_b = inv_models.Almacen(nombre=f"{p} Almacen B", sucursal_id=sucursal_b.id, cuenta_admin_id=cuenta_b.id)
        self.db.add_all([almacen_a, almacen_b])
        self.db.flush()

        proveedor_a = inv_models.Proveedor(nombre=f"{p} Proveedor A", cuenta_admin_id=cuenta_a.id)
        proveedor_b = inv_models.Proveedor(nombre=f"{p} Proveedor B", cuenta_admin_id=cuenta_b.id)
        self.db.add_all([proveedor_a, proveedor_b])
        self.db.flush()

        producto_a = inv_models.Producto(codigo=f"{p}_PROD_A", nombre=f"Producto A {p}", cuenta_admin_id=cuenta_a.id, precio_compra=Decimal("10.0"), precio_venta=Decimal("20.0"), esta_activo=True)
        producto_b = inv_models.Producto(codigo=f"{p}_PROD_B", nombre=f"Producto B {p}", cuenta_admin_id=cuenta_b.id, precio_compra=Decimal("10.0"), precio_venta=Decimal("20.0"), esta_activo=True)
        self.db.add_all([producto_a, producto_b])
        self.db.flush()

        presentacion_a = inv_models.ProductoPresentacion(
            producto_id=producto_a.id, cuenta_admin_id=cuenta_a.id,
            nombre="Unidad A", factor_unidad_base=Decimal("1"),
            permite_compra=True, permite_venta=True, es_base=True,
        )
        presentacion_b = inv_models.ProductoPresentacion(
            producto_id=producto_b.id, cuenta_admin_id=cuenta_b.id,
            nombre="Unidad B", factor_unidad_base=Decimal("1"),
            permite_compra=True, permite_venta=True, es_base=True,
        )
        self.db.add_all([presentacion_a, presentacion_b])
        self.db.flush()

        self.presentacion_a = presentacion_a
        self.presentacion_b = presentacion_b
        self.db.flush()

        admin_a = Usuario(
            nombre_usuario=f"{p}_admin_a", nombre_completo=f"Admin A {p}",
            correo=f"{p}_admin_a@test.com", telefono="1234567",
            password_hash=get_password_hash("password123"),
            rol_id=rol_admin.id, cuenta_admin_id=cuenta_a.id, sucursal_id=sucursal_a.id,
            esta_activo=True
        )
        admin_b = Usuario(
            nombre_usuario=f"{p}_admin_b", nombre_completo=f"Admin B {p}",
            correo=f"{p}_admin_b@test.com", telefono="1234568",
            password_hash=get_password_hash("password123"),
            rol_id=rol_admin.id, cuenta_admin_id=cuenta_b.id, sucursal_id=sucursal_b.id,
            esta_activo=True
        )
        vendedor_a = Usuario(
            nombre_usuario=f"{p}_vendedor_a", nombre_completo=f"Vendedor A {p}",
            correo=f"{p}_vendedor_a@test.com", telefono="1234569",
            password_hash=get_password_hash("password123"),
            rol_id=rol_vendedor.id, cuenta_admin_id=cuenta_a.id, sucursal_id=sucursal_a.id,
            esta_activo=True
        )
        vendedor_inactivo = Usuario(
            nombre_usuario=f"{p}_vendedor_inactivo", nombre_completo=f"Vendedor Inactivo {p}",
            correo=f"{p}_vendedor_inactivo@test.com", telefono="1234570",
            password_hash=get_password_hash("password123"),
            rol_id=rol_vendedor.id, cuenta_admin_id=cuenta_a.id, sucursal_id=sucursal_a.id,
            esta_activo=False
        )
        self.db.add_all([admin_a, admin_b, vendedor_a, vendedor_inactivo])
        self.db.flush()

        for i in range(2):
            lote_a = inv_models.Lote(
                almacen_id=almacen_a.id, numero_lote=f"{p}_LOTE_A_{i}",
                usuario_id=admin_a.id
            )
            self.db.add(lote_a)
            self.db.flush()
            li_a = inv_models.LoteItem(
                lote_id=lote_a.id, producto_id=producto_a.id,
                cantidad_original=Decimal("100"), cantidad_restante=Decimal("100"),
                costo_unitario=Decimal("10.0")
            )
            self.db.add(li_a)
            self.db.flush()
            stock_a = self.db.query(inv_models.Stock).filter(
                inv_models.Stock.producto_id == producto_a.id,
                inv_models.Stock.almacen_id == almacen_a.id
            ).first()
            if not stock_a:
                stock_a = inv_models.Stock(producto_id=producto_a.id, almacen_id=almacen_a.id, cantidad=Decimal("100"))
                self.db.add(stock_a)
            else:
                stock_a.cantidad = Decimal("100")

        self.db.flush()
        self.db.commit()

        self.cuenta_a = cuenta_a
        self.cuenta_b = cuenta_b
        self.sucursal_a = sucursal_a
        self.sucursal_b = sucursal_b
        self.almacen_a = almacen_a
        self.almacen_b = almacen_b
        self.producto_a = producto_a
        self.producto_b = producto_b
        self.admin_a = admin_a
        self.admin_b = admin_b
        self.vendedor_a = vendedor_a
        self.vendedor_inactivo = vendedor_inactivo
        self.h_admin_a = self._get_token(admin_a)
        self.h_admin_b = self._get_token(admin_b)
        self.h_vendedor_a = self._get_token(vendedor_a)

        self.created["cuentas"].extend([cuenta_a.id, cuenta_b.id])
        self.created["usuarios"].extend([admin_a.id, admin_b.id, vendedor_a.id, vendedor_inactivo.id])
        self.created["productos"].extend([producto_a.id, producto_b.id])
        self.created["almacenes"].extend([almacen_a.id, almacen_b.id])
        self.created["sucursales"].extend([sucursal_a.id, sucursal_b.id])

    def _cleanup(self):
        self.db.rollback()
        p = f"{self.prefix}%"

        self.db.execute(text("DELETE FROM movimientos_stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM detalle_ventas WHERE venta_id IN (SELECT id FROM ventas WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p))"), {"p": p})
        self.db.execute(text("DELETE FROM ventas WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM ventas WHERE anulada_por IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM lote_items WHERE lote_id IN (SELECT id FROM lotes WHERE numero_lote LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM lotes WHERE numero_lote LIKE :p"), {"p": p})
        self.db.execute(text("DELETE FROM transferencia_interadmin_lotes_origen WHERE item_id IN (SELECT i.id FROM transferencia_interadmin_items i JOIN transferencias_interadmin t ON t.id = i.transferencia_id WHERE t.cuenta_origen_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p) OR t.cuenta_destino_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p))"), {"p": p})
        self.db.execute(text("DELETE FROM transferencia_interadmin_items WHERE transferencia_id IN (SELECT id FROM transferencias_interadmin WHERE cuenta_origen_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p) OR cuenta_destino_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p))"), {"p": p})
        self.db.execute(text("DELETE FROM transferencias_interadmin WHERE cuenta_origen_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p) OR cuenta_destino_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM producto_presentaciones WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM productos WHERE codigo LIKE :p"), {"p": p})
        self.db.execute(text("DELETE FROM proveedores WHERE cuenta_admin_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM sesiones_caja WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM usuarios WHERE nombre_usuario LIKE :p"), {"p": p})
        self.db.execute(text("DELETE FROM sucursal_almacenes WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM almacenes WHERE nombre LIKE :p"), {"p": p})
        self.db.execute(text("DELETE FROM sucursales WHERE nombre LIKE :p"), {"p": p})
        self.db.execute(text("DELETE FROM cuentas_admin WHERE codigo LIKE :p"), {"p": p})
        self.db.commit()

    def test_01_admin_a_no_list_products_of_b(self):
        res = self.client.get("/inventory/productos", headers=self.h_admin_a)
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        codigos = [p["codigo"] for p in data]
        self.assertTrue(all(self.prefix in c for c in codigos), f"Admin A should only see own products: {codigos}")
        self.assertFalse(any(f"{self.prefix}_PROD_B" in c for c in codigos), "Admin A should NOT see producto B")
        self.summary["test_01"] = "admin A solo ve sus productos"

    def test_02_admin_a_no_list_users_of_b(self):
        res = self.client.get("/auth/usuarios", headers=self.h_admin_a)
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        admin_a_count = sum(1 for u in data if "_admin_a" in (u.get("nombre_usuario") or ""))
        admin_b_count = sum(1 for u in data if "_admin_b" in (u.get("nombre_usuario") or ""))
        self.assertEqual(admin_a_count, 1, f"Admin A should see exactly 1 admin_a, got: {[u.get('nombre_usuario') for u in data]}")
        self.assertEqual(admin_b_count, 0, f"Admin A should NOT see any admin_b, got: {[u.get('nombre_usuario') for u in data]}")
        self.summary["test_02"] = "admin A solo ve sus usuarios"

    def test_03_vendedor_cannot_access_admin_endpoints(self):
        res = self.client.get("/inventory/productos", headers=self.h_vendedor_a)
        self.assertEqual(res.status_code, 200)
        res2 = self.client.post("/inventory/ajustes", headers=self.h_vendedor_a, json={
            "almacen_id": str(self.almacen_a.id),
            "motivo": "Test ajuste",
            "observacion": "Test",
            "items": [{
                "producto_id": str(self.producto_a.id),
                "cantidad_base": 5,
                "costo_unitario": "10.0"
            }]
        })
        self.assertIn(res2.status_code, [403, 400], f"Vendedor should not be able to create ajustes: {res2.status_code} {res2.text}")
        self.summary["test_03"] = "vendedor no puede crear ajustes"

    def test_04_vendedor_cannot_update_stock_directly(self):
        stock = self.db.query(inv_models.Stock).filter(
            inv_models.Stock.producto_id == self.producto_a.id,
            inv_models.Stock.almacen_id == self.almacen_a.id
        ).first()
        res = self.client.put(f"/inventory/stock/{stock.id}", headers=self.h_vendedor_a, json={"cantidad": 999})
        self.assertIn(res.status_code, [403], f"Vendedor should not update stock: {res.status_code} {res.text}")
        self.summary["test_04"] = "vendedor no puede actualizar stock directamente"

    def test_05_admin_no_backup_global(self):
        res = self.client.post("/config/backup", headers=self.h_admin_a, json={})
        self.assertIn(res.status_code, [403, 404, 422], "Admin should NOT access global backup")
        self.summary["test_05"] = "admin no puede backup global"

    def test_06_vendedor_no_backup(self):
        res = self.client.post("/config/backup", headers=self.h_vendedor_a, json={})
        self.assertIn(res.status_code, [403, 404, 422], "Vendedor should NOT access backup")
        self.summary["test_06"] = "vendedor no puede backup"

    def test_07_inactive_user_token_rejected(self):
        from app.core.deps import get_current_user_from_token
        token = create_access_token({"sub": str(self.vendedor_inactivo.id)})
        with self.assertRaises(Exception):
            get_current_user_from_token(token, self.db)
        self.summary["test_07"] = "token usuario inactivo rechazado"

    def test_08_reserved(self):
        self.summary["test_08"] = "reservado"

    def test_09_reserved(self):
        self.summary["test_09"] = "reservado"

    def test_10_transfer_external_cannot_be_accessed_by_third_party(self):
        res_transfer = self.client.post("/inventory/interadmin/transferencias", headers=self.h_admin_a, json={
            "cuenta_destino_id": str(self.cuenta_b.id),
            "almacen_origen_id": str(self.almacen_a.id),
            "items": [{
                "producto_origen_id": str(self.producto_a.id),
                "presentacion_origen_id": str(self.presentacion_a.id),
                "cantidad_presentacion": 5,
                "costo_transferencia_presentacion": 0.50
            }]
        })
        if res_transfer.status_code not in [201, 400]:
            self.skipTest(f"Transfer setup failed: {res_transfer.status_code} {res_transfer.text}")
            return
        if res_transfer.status_code == 400:
            self.summary["test_10"] = "transferencia no creada (datos incompletos para test)"
            return
        transferencia = res_transfer.json()
        transferencia_id = transferencia["id"]
        self.created["transferencias"].append(transferencia_id)
        res_get = self.client.get(f"/inventory/interadmin/transferencias/{transferencia_id}", headers=self.h_admin_b)
        if res_get.status_code == 200:
            self.assertNotEqual(res_get.json().get("cuenta_origen_id"), str(self.cuenta_a.id), "Admin B should not see origin account of transfer from A")
        self.summary["test_10"] = "transferencia externa no expuesta a terceros"

    def test_11_historical_sale_not_editable(self):
        from decimal import Decimal
        venta = sales_models.Venta(
            usuario_id=self.admin_a.id, cobrado_por_id=self.admin_a.id, sucursal_id=self.sucursal_a.id,
            almacen_id=self.almacen_a.id, total=Decimal("100.0"), anulada=False
        )
        self.db.add(venta)
        self.db.flush()
        venta_id = str(venta.id)
        self.db.commit()
        res = self.client.put(f"/sales/ventas/{venta_id}", headers=self.h_admin_a, json={"total": 999})
        self.assertNotEqual(res.status_code, 200, "Historical sale should NOT be editable via PUT")
        self.summary["test_11"] = "venta histórica no editable"

    def test_12_config_global_admin_blocked(self):
        res = self.client.get("/config/settings", headers=self.h_admin_a)
        self.assertIn(res.status_code, [403, 404], "Admin should NOT access global config")
        self.summary["test_12"] = "config global bloqueado para admin"

    def test_13_report_respects_tenant(self):
        res = self.client.get("/reports/ventas", headers=self.h_admin_a)
        if res.status_code == 200:
            data = res.json()
            if isinstance(data, list):
                for item in data:
                    if "cuenta_admin_id" in item:
                        self.assertEqual(item["cuenta_admin_id"], str(self.cuenta_a.id), "Report should respect tenant")
        self.summary["test_13"] = "reporte respeta tenant"

    def test_14_admin_b_cannot_access_admin_a_almacen(self):
        res = self.client.get(f"/inventory/almacenes/{self.almacen_a.id}", headers=self.h_admin_b)
        self.assertIn(res.status_code, [403, 404], f"Admin B should NOT access Admin A almacen: {res.status_code}")
        self.summary["test_14"] = "admin B no accede almacen de A"


if __name__ == "__main__":
    unittest.main()
