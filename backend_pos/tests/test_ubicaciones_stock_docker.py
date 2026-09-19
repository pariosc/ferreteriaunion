"""QA end-to-end de "ubicaciones con cantidad" (picking fisico por almacen).

Ejercita, via API y sobre la BD real (patron docker, self-cleaning por prefijo):
  crear ubicaciones -> entradas (con y sin ubicacion explicita) -> venta auto por
  prioridad -> venta con ubicacion manual -> anulacion -> devolucion -> correccion
  -> transferencia interna -> conteo fisico con desglose autoritativo.

En cada paso verifica el invariante: SUM(stock_ubicacion.cantidad) == stock.cantidad
para el producto+almacen (cuando el almacen tiene ubicaciones definidas).
"""
import json
import os
import unittest
from decimal import Decimal
from uuid import UUID, uuid4
from urllib.error import HTTPError
from urllib.parse import urlencode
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
    def __init__(self, base_url="http://127.0.0.1:9000"):
        self.base_url = base_url.rstrip("/")

    def request(self, method, path, headers=None, json_body=None, params=None):
        qs = f"?{urlencode(params, doseq=True)}" if params else ""
        data = None
        req_headers = {"Content-Type": "application/json"}
        if headers:
            req_headers.update(headers)
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
        req = Request(f"{self.base_url}{path}{qs}", data=data, headers=req_headers, method=method)
        try:
            with urlopen(req, timeout=30) as resp:
                return HttpResponse(resp.status, resp.read().decode("utf-8"))
        except HTTPError as exc:
            return HttpResponse(exc.code, exc.read().decode("utf-8"))

    def get(self, path, headers=None, params=None):
        return self.request("GET", path, headers=headers, params=params)

    def post(self, path, headers=None, json=None):
        return self.request("POST", path, headers=headers, json_body=json)

    def put(self, path, headers=None, json=None):
        return self.request("PUT", path, headers=headers, json_body=json)

    def patch(self, path, headers=None, json=None):
        return self.request("PATCH", path, headers=headers, json_body=json)

    def delete(self, path, headers=None):
        return self.request("DELETE", path, headers=headers)


class UbicacionesStockDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QAUB_{uuid4().hex[:8]}"
        self.client = RealHttpClient(os.getenv("INVENTORY_E2E_BASE_URL", "http://127.0.0.1:8000"))
        self.summary = {}
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("UBICACIONES_STOCK_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

    # ---------------- setup ----------------

    def _perm(self, code):
        perm = self.db.query(Permiso).filter(Permiso.codigo == code).first()
        self.assertIsNotNone(perm, code)
        return perm

    def _token(self, user):
        return {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}

    def _setup_base_data(self):
        p = self.prefix
        admin_role = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        if not admin_role:
            admin_role = Rol(nombre="admin", descripcion=f"{p} admin")
            admin_role.permisos = [self._perm(c) for c in [
                "inventario", "operaciones", "stock_ajustar", "editar", "reportes",
                "dashboard", "ventas", "ventas_anular", "ventas_devolucion", "caja", "caja_abrir",
            ]]
            self.db.add(admin_role)
            self.db.flush()

        self.cuenta = CuentaAdmin(nombre=f"{p} Cuenta", codigo=f"{p}_C", esta_activo=True)
        self.db.add(self.cuenta)
        self.db.flush()

        self.suc = inv_models.Sucursal(cuenta_admin_id=self.cuenta.id, nombre=f"{p} Sucursal")
        self.db.add(self.suc)
        self.db.flush()

        self.alm_a = inv_models.Almacen(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc.id, nombre=f"{p} Almacen A")
        self.alm_b = inv_models.Almacen(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc.id, nombre=f"{p} Almacen B")
        self.db.add_all([self.alm_a, self.alm_b])
        self.db.flush()
        self.suc.almacen_principal_id = self.alm_a.id
        self.db.add_all([
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc.id, almacen_id=self.alm_a.id, es_principal=True),
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc.id, almacen_id=self.alm_b.id, es_principal=False),
        ])

        self.prov = inv_models.Proveedor(cuenta_admin_id=self.cuenta.id, nombre=f"{p} Proveedor")
        self.db.add(self.prov)
        self.db.flush()

        self.prod = inv_models.Producto(
            cuenta_admin_id=self.cuenta.id, codigo=f"{p}_P", nombre=f"{p} Producto P",
            marca=f"{p} Marca",
            proveedor_id=self.prov.id, precio_compra=Decimal("4.00"), precio_venta=Decimal("10.00"),
            unidad="unidad", stock_minimo=Decimal("8"), controlar_stock=True, esta_activo=True,
            equivalencia_litros=Decimal("1"),
        )
        self.db.add(self.prod)
        self.db.flush()

        self.pres = inv_models.ProductoPresentacion(
            producto_id=self.prod.id, cuenta_admin_id=self.cuenta.id, nombre="Unidad",
            factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True,
        )
        self.db.add(self.pres)
        self.db.flush()

        self.admin = Usuario(
            nombre_usuario=f"{p}_admin", nombre_completo=f"{p} Admin", correo=f"{p}_admin@example.test",
            password_hash=get_password_hash("secret"), rol_id=admin_role.id,
            cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc.id, esta_activo=True,
        )
        self.db.add(self.admin)
        self.db.flush()

        self.cliente = sales_models.Cliente(cuenta_admin_id=self.cuenta.id, nombre_completo=f"{p} Cliente", nit="0")
        self.db.add(self.cliente)
        self.db.flush()

        self.db.add_all([
            inv_models.SucursalProducto(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc.id, producto_id=self.prod.id, esta_habilitado_venta=True),
            inv_models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc.id, presentacion_id=self.pres.id, precio_venta=Decimal("10.00"), precio_minimo=Decimal("5.00"), esta_activo=True),
            inv_models.Stock(producto_id=self.prod.id, almacen_id=self.alm_a.id, cantidad=Decimal("0")),
            inv_models.Stock(producto_id=self.prod.id, almacen_id=self.alm_b.id, cantidad=Decimal("0")),
        ])
        self.db.commit()

        self.h = self._token(self.admin)

        res = self.client.post("/sales/sesiones-caja", headers=self.h, json={"sucursal_id": str(self.suc.id), "monto_apertura": 0})
        self.assertEqual(res.status_code, 201, res.text)

    # ---------------- helpers ----------------

    def _crear_ubicacion(self, almacen, nombre, prioridad):
        res = self.client.post(f"/inventory/almacenes/{almacen.id}/ubicaciones", headers=self.h, json={
            "nombre": nombre, "prioridad": prioridad,
        })
        self.assertEqual(res.status_code, 201, res.text)
        return UUID(res.json()["id"])

    def _entrada(self, almacen, cantidad, costo, ubicacion_id=None):
        item = {
            "producto_id": str(self.prod.id), "presentacion_id": str(self.pres.id),
            "cantidad": float(cantidad), "cantidad_presentacion": float(cantidad),
            "precio_compra": float(costo), "precio_venta": 10,
            "actualizar_precios": False, "crear_lote": True,
        }
        if ubicacion_id:
            item["ubicacion_id"] = str(ubicacion_id)
        res = self.client.post("/inventory/movimientos/entradas-bulk", headers=self.h, json={
            "almacen_id": str(almacen.id),
            "proveedor_id": str(self.prov.id),
            "numero_factura": f"{self.prefix}-FAC-{uuid4().hex[:8]}",
            "items": [item],
        })
        self.assertEqual(res.status_code, 200, res.text)
        return res

    def _venta(self, cantidad, precio=Decimal("10.00"), almacen=None, ubicacion_id=None):
        almacen = almacen or self.alm_a
        cant = Decimal(str(cantidad))
        total = (cant * precio).quantize(Decimal("0.01"))
        detalle = {
            "producto_id": str(self.prod.id), "presentacion_id": str(self.pres.id),
            "cantidad": float(cant), "cantidad_presentacion": float(cant), "cantidad_base": float(cant),
            "factor_unidad_base_snapshot": 1, "unidad_base_snapshot": "unidad",
            "presentacion_nombre_snapshot": "Unidad",
            "producto_nombre_snapshot": self.prod.nombre, "producto_codigo_snapshot": self.prod.codigo,
            "costo_unitario": 0, "precio_unitario": float(precio), "subtotal": float(total),
        }
        if ubicacion_id:
            detalle["ubicacion_id"] = str(ubicacion_id)
        res = self.client.post("/sales/ventas", headers=self.h, json={
            "sucursal_id": str(self.suc.id), "almacen_id": str(almacen.id), "cliente_id": str(self.cliente.id),
            "total_bruto": float(total), "total": float(total), "descuento": 0, "descuento_tipo": "bs",
            "metodo_pago": "efectivo",
            "pagos": [{"metodo_pago": "efectivo", "monto": float(total), "monto_recibido": float(total)}],
            "detalles": [detalle],
        })
        self.assertEqual(res.status_code, 201, res.text)
        return UUID(res.json()["id"])

    def _detalle_venta(self, venta_id):
        return self.db.query(sales_models.DetalleVenta).filter(sales_models.DetalleVenta.venta_id == venta_id).one()

    def _stock(self, almacen):
        row = self.db.query(inv_models.Stock).filter_by(producto_id=self.prod.id, almacen_id=almacen.id).first()
        return Decimal(str(row.cantidad)) if row else Decimal("0")

    def _desglose(self, almacen):
        """dict {nombre_ubicacion: cantidad} vía consulta directa a BD."""
        self.db.expire_all()
        filas = (
            self.db.query(inv_models.Ubicacion.nombre, inv_models.StockUbicacion.cantidad)
            .join(inv_models.StockUbicacion, inv_models.StockUbicacion.ubicacion_id == inv_models.Ubicacion.id)
            .filter(inv_models.Ubicacion.almacen_id == almacen.id, inv_models.StockUbicacion.producto_id == self.prod.id)
            .all()
        )
        return {nombre: Decimal(str(cant)) for nombre, cant in filas}

    def _assert_invariante(self, almacen, msg=""):
        desglose = self._desglose(almacen)
        self.assertEqual(sum(desglose.values(), Decimal("0")), self._stock(almacen), f"invariante roto en {almacen.nombre}: {msg} desglose={desglose}")

    # ---------------- test ----------------

    def test_ubicaciones_flujo_completo(self):
        D = Decimal

        # ===== 0) Crear 2 ubicaciones en almacen A (B queda sin ubicaciones = comportamiento legacy) =====
        mostrador_id = self._crear_ubicacion(self.alm_a, "Mostrador", 1)
        deposito_id = self._crear_ubicacion(self.alm_a, "Deposito", 2)
        lista = self.client.get(f"/inventory/almacenes/{self.alm_a.id}/ubicaciones", headers=self.h)
        self.assertEqual(lista.status_code, 200, lista.text)
        nombres = [u["nombre"] for u in lista.json()]
        self.assertEqual(nombres, ["Mostrador", "Deposito"], "orden por prioridad asc")
        self.summary["ubicaciones_creadas"] = "Mostrador(prio 1) y Deposito(prio 2) en Almacen A"

        # ===== 1) Entrada explicita a Deposito (20u) =====
        self._entrada(self.alm_a, 20, "4.00", ubicacion_id=deposito_id)
        self.assertEqual(self._stock(self.alm_a), D("20"))
        self.assertEqual(self._desglose(self.alm_a), {"Deposito": D("20")})
        self._assert_invariante(self.alm_a, "tras entrada explicita a Deposito")

        # ===== 2) Entrada sin elegir ubicacion (10u) -> por defecto Mostrador (prioridad 1) =====
        self._entrada(self.alm_a, 10, "4.00")
        self.assertEqual(self._stock(self.alm_a), D("30"))
        self.assertEqual(self._desglose(self.alm_a), {"Deposito": D("20"), "Mostrador": D("10")})
        self._assert_invariante(self.alm_a, "tras entrada sin ubicacion")
        self.summary["entradas"] = "Deposito=20 (explicita), Mostrador=10 (auto prioridad)"

        # Verifica tambien el endpoint HTTP de desglose
        res_desglose = self.client.get(
            f"/inventory/productos/{self.prod.id}/stock-ubicaciones",
            headers=self.h, params={"almacen_id": str(self.alm_a.id)},
        )
        self.assertEqual(res_desglose.status_code, 200, res_desglose.text)
        por_nombre = {row["nombre"]: D(str(row["cantidad"])) for row in res_desglose.json()}
        self.assertEqual(por_nombre, {"Deposito": D("20"), "Mostrador": D("10")})

        # ===== 3) Venta 4u SIN elegir ubicacion -> consume de Mostrador (prioridad 1) primero =====
        v1 = self._venta(4)
        self.assertEqual(self._stock(self.alm_a), D("26"))
        self.assertEqual(self._desglose(self.alm_a), {"Deposito": D("20"), "Mostrador": D("6")})
        self._assert_invariante(self.alm_a, "tras venta auto-prioridad")

        # ===== 4) Venta 8u ELIGIENDO Deposito explicitamente =====
        v2 = self._venta(8, ubicacion_id=deposito_id)
        self.assertEqual(self._stock(self.alm_a), D("18"))
        self.assertEqual(self._desglose(self.alm_a), {"Deposito": D("12"), "Mostrador": D("6")})
        self._assert_invariante(self.alm_a, "tras venta con ubicacion manual")
        self.summary["ventas"] = "V1 4u auto->Mostrador(10->6); V2 8u manual->Deposito(20->12)"

        # ===== 5) Anular V2 -> vuelve por prioridad (aproximacion) a Mostrador, no a Deposito =====
        anul = self.client.post(f"/sales/ventas/{v2}/anular", headers=self.h, json={"motivo": f"{self.prefix} anulacion"})
        self.assertEqual(anul.status_code, 200, anul.text)
        self.assertEqual(self._stock(self.alm_a), D("26"))
        self.assertEqual(self._desglose(self.alm_a), {"Deposito": D("12"), "Mostrador": D("14")})
        self._assert_invariante(self.alm_a, "tras anulacion")
        self.summary["anulacion"] = "V2 anulada: stock 18->26, credito va a Mostrador (aproximacion por prioridad), no a Deposito"

        # ===== 6) Devolucion parcial de V1 (2 de 4u) -> vuelve a Mostrador =====
        dv1 = self._detalle_venta(v1)
        dev = self.client.post("/sales/devoluciones", headers=self.h, json={
            "venta_id": str(v1), "sucursal_id": str(self.suc.id), "total": 20.0,
            "motivo": f"{self.prefix} devolucion", "tipo_reembolso": "efectivo",
            "detalles": [{
                "detalle_venta_id": str(dv1.id), "producto_id": str(self.prod.id),
                "cantidad": 2, "costo_unitario": 4.00, "precio_unitario": 10.00, "subtotal": 20.0,
            }],
        })
        self.assertEqual(dev.status_code, 201, dev.text)
        self.assertEqual(self._stock(self.alm_a), D("28"))
        self.assertEqual(self._desglose(self.alm_a), {"Deposito": D("12"), "Mostrador": D("16")})
        self._assert_invariante(self.alm_a, "tras devolucion")
        self.summary["devolucion"] = "devuelve 2u de V1: stock 26->28, credito a Mostrador"

        # ===== 7) Venta V3 + correccion -> V3c =====
        v3 = self._venta(10)
        self.assertEqual(self._stock(self.alm_a), D("18"))
        self.assertEqual(self._desglose(self.alm_a), {"Deposito": D("12"), "Mostrador": D("6")})
        corr = self.client.post(f"/sales/ventas/{v3}/corregir", headers=self.h, json={
            "motivo": f"{self.prefix} correccion",
            "venta": {
                "sucursal_id": str(self.suc.id), "almacen_id": str(self.alm_a.id), "cliente_id": str(self.cliente.id),
                "total_bruto": 70.0, "total": 70.0, "descuento": 0, "descuento_tipo": "bs",
                "metodo_pago": "efectivo",
                "pagos": [{"metodo_pago": "efectivo", "monto": 70.0, "monto_recibido": 70.0}],
                "detalles": [{
                    "producto_id": str(self.prod.id), "presentacion_id": str(self.pres.id),
                    "cantidad": 7, "cantidad_presentacion": 7, "cantidad_base": 7,
                    "factor_unidad_base_snapshot": 1, "unidad_base_snapshot": "unidad",
                    "presentacion_nombre_snapshot": "Unidad",
                    "producto_nombre_snapshot": self.prod.nombre, "producto_codigo_snapshot": self.prod.codigo,
                    "costo_unitario": 0, "precio_unitario": 10.00, "subtotal": 70.0,
                }],
            },
        })
        self.assertEqual(corr.status_code, 200, corr.text)
        # 18 (post V3) + 10 (revertida V3) - 7 (V3c) = 21
        self.assertEqual(self._stock(self.alm_a), D("21"))
        self._assert_invariante(self.alm_a, "tras correccion")
        self.summary["correccion"] = f"V3 10u corregida a 7u: stock final 21, invariante OK"

        # ===== 8) Transferencia interna A -> B: 5u (B no tiene ubicaciones, no participa) =====
        stock_a_antes = self._stock(self.alm_a)
        tr = self.client.post("/inventory/transferencias", headers=self.h, json={
            "almacen_origen_id": str(self.alm_a.id), "almacen_destino_id": str(self.alm_b.id),
            "nota": f"{self.prefix} interna", "detalles": [{"producto_id": str(self.prod.id), "cantidad": 5}],
        })
        self.assertIn(tr.status_code, (200, 201), tr.text)
        tr_id = tr.json()["id"]
        conf = self.client.put(f"/inventory/transferencias/{tr_id}/confirmar", headers=self.h, json={})
        self.assertIn(conf.status_code, (200, 201), conf.text)
        self.assertEqual(self._stock(self.alm_a), stock_a_antes - D("5"))
        self.assertEqual(self._stock(self.alm_b), D("5"))
        self._assert_invariante(self.alm_a, "tras transferencia interna (origen)")
        # B no tiene ubicaciones definidas: no debe existir ninguna fila stock_ubicacion para B.
        self.assertEqual(self._desglose(self.alm_b), {}, "almacen B sin ubicaciones no genera desglose")
        self.summary["transferencia_interna"] = f"5u A->B: A {stock_a_antes}->{self._stock(self.alm_a)}, B=5, B sin desglose (no usa ubicaciones)"

        # ===== 9) Conteo fisico con desglose autoritativo: corrige drift acumulado =====
        conteo_res = self.client.post("/inventory/conteos", headers=self.h, json={
            "almacen_id": str(self.alm_a.id), "incluir_sin_stock": False,
        })
        self.assertEqual(conteo_res.status_code, 201, conteo_res.text)
        conteo_id = conteo_res.json()["id"]
        iniciar = self.client.post(f"/inventory/conteos/{conteo_id}/iniciar", headers=self.h, json={
            "almacen_id": str(self.alm_a.id), "incluir_sin_stock": False,
        })
        self.assertEqual(iniciar.status_code, 200, iniciar.text)
        detalle_conteo = next(item for item in iniciar.json()["detalles"] if item["producto_id"] == str(self.prod.id))
        desglose_antes_conteo = self._desglose(self.alm_a)
        ubicaciones_esperadas = set()
        if desglose_antes_conteo.get("Mostrador", D("0")) > 0:
            ubicaciones_esperadas.add(str(mostrador_id))
        if desglose_antes_conteo.get("Deposito", D("0")) > 0:
            ubicaciones_esperadas.add(str(deposito_id))
        self.assertEqual(set(detalle_conteo["ubicacion_ids"]), ubicaciones_esperadas)
        self.assertEqual(detalle_conteo["producto_marca"], self.prod.marca)
        self.assertEqual(detalle_conteo["proveedor_id"], str(self.prov.id))
        self.assertEqual(detalle_conteo["proveedor_nombre"], self.prov.nombre)
        self.assertIsNone(detalle_conteo["categoria_id"])
        stock_actual = self._stock(self.alm_a)
        # Recontamos el mismo total pero redistribuido distinto al que tiene el sistema
        # (todo a Mostrador), para verificar que el conteo hace un SET autoritativo.
        guardar = self.client.put(f"/inventory/conteos/{conteo_id}/lineas", headers=self.h, json={
            "lineas": [{
                "producto_id": str(self.prod.id),
                "cantidad_contada": float(stock_actual),
                "desglose_ubicaciones": {
                    str(mostrador_id): float(stock_actual),
                    str(deposito_id): 0.0,
                },
            }],
        })
        self.assertEqual(guardar.status_code, 200, guardar.text)
        completar = self.client.post(f"/inventory/conteos/{conteo_id}/completar", headers=self.h, json={"nota": f"{self.prefix} conteo"})
        self.assertEqual(completar.status_code, 200, completar.text)
        self.assertEqual(self._stock(self.alm_a), stock_actual, "conteo sin diferencia total no cambia stock.cantidad")
        self.assertEqual(self._desglose(self.alm_a), {"Mostrador": stock_actual, "Deposito": D("0")}, "SET autoritativo redistribuyo todo a Mostrador")
        self._assert_invariante(self.alm_a, "tras conteo con desglose")
        self.summary["conteo"] = f"conteo redistribuye {stock_actual} todo a Mostrador via SET autoritativo, invariante OK"

    # ---------------- cleanup ----------------

    def _cleanup(self):
        self.db.rollback()
        p = f"{self.prefix}%"
        ex = self.db.execute
        ex(text("DELETE FROM venta_reversion_lotes WHERE reversion_id IN (SELECT r.id FROM venta_reversiones r JOIN ventas v ON v.id=r.venta_id WHERE v.almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM venta_reversiones WHERE venta_id IN (SELECT id FROM ventas WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM devolucion_lotes WHERE devolucion_id IN (SELECT d.id FROM devoluciones d JOIN ventas v ON v.id=d.venta_id WHERE v.almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM detalle_devoluciones WHERE devolucion_id IN (SELECT d.id FROM devoluciones d JOIN ventas v ON v.id=d.venta_id WHERE v.almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM devoluciones WHERE venta_id IN (SELECT id FROM ventas WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM detalle_venta_lotes WHERE detalle_venta_id IN (SELECT dv.id FROM detalle_ventas dv JOIN ventas v ON v.id=dv.venta_id WHERE v.almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM detalle_ventas WHERE venta_id IN (SELECT id FROM ventas WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM ventas WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM movimientos_caja WHERE sesion_caja_id IN (SELECT id FROM sesiones_caja WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM sesiones_caja WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p)"), {"p": p})
        ex(text("UPDATE movimientos_stock SET lote_item_id=NULL WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM ajuste_inventario_lotes WHERE ajuste_detalle_id IN (SELECT ai.id FROM ajuste_inventario_items ai JOIN productos pr ON pr.id=ai.producto_id WHERE pr.codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM ajuste_inventario_items WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM ajustes_inventario WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM conteos_fisicos_detalle WHERE conteo_id IN (SELECT id FROM conteos_fisicos WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM conteos_fisicos WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM transferencia_detalle_lotes WHERE transferencia_detalle_id IN (SELECT dt.id FROM detalle_transferencias dt JOIN productos pr ON pr.id=dt.producto_id WHERE pr.codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM detalle_transferencias WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM transferencias WHERE almacen_origen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p) OR almacen_destino_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM detalle_compras WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("UPDATE lotes SET movimiento_id=NULL WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM lote_items WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM compras WHERE numero_factura LIKE :p"), {"p": p})
        ex(text("DELETE FROM lotes WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM movimientos_stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM stock_ubicacion WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM ubicaciones WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM sucursal_presentacion_precios WHERE cuenta_admin_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM sucursal_productos WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM producto_presentaciones WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM productos WHERE codigo LIKE :p"), {"p": p})
        ex(text("DELETE FROM clientes WHERE nombre_completo LIKE :p"), {"p": p})
        ex(text("DELETE FROM proveedores WHERE nombre LIKE :p"), {"p": p})
        ex(text("DELETE FROM notificaciones WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": p})
        ex(text("DELETE FROM sucursal_almacenes WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p)"), {"p": p})
        ex(text("UPDATE sucursales SET almacen_principal_id=NULL WHERE nombre LIKE :p"), {"p": p})
        ex(text("DELETE FROM almacenes WHERE nombre LIKE :p"), {"p": p})
        ex(text("DELETE FROM usuarios WHERE nombre_usuario LIKE :p"), {"p": p})
        ex(text("DELETE FROM sucursales WHERE nombre LIKE :p"), {"p": p})
        ex(text("DELETE FROM cuentas_admin WHERE codigo LIKE :p"), {"p": p})
        self.db.commit()


if __name__ == "__main__":
    unittest.main()
