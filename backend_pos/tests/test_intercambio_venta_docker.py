import json
import unittest
from decimal import Decimal
from uuid import UUID, uuid4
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

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)


class IntercambioVentaDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QAX_{uuid4().hex[:10]}"
        self.client = RealHttpClient()
        self.summary = {}
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("INTERCAMBIO_DOCKER_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

    def _cleanup(self):
        self.db.rollback()
        venta_ids = [v.id for v in self.db.query(sales_models.Venta).filter(sales_models.Venta.sucursal_id == self.suc_a.id).all()]
        producto_ids = [self.prod_a.id]
        almacen_ids = [self.alm_a.id]
        presentacion_ids = [self.base_a.id]
        usuario_ids = [self.admin_a.id]
        if venta_ids:
            self.db.execute(text("DELETE FROM venta_reversion_lotes WHERE reversion_id IN (SELECT id FROM venta_reversiones WHERE venta_id IN :vids)"), {"vids": tuple(venta_ids)})
            self.db.execute(text("DELETE FROM venta_reversiones WHERE venta_id IN :vids"), {"vids": tuple(venta_ids)})
            self.db.execute(text("DELETE FROM devolucion_lotes WHERE devolucion_id IN (SELECT id FROM devoluciones WHERE venta_id IN :vids)"), {"vids": tuple(venta_ids)})
            self.db.execute(text("DELETE FROM detalle_devoluciones WHERE devolucion_id IN (SELECT id FROM devoluciones WHERE venta_id IN :vids)"), {"vids": tuple(venta_ids)})
            self.db.execute(text("UPDATE devoluciones SET venta_intercambio_id = NULL WHERE venta_id IN :vids"), {"vids": tuple(venta_ids)})
            self.db.execute(text("DELETE FROM devoluciones WHERE venta_id IN :vids"), {"vids": tuple(venta_ids)})
            self.db.execute(text("DELETE FROM detalle_venta_lotes WHERE detalle_venta_id IN (SELECT id FROM detalle_ventas WHERE venta_id IN :vids)"), {"vids": tuple(venta_ids)})
            self.db.execute(text("DELETE FROM detalle_ventas WHERE venta_id IN :vids"), {"vids": tuple(venta_ids)})
            self.db.execute(text("UPDATE ventas SET venta_original_id = NULL WHERE id IN :vids"), {"vids": tuple(venta_ids)})
            self.db.execute(text("DELETE FROM ventas WHERE id IN :vids"), {"vids": tuple(venta_ids)})
        self.db.execute(text("DELETE FROM detalle_compras WHERE compra_id IN (SELECT id FROM compras WHERE numero_factura LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("UPDATE lotes SET movimiento_id = NULL WHERE almacen_id IN :aids"), {"aids": tuple(almacen_ids)})
        self.db.execute(text("UPDATE movimientos_stock SET lote_item_id = NULL WHERE producto_id IN :pids"), {"pids": tuple(producto_ids)})
        self.db.execute(text("DELETE FROM lote_items WHERE producto_id IN :pids"), {"pids": tuple(producto_ids)})
        self.db.execute(text("DELETE FROM compras WHERE numero_factura LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM lotes WHERE almacen_id IN :aids"), {"aids": tuple(almacen_ids)})
        self.db.execute(text("DELETE FROM movimientos_stock WHERE producto_id IN :pids"), {"pids": tuple(producto_ids)})
        self.db.execute(text("DELETE FROM movimientos_caja WHERE sesion_caja_id IN (SELECT id FROM sesiones_caja WHERE usuario_id IN :uids)"), {"uids": tuple(usuario_ids)})
        self.db.execute(text("DELETE FROM sesiones_caja WHERE usuario_id IN :uids"), {"uids": tuple(usuario_ids)})
        self.db.query(inv_models.Stock).filter(inv_models.Stock.producto_id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.SucursalPresentacionPrecio).filter(inv_models.SucursalPresentacionPrecio.presentacion_id.in_(presentacion_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.SucursalProducto).filter(inv_models.SucursalProducto.producto_id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.ProductoPresentacion).filter(inv_models.ProductoPresentacion.id.in_(presentacion_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.Producto).filter(inv_models.Producto.id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.Proveedor).filter(inv_models.Proveedor.id == self.prov_a.id).delete(synchronize_session=False)
        self.db.query(inv_models.SucursalAlmacen).filter(inv_models.SucursalAlmacen.almacen_id.in_(almacen_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.Almacen).filter(inv_models.Almacen.id.in_(almacen_ids)).delete(synchronize_session=False)
        self.db.execute(text("DELETE FROM notificaciones WHERE usuario_id IN :uids"), {"uids": tuple(usuario_ids)})
        self.db.query(Usuario).filter(Usuario.id.in_(usuario_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id == self.suc_a.id).delete(synchronize_session=False)
        self.db.query(CuentaAdmin).filter(CuentaAdmin.id == self.cuenta_a.id).delete(synchronize_session=False)
        self.db.commit()

    def _perm(self, code):
        perm = self.db.query(Permiso).filter(Permiso.codigo == code).first()
        self.assertIsNotNone(perm, code)
        return perm

    def _token(self, user):
        return {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}

    def _setup_base_data(self):
        admin_role = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        if not admin_role:
            admin_role = Rol(nombre="admin", descripcion="QA Intercambio admin")
            admin_role.permisos = [self._perm(p) for p in ["operaciones", "inventario", "stock_ajustar", "editar"]]
            self.db.add(admin_role)
            self.db.flush()

        self.cuenta_a = CuentaAdmin(nombre=f"{self.prefix} Cuenta A", codigo=f"{self.prefix}_A", esta_activo=True)
        self.db.add(self.cuenta_a)
        self.db.flush()

        self.suc_a = inv_models.Sucursal(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Sucursal A")
        self.db.add(self.suc_a)
        self.db.flush()

        self.alm_a = inv_models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Principal A")
        self.db.add(self.alm_a)
        self.db.flush()
        self.suc_a.almacen_principal_id = self.alm_a.id
        self.db.add(inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.alm_a.id, es_principal=True))

        self.prov_a = inv_models.Proveedor(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Proveedor A")
        self.db.add(self.prov_a)
        self.db.flush()

        self.prod_a = inv_models.Producto(
            cuenta_admin_id=self.cuenta_a.id, codigo=f"{self.prefix}_PROD_A", nombre=f"{self.prefix} Producto A",
            proveedor_id=self.prov_a.id, precio_compra=Decimal("0.40"), precio_venta=Decimal("10.00"),
            unidad="unidad", stock_minimo=Decimal("0"), controlar_stock=True, equivalencia_litros=Decimal("1"),
        )
        self.db.add(self.prod_a)
        self.db.flush()

        self.base_a = inv_models.ProductoPresentacion(producto_id=self.prod_a.id, cuenta_admin_id=self.cuenta_a.id, nombre="Unidad", factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True)
        self.db.add(self.base_a)
        self.db.flush()

        self.admin_a = Usuario(nombre_usuario=f"{self.prefix}_admin_a", correo=f"{self.prefix}_admin_a@example.test", password_hash=get_password_hash("secret"), rol_id=admin_role.id, cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True)
        self.db.add(self.admin_a)
        self.db.flush()

        self.db.add(inv_models.SucursalProducto(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, producto_id=self.prod_a.id, esta_habilitado_venta=True))
        self.db.add(inv_models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, presentacion_id=self.base_a.id, precio_venta=Decimal("10.00"), precio_minimo=Decimal("1.00"), esta_activo=True))
        self.db.add(inv_models.Stock(producto_id=self.prod_a.id, almacen_id=self.alm_a.id, cantidad=Decimal("0")))
        self.db.commit()

        self.h_admin_a = self._token(self.admin_a)

    def _entrada_directa(self, cantidad="100", costo="4"):
        res = self.client.post("/inventory/movimientos/entradas-bulk", headers=self.h_admin_a, json={
            "almacen_id": str(self.alm_a.id),
            "proveedor_id": str(self.prov_a.id),
            "numero_factura": f"{self.prefix}-FAC-{uuid4().hex[:8]}",
            "items": [{
                "producto_id": str(self.prod_a.id), "presentacion_id": str(self.base_a.id),
                "cantidad": float(Decimal(cantidad)), "cantidad_presentacion": float(Decimal(cantidad)),
                "precio_compra": float(Decimal(costo)), "precio_venta": 10, "actualizar_precios": False, "crear_lote": True,
            }],
        })
        self.assertEqual(res.status_code, 200, res.text)

    def _abrir_caja(self):
        res = self.client.post("/sales/sesiones-caja", headers=self.h_admin_a, json={"sucursal_id": str(self.suc_a.id), "monto_apertura": 0})
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()["id"]

    def _crear_venta(self, cantidad):
        cant = Decimal(str(cantidad))
        precio = Decimal("10.00")
        total = (cant * precio).quantize(Decimal("0.01"))
        res = self.client.post("/sales/ventas", headers=self.h_admin_a, json={
            "sucursal_id": str(self.suc_a.id), "almacen_id": str(self.alm_a.id),
            "total_bruto": float(total), "total": float(total), "descuento": 0, "descuento_tipo": "bs", "metodo_pago": "efectivo",
            "pagos": [{"metodo_pago": "efectivo", "monto": float(total), "monto_recibido": float(total)}],
            "detalles": [{
                "producto_id": str(self.prod_a.id), "presentacion_id": str(self.base_a.id),
                "cantidad": float(cant), "cantidad_presentacion": float(cant), "cantidad_base": float(cant),
                "factor_unidad_base_snapshot": 1, "unidad_base_snapshot": "unidad",
                "presentacion_nombre_snapshot": "Unidad", "producto_nombre_snapshot": self.prod_a.nombre,
                "producto_codigo_snapshot": self.prod_a.codigo, "costo_unitario": 4.0,
                "precio_unitario": float(precio), "subtotal": float(total),
            }],
        })
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()

    def _detalle_venta_id(self, venta_id):
        det = self.db.query(sales_models.DetalleVenta).filter(sales_models.DetalleVenta.venta_id == UUID(venta_id)).first()
        return str(det.id)

    def _stock(self):
        self.db.expire_all()
        stock = self.db.query(inv_models.Stock).filter_by(producto_id=self.prod_a.id, almacen_id=self.alm_a.id).first()
        return Decimal(str(stock.cantidad if stock else 0))

    def _venta_nueva_payload(self, cantidad, credito="0"):
        cant = Decimal(str(cantidad))
        precio = Decimal("10.00")
        total = (cant * precio).quantize(Decimal("0.01"))
        # El crédito de intercambio (total de la devolución) reduce el total a cobrar;
        # los pagos deben sumar solo la diferencia pendiente.
        a_cobrar = max(Decimal("0.00"), (total - Decimal(str(credito))).quantize(Decimal("0.01")))
        pagos = [{"metodo_pago": "efectivo", "monto": float(a_cobrar), "monto_recibido": float(a_cobrar)}] if a_cobrar > 0 else []
        return {
            "sucursal_id": str(self.suc_a.id), "total_bruto": float(total), "total": float(total),
            "descuento": 0, "descuento_tipo": "bs", "metodo_pago": "efectivo",
            "pagos": pagos,
            "detalles": [{
                "producto_id": str(self.prod_a.id), "presentacion_id": str(self.base_a.id),
                "cantidad": float(cant), "cantidad_presentacion": float(cant), "cantidad_base": float(cant),
                "factor_unidad_base_snapshot": 1, "unidad_base_snapshot": "unidad",
                "precio_unitario": float(precio), "subtotal": float(total),
            }],
        }

    def test_01_intercambio_cobra_diferencia(self):
        """Devuelve 5 (credito 50), lleva 8 (bruto 80) => cobra diferencia 30."""
        self._entrada_directa("100", "4")
        self._abrir_caja()
        venta = self._crear_venta(5)
        stock_tras_venta = self._stock()
        detalle_id = self._detalle_venta_id(venta["id"])

        res = self.client.post(f"/sales/ventas/{venta['id']}/intercambio", headers=self.h_admin_a, json={
            "motivo": "QA intercambio cobra diferencia",
            "devolucion": {
                "venta_id": venta["id"], "sucursal_id": str(self.suc_a.id), "total": 50.0, "motivo": "QA",
                "detalles": [{"detalle_venta_id": detalle_id, "producto_id": str(self.prod_a.id), "cantidad": 5, "costo_unitario": 4.0, "precio_unitario": 10.0, "subtotal": 50.0}],
            },
            "venta_nueva": self._venta_nueva_payload(8, credito="50"),
        })
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertAlmostEqual(data["credito_aplicado"], 50.0)
        self.assertEqual(data["diferencia_devuelta_efectivo"], 0)

        self.db.expire_all()
        venta_nueva = self.db.query(sales_models.Venta).filter(sales_models.Venta.id == UUID(data["venta_intercambio_id"])).first()
        self.assertEqual(venta_nueva.total, Decimal("30.00"))
        self.assertEqual(venta_nueva.total_bruto, Decimal("80.00"))
        self.assertEqual(venta_nueva.credito_intercambio_aplicado, Decimal("50.00"))

        # Stock: +5 por devolución (bueno), -8 por venta nueva => neto -3 respecto a tras-venta-original
        self.assertEqual(self._stock(), stock_tras_venta + Decimal("5") - Decimal("8"))
        self.summary["cobra_diferencia"] = f"venta_nueva.total={venta_nueva.total}, bruto={venta_nueva.total_bruto}, credito={venta_nueva.credito_intercambio_aplicado}"

    def test_02_intercambio_devuelve_sobrante_en_efectivo(self):
        """Devuelve 5 (credito 50), lleva 2 (bruto 20) => sobran 30 en efectivo (egreso caja)."""
        self._entrada_directa("100", "4")
        sesion_id = self._abrir_caja()
        venta = self._crear_venta(5)
        detalle_id = self._detalle_venta_id(venta["id"])

        res = self.client.post(f"/sales/ventas/{venta['id']}/intercambio", headers=self.h_admin_a, json={
            "motivo": "QA intercambio sobrante",
            "devolucion": {
                "venta_id": venta["id"], "sucursal_id": str(self.suc_a.id), "total": 50.0, "motivo": "QA",
                "detalles": [{"detalle_venta_id": detalle_id, "producto_id": str(self.prod_a.id), "cantidad": 5, "costo_unitario": 4.0, "precio_unitario": 10.0, "subtotal": 50.0}],
            },
            "venta_nueva": self._venta_nueva_payload(2, credito="50"),
        })
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(data["diferencia_devuelta_efectivo"], 30.0)

        self.db.expire_all()
        venta_nueva = self.db.query(sales_models.Venta).filter(sales_models.Venta.id == UUID(data["venta_intercambio_id"])).first()
        self.assertEqual(venta_nueva.total, Decimal("0.00"))
        self.assertEqual(venta_nueva.credito_intercambio_aplicado, Decimal("20.00"))

        mov = self.db.query(sales_models.MovimientoCaja).filter(
            sales_models.MovimientoCaja.sesion_caja_id == UUID(sesion_id),
            sales_models.MovimientoCaja.tipo == "egreso",
        ).order_by(sales_models.MovimientoCaja.id.desc()).first()
        self.assertIsNotNone(mov)
        self.assertEqual(mov.monto, Decimal("30.00"))
        self.summary["sobrante_egreso"] = f"monto={mov.monto}, concepto={mov.concepto}"

    def test_03_intercambio_falla_no_deja_nada_a_medias(self):
        """Si la venta nueva falla (stock insuficiente), la devolucion tampoco debe quedar aplicada."""
        self._entrada_directa("100", "4")
        self._abrir_caja()
        venta = self._crear_venta(5)
        stock_antes = self._stock()
        detalle_id = self._detalle_venta_id(venta["id"])

        payload_imposible = self._venta_nueva_payload(1)
        payload_imposible["detalles"][0]["cantidad"] = 999999
        payload_imposible["detalles"][0]["cantidad_presentacion"] = 999999
        payload_imposible["detalles"][0]["cantidad_base"] = 999999
        # Pagos coherentes con la cantidad imposible: así la falla proviene del stock, no de la validación de pagos.
        imposible_total = 999999 * 10.0
        payload_imposible["pagos"] = [{"metodo_pago": "efectivo", "monto": imposible_total, "monto_recibido": imposible_total}]

        res = self.client.post(f"/sales/ventas/{venta['id']}/intercambio", headers=self.h_admin_a, json={
            "motivo": "QA intercambio fallido",
            "devolucion": {
                "venta_id": venta["id"], "sucursal_id": str(self.suc_a.id), "total": 50.0, "motivo": "QA",
                "detalles": [{"detalle_venta_id": detalle_id, "producto_id": str(self.prod_a.id), "cantidad": 5, "costo_unitario": 4.0, "precio_unitario": 10.0, "subtotal": 50.0}],
            },
            "venta_nueva": payload_imposible,
        })
        self.assertEqual(res.status_code, 400, res.text)

        self.db.expire_all()
        self.assertEqual(self._stock(), stock_antes, "el stock no debe cambiar si la venta nueva falla")
        devolucion = self.db.query(sales_models.Devolucion).filter(sales_models.Devolucion.venta_id == UUID(venta["id"])).first()
        self.assertIsNone(devolucion, "la devolucion no debe quedar persistida si la operacion completa falla")
        det = self.db.query(sales_models.DetalleVenta).filter(sales_models.DetalleVenta.id == UUID(detalle_id)).first()
        self.assertEqual(det.cantidad_devuelta or Decimal("0"), Decimal("0"))
        self.summary["atomicidad"] = "stock intacto, sin devolucion persistida, cantidad_devuelta=0 tras fallo forzado"


if __name__ == "__main__":
    unittest.main()
