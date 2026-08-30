"""QA end-to-end del flujo mas delicado y su correspondencia en dashboard/reportes.

Ejercita, via API y sobre la BD real (patron docker, self-cleaning por prefijo):
  entradas (2 capas FIFO) -> salida/merma -> ventas multicapa -> devolucion parcial
  -> venta + correccion -> venta + anulacion -> transferencia interna A->B.

Luego verifica que:
  - los lotes/lote_items reflejan el consumo FIFO exacto (sin costo promedio),
  - la devolucion reabre la ultima capa consumida y NO ajusta el dashboard,
  - la correccion sustituye la venta original (original anulada, nueva contada),
  - la anulacion excluye la venta,
  - la transferencia interna preserva las capas de costo en el destino,
  - dashboard.currentSales / tickets / gananciaActual == verdad de campo (SQL directo),
  - /reports/margen-por-producto, /stock-critico (fisico/reservado/disponible),
    /productos-sin-rotacion (valorizacion FIFO), /devoluciones y /ventas-anuladas
    corresponden a las operaciones.
"""
import json
import unittest
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.core.timezone import local_day_to_utc_range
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


class FlujoDelicadoDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QAFD_{uuid4().hex[:8]}"
        self.client = RealHttpClient()
        self.today = date.today()
        self.summary = {}
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("FLUJO_DELICADO_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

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

        # P: producto principal del flujo (presentacion base factor 1).
        self.prod = inv_models.Producto(
            cuenta_admin_id=self.cuenta.id, codigo=f"{p}_P", nombre=f"{p} Producto P",
            proveedor_id=self.prov.id, precio_compra=Decimal("4.00"), precio_venta=Decimal("10.00"),
            unidad="unidad", stock_minimo=Decimal("8"), controlar_stock=True, esta_activo=True,
            equivalencia_litros=Decimal("1"),
        )
        # Q: nunca se vende -> sin rotacion + stock critico.
        self.prod_q = inv_models.Producto(
            cuenta_admin_id=self.cuenta.id, codigo=f"{p}_Q", nombre=f"{p} Producto Q",
            proveedor_id=self.prov.id, precio_compra=Decimal("3.00"), precio_venta=Decimal("9.00"),
            unidad="unidad", stock_minimo=Decimal("12"), controlar_stock=True, esta_activo=True,
            equivalencia_litros=Decimal("1"),
        )
        self.db.add_all([self.prod, self.prod_q])
        self.db.flush()

        self.pres = inv_models.ProductoPresentacion(
            producto_id=self.prod.id, cuenta_admin_id=self.cuenta.id, nombre="Unidad",
            factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True,
        )
        self.pres_q = inv_models.ProductoPresentacion(
            producto_id=self.prod_q.id, cuenta_admin_id=self.cuenta.id, nombre="Unidad",
            factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True,
        )
        self.db.add_all([self.pres, self.pres_q])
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
            inv_models.Stock(producto_id=self.prod_q.id, almacen_id=self.alm_a.id, cantidad=Decimal("0")),
        ])
        self.db.commit()

        self.h = self._token(self.admin)
        self.almacen_ids = [self.alm_a.id, self.alm_b.id]

        res = self.client.post("/sales/sesiones-caja", headers=self.h, json={"sucursal_id": str(self.suc.id), "monto_apertura": 0})
        self.assertEqual(res.status_code, 201, res.text)

    # ---------------- helpers ----------------

    def _entrada(self, prod, pres, almacen, cantidad, costo):
        res = self.client.post("/inventory/movimientos/entradas-bulk", headers=self.h, json={
            "almacen_id": str(almacen.id),
            "proveedor_id": str(self.prov.id),
            "numero_factura": f"{self.prefix}-FAC-{uuid4().hex[:8]}",
            "items": [{
                "producto_id": str(prod.id), "presentacion_id": str(pres.id),
                "cantidad": float(cantidad), "cantidad_presentacion": float(cantidad),
                "precio_compra": float(costo), "precio_venta": 10,
                "actualizar_precios": False, "crear_lote": True,
            }],
        })
        self.assertEqual(res.status_code, 200, res.text)
        return res

    def _salida(self, prod, almacen, cantidad, motivo="merma"):
        """Salida/merma por salidas-bulk (debe consumir FIFO desde lotes tras el fix)."""
        res = self.client.post("/inventory/movimientos/salidas-bulk", headers=self.h, json={
            "almacen_id": str(almacen.id), "motivo": motivo,
            "observaciones": f"{self.prefix} salida",
            "items": [{"producto_id": str(prod.id), "cantidad": float(cantidad), "razon": motivo}],
        })
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body.get("fallidos", 0), 0, body)
        self.assertGreaterEqual(body.get("exitosos", 0), 1, body)
        return res

    def _venta(self, cantidad, precio=Decimal("10.00"), almacen=None):
        almacen = almacen or self.alm_a
        cant = Decimal(str(cantidad))
        total = (cant * precio).quantize(Decimal("0.01"))
        res = self.client.post("/sales/ventas", headers=self.h, json={
            "sucursal_id": str(self.suc.id), "almacen_id": str(almacen.id), "cliente_id": str(self.cliente.id),
            "total_bruto": float(total), "total": float(total), "descuento": 0, "descuento_tipo": "bs",
            "metodo_pago": "efectivo",
            "pagos": [{"metodo_pago": "efectivo", "monto": float(total), "monto_recibido": float(total)}],
            "detalles": [{
                "producto_id": str(self.prod.id), "presentacion_id": str(self.pres.id),
                "cantidad": float(cant), "cantidad_presentacion": float(cant), "cantidad_base": float(cant),
                "factor_unidad_base_snapshot": 1, "unidad_base_snapshot": "unidad",
                "presentacion_nombre_snapshot": "Unidad",
                "producto_nombre_snapshot": self.prod.nombre, "producto_codigo_snapshot": self.prod.codigo,
                "costo_unitario": 0, "precio_unitario": float(precio), "subtotal": float(total),
            }],
        })
        self.assertEqual(res.status_code, 201, res.text)
        return UUID(res.json()["id"])

    def _detalle_venta(self, venta_id):
        return self.db.query(sales_models.DetalleVenta).filter(sales_models.DetalleVenta.venta_id == venta_id).one()

    def _dvl(self, venta_id):
        return (
            self.db.query(sales_models.DetalleVentaLote)
            .join(sales_models.DetalleVenta, sales_models.DetalleVentaLote.detalle_venta_id == sales_models.DetalleVenta.id)
            .filter(sales_models.DetalleVenta.venta_id == venta_id)
            .order_by(sales_models.DetalleVentaLote.id.asc())
            .all()
        )

    def _lote_items(self, prod, almacen):
        return (
            self.db.query(inv_models.LoteItem)
            .join(inv_models.Lote, inv_models.Lote.id == inv_models.LoteItem.lote_id)
            .filter(inv_models.LoteItem.producto_id == prod.id, inv_models.Lote.almacen_id == almacen.id)
            .order_by(inv_models.Lote.creado_en.asc(), inv_models.LoteItem.id.asc())
            .all()
        )

    def _stock(self, prod, almacen):
        row = self.db.query(inv_models.Stock).filter_by(producto_id=prod.id, almacen_id=almacen.id).first()
        return Decimal(str(row.cantidad)) if row else Decimal("0")

    def _numero_nota(self, venta_id):
        return self.db.query(sales_models.Venta.numero_nota).filter(sales_models.Venta.id == venta_id).scalar()

    def _gt(self, sql):
        s, e = local_day_to_utc_range(self.today.isoformat())
        return self.db.execute(text(sql), {"s": s, "e": e, "aids": self.almacen_ids}).scalar()

    # ---------------- test ----------------

    def test_flujo_delicado_y_correspondencia(self):
        D = Decimal

        # ===== 1) ENTRADAS: dos capas FIFO =====
        self._entrada(self.prod, self.pres, self.alm_a, 100, "4.00")
        self._entrada(self.prod, self.pres, self.alm_a, 60, "6.00")
        self.db.expire_all()
        lis = self._lote_items(self.prod, self.alm_a)
        self.assertEqual(len(lis), 2)
        self.assertEqual([D(str(li.costo_unitario)) for li in lis], [D("4.00"), D("6.00")])
        self.assertEqual([D(str(li.cantidad_restante)) for li in lis], [D("100"), D("60")])
        self.assertEqual(self._stock(self.prod, self.alm_a), D("160"))
        movs_ent = self.db.execute(text(
            "SELECT cantidad, precio_compra FROM movimientos_stock WHERE tipo='entrada' AND producto_id=:pid ORDER BY creado_en"
        ), {"pid": str(self.prod.id)}).fetchall()
        self.assertEqual([(D(str(c)), D(str(pc))) for c, pc in movs_ent], [(D("100"), D("4.00")), (D("60"), D("6.00"))])
        self.summary["entradas"] = "2 capas: 100@4.00 + 60@6.00, stock 160, movimientos entrada correctos"

        # ===== 2) SALIDA / merma: consume FIFO de la capa mas antigua =====
        self._salida(self.prod, self.alm_a, 10)
        self.db.expire_all()
        lis = self._lote_items(self.prod, self.alm_a)
        self.assertEqual([D(str(li.cantidad_restante)) for li in lis], [D("90"), D("60")])
        self.assertEqual(self._stock(self.prod, self.alm_a), D("150"))
        # el movimiento de salida referencia la capa FIFO mas antigua (la @4.00)
        mov_lote = self.db.execute(text(
            "SELECT lote_item_id FROM movimientos_stock WHERE tipo='salida' AND producto_id=:pid ORDER BY creado_en DESC LIMIT 1"
        ), {"pid": str(self.prod.id)}).scalar()
        self.assertEqual(str(mov_lote), str(lis[0].id), "el movimiento apunta a la capa FIFO consumida")
        self.summary["salida"] = "merma 10 (salidas-bulk) consume capa @4.00 (90 restante), stock 150"

        # ===== 3) VENTA V1: 40u, capa unica @4.00 =====
        v1 = self._venta(40)
        self.db.expire_all()
        dv1 = self._detalle_venta(v1)
        self.assertEqual(D(str(dv1.cantidad_base)), D("40"))
        self.assertEqual(D(str(dv1.costo_unitario)), D("4.00"))
        d1 = self._dvl(v1)
        self.assertEqual(len(d1), 1)
        self.assertEqual(D(str(d1[0].cantidad)), D("40"))
        self.assertEqual(D(str(d1[0].costo_unitario)), D("4.00"))
        self.assertEqual(self._stock(self.prod, self.alm_a), D("110"))

        # ===== 4) VENTA V2: 80u a caballo entre dos capas -> costo ponderado exacto =====
        v2 = self._venta(80)
        self.db.expire_all()
        dv2 = self._detalle_venta(v2)
        d2 = self._dvl(v2)
        self.assertEqual(len(d2), 2, "consumo en dos capas")
        consumo_por_costo = {D(str(x.costo_unitario)): D(str(x.cantidad)) for x in d2}
        self.assertEqual(consumo_por_costo, {D("4.00"): D("50"), D("6.00"): D("30")})  # FIFO: agota @4.00 antes de @6.00
        self.assertEqual(D(str(dv2.costo_unitario)), D("4.75"))  # (50*4 + 30*6)/80, sin promedio ciego
        self.assertEqual(self._stock(self.prod, self.alm_a), D("30"))
        lis = self._lote_items(self.prod, self.alm_a)
        self.assertEqual([D(str(li.cantidad_restante)) for li in lis], [D("0"), D("30")])
        self.summary["venta_fifo"] = "V1 40@4.00 (1 capa); V2 80 => 50@4.00 + 30@6.00, costo_unitario 4.75"

        # ===== 5) DEVOLUCION parcial de V2: reabre capa(s) consumida(s), restaura stock =====
        dev = self.client.post("/sales/devoluciones", headers=self.h, json={
            "venta_id": str(v2), "sucursal_id": str(self.suc.id), "total": 120.0,
            "motivo": f"{self.prefix} devolucion parcial", "tipo_reembolso": "efectivo",
            "detalles": [{
                "detalle_venta_id": str(dv2.id), "producto_id": str(self.prod.id),
                "cantidad": 12, "costo_unitario": 6.00, "precio_unitario": 10.00, "subtotal": 120.0,
            }],
        })
        self.assertEqual(dev.status_code, 201, dev.text)
        self.db.expire_all()
        dev_id = UUID(dev.json()["id"])
        dl = self.db.query(sales_models.DevolucionLote).filter(sales_models.DevolucionLote.devolucion_id == dev_id).all()
        self.assertEqual(sum(D(str(x.cantidad)) for x in dl), D("12"), "trazabilidad DevolucionLote suma 12")
        # fix #4: reapertura determinista -> primero el lote mas nuevo (capa @6.00, ultima consumida en FIFO)
        self.assertEqual(len(dl), 1)
        li_r = self.db.query(inv_models.LoteItem).filter(inv_models.LoteItem.id == dl[0].lote_item_id).one()
        self.assertEqual(D(str(li_r.costo_unitario)), D("6.00"), "reabre la capa @6.00 (LIFO del consumo), determinista")
        self.assertLessEqual(D(str(li_r.cantidad_restante)), D(str(li_r.cantidad_original)))
        dv2 = self._detalle_venta(v2)
        self.assertEqual(D(str(dv2.cantidad)), D("80"), "cantidad vendida intacta")
        self.assertEqual(D(str(dv2.cantidad_devuelta)), D("12"))
        self.assertEqual(D(str(dv2.subtotal)), D("800.00"), "subtotal de la venta NO cambia por devolucion")
        self.assertEqual(D(str(dv2.costo_unitario)), D("4.75"), "costo_unitario de la venta NO cambia por devolucion")
        self.assertEqual(self._stock(self.prod, self.alm_a), D("42"), "devolucion de 12 restaura stock 30 -> 42")
        lis = self._lote_items(self.prod, self.alm_a)
        self.assertEqual([D(str(li.cantidad_restante)) for li in lis], [D("0"), D("42")])
        self.summary["devolucion"] = "devuelve 12 de V2: reabre capa @6.00 (determinista), stock 30->42; venta intacta (subtotal 800, costo 4.75)"

        # ===== 6) VENTA V3 + CORRECCION -> V3c =====
        v3 = self._venta(20)
        self.db.expire_all()
        self.assertEqual(self._stock(self.prod, self.alm_a), D("22"))
        n_v3 = self._numero_nota(v3)
        corr = self.client.post(f"/sales/ventas/{v3}/corregir", headers=self.h, json={
            "motivo": f"{self.prefix} correccion",
            "venta": {
                "sucursal_id": str(self.suc.id), "almacen_id": str(self.alm_a.id), "cliente_id": str(self.cliente.id),
                "total_bruto": 140.0, "total": 140.0, "descuento": 0, "descuento_tipo": "bs",
                "metodo_pago": "efectivo",
                "pagos": [{"metodo_pago": "efectivo", "monto": 140.0, "monto_recibido": 140.0}],
                "detalles": [{
                    "producto_id": str(self.prod.id), "presentacion_id": str(self.pres.id),
                    "cantidad": 14, "cantidad_presentacion": 14, "cantidad_base": 14,
                    "factor_unidad_base_snapshot": 1, "unidad_base_snapshot": "unidad",
                    "presentacion_nombre_snapshot": "Unidad",
                    "producto_nombre_snapshot": self.prod.nombre, "producto_codigo_snapshot": self.prod.codigo,
                    "costo_unitario": 0, "precio_unitario": 10.00, "subtotal": 140.0,
                }],
            },
        })
        self.assertEqual(corr.status_code, 200, corr.text)
        v3c = UUID(corr.json()["venta_corregida_id"])
        self.db.expire_all()
        venta_v3 = self.db.query(sales_models.Venta).filter(sales_models.Venta.id == v3).one()
        venta_v3c = self.db.query(sales_models.Venta).filter(sales_models.Venta.id == v3c).one()
        self.assertTrue(venta_v3.anulada, "la venta original queda anulada")
        self.assertFalse(venta_v3c.anulada)
        self.assertEqual(venta_v3c.venta_original_id, v3, "nueva venta enlazada a la original")
        dv3c = self._detalle_venta(v3c)
        self.assertEqual(D(str(dv3c.costo_unitario)), D("6.00"), "V3c consume capa @6.00 (unica vigente)")
        # 22 (post V3) + 20 (revertida V3) - 14 (V3c) = 28
        self.assertEqual(self._stock(self.prod, self.alm_a), D("28"))
        self.assertEqual(sum(D(str(li.cantidad_restante)) for li in self._lote_items(self.prod, self.alm_a)), D("28"))
        self.summary["correccion"] = f"V3 (#{n_v3}) anulada + V3c 14u@6.00 enlazada; stock neto 28"

        # ===== 7) VENTA V4 + ANULACION =====
        v4 = self._venta(5)
        self.db.expire_all()
        self.assertEqual(self._stock(self.prod, self.alm_a), D("23"))
        n_v4 = self._numero_nota(v4)
        anul = self.client.post(f"/sales/ventas/{v4}/anular", headers=self.h, json={"motivo": f"{self.prefix} anulacion"})
        self.assertEqual(anul.status_code, 200, anul.text)
        self.db.expire_all()
        self.assertTrue(self.db.query(sales_models.Venta).filter(sales_models.Venta.id == v4).one().anulada)
        self.assertEqual(self._stock(self.prod, self.alm_a), D("28"), "anulacion restaura stock")
        self.summary["anulacion"] = f"V4 (#{n_v4}) anulada, stock restaurado a 28"

        # ===== 8) Q: entrada sin venta (para sin-rotacion / stock-critico) =====
        self._entrada(self.prod_q, self.pres_q, self.alm_a, 5, "3.00")
        self.db.expire_all()
        self.assertEqual(self._stock(self.prod_q, self.alm_a), D("5"))

        # ===== 9) TRANSFERENCIA INTERNA A -> B: 15u, preserva capa @6.00 =====
        tr = self.client.post("/inventory/transferencias", headers=self.h, json={
            "almacen_origen_id": str(self.alm_a.id), "almacen_destino_id": str(self.alm_b.id),
            "nota": f"{self.prefix} interna", "detalles": [{"producto_id": str(self.prod.id), "cantidad": 15}],
        })
        self.assertIn(tr.status_code, (200, 201), tr.text)
        tr_id = tr.json()["id"]
        conf = self.client.put(f"/inventory/transferencias/{tr_id}/confirmar", headers=self.h, json={})
        self.assertIn(conf.status_code, (200, 201), conf.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.prod, self.alm_a), D("13"))
        self.assertEqual(self._stock(self.prod, self.alm_b), D("15"))
        lis_b = self._lote_items(self.prod, self.alm_b)
        self.assertGreaterEqual(len(lis_b), 1)
        self.assertEqual(sum(D(str(li.cantidad_restante)) for li in lis_b), D("15"))
        self.assertTrue(all(D(str(li.costo_unitario)) == D("6.00") for li in lis_b),
                        "destino conserva el costo de origen @6.00, nunca un promedio ciego")
        self.summary["transferencia_interna"] = "A->B 15u: A=13, B=15 @6.00, capa de costo de origen preservada (sin promedio)"

        # ===== 10) CORRESPONDENCIA EN DASHBOARD / REPORTES (NETO de devoluciones) =====
        # --- verdad de campo directa sobre las tablas (imputada a la fecha de la venta) ---
        gt_sales_bruto = float(self._gt(
            "SELECT COALESCE(SUM(total),0) FROM ventas WHERE anulada=false "
            "AND creado_en>=:s AND creado_en<:e AND almacen_id = ANY(:aids)"
        ))
        gt_tickets = int(self._gt(
            "SELECT COUNT(*) FROM ventas WHERE anulada=false "
            "AND creado_en>=:s AND creado_en<:e AND almacen_id = ANY(:aids)"
        ))
        gt_costo_bruto = float(self._gt(
            "SELECT COALESCE(SUM(dv.costo_unitario*COALESCE(dv.cantidad_base,dv.cantidad)),0) "
            "FROM detalle_ventas dv JOIN ventas v ON v.id=dv.venta_id "
            "WHERE v.anulada=false AND v.creado_en>=:s AND v.creado_en<:e AND v.almacen_id = ANY(:aids)"
        ))
        gt_refund = float(self._gt(
            "SELECT COALESCE(SUM(d.total),0) FROM devoluciones d JOIN ventas v ON v.id=d.venta_id "
            "WHERE d.anulada=false AND v.anulada=false AND v.creado_en>=:s AND v.creado_en<:e AND v.almacen_id = ANY(:aids)"
        ))
        gt_costo_devuelto = float(self._gt(
            "SELECT COALESCE(SUM(dl.cantidad*dl.costo_unitario),0) FROM devolucion_lotes dl "
            "JOIN devoluciones d ON d.id=dl.devolucion_id JOIN ventas v ON v.id=d.venta_id "
            "WHERE d.anulada=false AND v.anulada=false AND v.creado_en>=:s AND v.creado_en<:e AND v.almacen_id = ANY(:aids)"
        ))
        gt_sales = round(gt_sales_bruto - gt_refund, 2)
        gt_profit = round((gt_sales_bruto - gt_costo_bruto) - (gt_refund - gt_costo_devuelto), 2)
        # cifras esperadas (FIFO determinista tras fix #4):
        self.assertAlmostEqual(gt_sales_bruto, 1340.0, places=2)   # 400 + 800 + 140
        self.assertAlmostEqual(gt_refund, 120.0, places=2)
        self.assertAlmostEqual(gt_costo_devuelto, 72.0, places=2)  # 12 u @ 6.00
        self.assertAlmostEqual(gt_sales, 1220.0, places=2)         # 1340 - 120
        self.assertAlmostEqual(gt_profit, 668.0, places=2)         # 716 bruto - (120 - 72)
        self.assertEqual(gt_tickets, 3)

        dash = self.client.get("/dashboard", headers=self.h, params={"period": "today"})
        self.assertEqual(dash.status_code, 200, dash.text)
        dj = dash.json()
        # CORRESPONDENCIA: dashboard == libro, NETO de devoluciones (fix #3)
        self.assertAlmostEqual(dj["currentSales"], gt_sales, places=2)
        self.assertAlmostEqual(dj["currentSales"], 1220.0, places=2,
                               msg="la devolucion de 120 SI se descuenta del total de ventas del dashboard")
        self.assertEqual(dj["currentTickets"], gt_tickets)  # devolucion parcial no cambia el conteo de tickets
        self.assertAlmostEqual(dj["gananciaActual"], gt_profit, places=2)
        self.assertEqual(dj["prevSales"], 0)
        self.assertEqual(dj["variationPercent"], 0)
        self.assertAlmostEqual(dj["marginPercent"], round(gt_profit / gt_sales * 100, 1), places=1)
        self.summary["dashboard"] = f"currentSales={dj['currentSales']} (1340-120), tickets={dj['currentTickets']}, ganancia={dj['gananciaActual']} (716-48) == libro NETO"

        # --- margen por producto: NETO y == dashboard ---
        mp = self.client.get("/reports/margen-por-producto", headers=self.h,
                             params={"desde": self.today.isoformat(), "hasta": self.today.isoformat()})
        self.assertEqual(mp.status_code, 200, mp.text)
        row_p = next((r for r in mp.json()["rows"] if r["producto_id"] == str(self.prod.id)), None)
        self.assertIsNotNone(row_p)
        self.assertAlmostEqual(row_p["cantidad_total"], 122.0, places=2)   # 134 - 12 devueltas
        self.assertAlmostEqual(row_p["ventas_bs"], 1220.0, places=2)       # 1340 - 120
        self.assertAlmostEqual(row_p["costo_bs"], round(gt_costo_bruto - gt_costo_devuelto, 2), places=2)  # 624 - 72 = 552
        self.assertAlmostEqual(row_p["ganancia_bs"], gt_profit, places=2)
        self.assertAlmostEqual(row_p["ganancia_bs"], dj["gananciaActual"], places=2)  # reporte == dashboard
        self.summary["margen_producto"] = f"P NETO: cant 122, ventas 1220, costo {round(gt_costo_bruto-gt_costo_devuelto,2)}, ganancia {gt_profit} (== dashboard)"

        # --- stock critico: Q con fisico/reservado/disponible ---
        sc = self.client.get("/reports/stock-critico", headers=self.h)
        self.assertEqual(sc.status_code, 200, sc.text)
        rows_sc = sc.json()["rows"]
        row_q = next((r for r in rows_sc if r["producto_id"] == str(self.prod_q.id)), None)
        self.assertIsNotNone(row_q, "Q (stock 5 <= min 12) debe estar en stock critico")
        self.assertAlmostEqual(row_q["stock"], 5.0, places=3)
        self.assertAlmostEqual(row_q["reservado"], 0.0, places=3)
        self.assertAlmostEqual(row_q["disponible"], 5.0, places=3)
        self.assertAlmostEqual(row_q["stock_minimo"], 12.0, places=3)
        self.assertAlmostEqual(row_q["faltante"], 7.0, places=3)
        self.assertFalse(any(r["producto_id"] == str(self.prod.id) for r in rows_sc), "P (13 > min 8) no es critico")
        self.summary["stock_critico"] = "Q fisico 5 / reservado 0 / disponible 5 / faltante 7"

        # --- productos sin rotacion: valorizacion FIFO ---
        sr = self.client.get("/reports/productos-sin-rotacion", headers=self.h,
                             params={"desde": self.today.isoformat(), "hasta": self.today.isoformat()})
        self.assertEqual(sr.status_code, 200, sr.text)
        rows_sr = sr.json()["rows"]
        row_qsr = next((r for r in rows_sr if r["producto_id"] == str(self.prod_q.id)), None)
        self.assertIsNotNone(row_qsr)
        self.assertAlmostEqual(row_qsr["valor_stock_bs"], 15.0, places=2)   # 5 * 3.00 (FIFO)
        self.assertFalse(any(r["producto_id"] == str(self.prod.id) for r in rows_sr), "P tuvo ventas hoy")
        self.summary["sin_rotacion"] = "Q valorizado FIFO = 15.00 (5 x 3.00); P excluido por rotacion"

        # --- devoluciones ---
        rd = self.client.get("/reports/devoluciones", headers=self.h,
                             params={"desde": self.today.isoformat(), "hasta": self.today.isoformat()})
        self.assertEqual(rd.status_code, 200, rd.text)
        rows_rd = [r for r in rd.json()["rows"] if r["devolucion_id"] == str(dev_id)]
        self.assertEqual(len(rows_rd), 1)
        self.assertAlmostEqual(rows_rd[0]["total_bs"], 120.0, places=2)
        self.assertEqual(rows_rd[0]["venta_numero_nota"], self._numero_nota(v2))
        gt_dev = float(self.db.execute(text(
            "SELECT COALESCE(SUM(total),0) FROM devoluciones WHERE anulada=false AND venta_id=:vid"
        ), {"vid": str(v2)}).scalar())
        self.assertAlmostEqual(gt_dev, 120.0, places=2)
        self.summary["reporte_devoluciones"] = "1 devolucion de 120.00 ligada a V2"

        # --- ventas anuladas: V3 (correccion) y V4 (anulacion) ---
        va = self.client.get("/reports/ventas-anuladas", headers=self.h,
                             params={"desde": self.today.isoformat(), "hasta": self.today.isoformat()})
        self.assertEqual(va.status_code, 200, va.text)
        notas = {r["numero_nota"]: r for r in va.json()["rows"]}
        self.assertIn(n_v3, notas)
        self.assertIn(n_v4, notas)
        self.assertAlmostEqual(notas[n_v3]["total_bs"], 200.0, places=2)
        self.assertAlmostEqual(notas[n_v4]["total_bs"], 50.0, places=2)
        gt_anul = int(self.db.execute(text(
            "SELECT COUNT(*) FROM ventas WHERE anulada=true AND anulada_en>=:s AND anulada_en<:e AND almacen_id = ANY(:aids)"
        ), {"s": local_day_to_utc_range(self.today.isoformat())[0],
            "e": local_day_to_utc_range(self.today.isoformat())[1],
            "aids": self.almacen_ids}).scalar())
        self.assertGreaterEqual(gt_anul, 2)
        self.summary["reporte_ventas_anuladas"] = f"contiene V3 (#{n_v3}, 200) y V4 (#{n_v4}, 50)"

    def test_salidas_bulk_consume_fifo(self):
        """Tras el fix: salidas-bulk responde 200, descuenta de las capas FIFO
        y bloquea (soft-fail) cuando los lotes no cubren la cantidad."""
        self._entrada(self.prod, self.pres, self.alm_a, 100, "4.00")
        self._entrada(self.prod, self.pres, self.alm_a, 20, "6.00")
        self.db.expire_all()
        # salida 110 -> agota capa @4.00 (100) + 10 de @6.00
        res = self.client.post("/inventory/movimientos/salidas-bulk", headers=self.h, json={
            "almacen_id": str(self.alm_a.id), "motivo": "merma",
            "items": [{"producto_id": str(self.prod.id), "cantidad": 110, "razon": "merma"}],
        })
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["fallidos"], 0, res.text)
        self.db.expire_all()
        lis = self._lote_items(self.prod, self.alm_a)
        self.assertEqual([str(li.costo_unitario) for li in lis], ["4.00", "6.00"])
        self.assertEqual([str(li.cantidad_restante) for li in lis], ["0.000000", "10.000000"])
        self.assertEqual(self._stock(self.prod, self.alm_a), Decimal("10"))
        mov = self.db.execute(text(
            "SELECT lote_item_id FROM movimientos_stock WHERE tipo='salida' AND producto_id=:pid ORDER BY creado_en DESC LIMIT 1"
        ), {"pid": str(self.prod.id)}).scalar()
        self.assertIsNotNone(mov, "el movimiento de salida referencia una capa FIFO")

        # pedir mas de lo que cubren los lotes -> item falla, stock intacto
        res2 = self.client.post("/inventory/movimientos/salidas-bulk", headers=self.h, json={
            "almacen_id": str(self.alm_a.id), "motivo": "merma",
            "items": [{"producto_id": str(self.prod.id), "cantidad": 999, "razon": "merma"}],
        })
        self.assertEqual(res2.status_code, 200, res2.text)
        self.assertEqual(res2.json()["exitosos"], 0, res2.text)
        self.assertEqual(res2.json()["fallidos"], 1, res2.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.prod, self.alm_a), Decimal("10"), "stock intacto cuando los lotes no cubren")
        self.summary["salidas_bulk_fix"] = "salidas-bulk 200 + consumo FIFO (capa @4.00 agotada, @6.00 en 10); sin cobertura -> item falla, stock intacto"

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
        ex(text("DELETE FROM transferencia_detalle_lotes WHERE transferencia_detalle_id IN (SELECT dt.id FROM detalle_transferencias dt JOIN productos pr ON pr.id=dt.producto_id WHERE pr.codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM detalle_transferencias WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM transferencias WHERE almacen_origen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p) OR almacen_destino_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM detalle_compras WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("UPDATE lotes SET movimiento_id=NULL WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM lote_items WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM compras WHERE numero_factura LIKE :p"), {"p": p})
        ex(text("DELETE FROM lotes WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM movimientos_stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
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
