"""Correspondencia dashboard <-> reportes para el flujo operativo completo.

Complementa a test_flujo_delicado_docker (que valida FIFO/lotes a fondo en 1 sucursal).
Aqui el foco es multi-sucursal y los campos del dashboard revisados en la auditoria:

  entradas (S1 y S2) -> salida/merma (S1) -> ventas (S1 x3 + S2 x1)
  -> devolucion parcial -> correccion -> anulacion -> orden en espera (precalculada).

Verifica que:
  - dashboard.currentSales / currentTickets / gananciaActual == verdad de campo NETA,
  - dashboard.trendData[*].tickets suma == currentTickets y sum(sales) ~= currentSales,
  - dashboard.sixMonthLabels son 6 meses dinamicos terminando en el mes actual,
  - dashboard.branchPerformance NETO por sucursal: suma == total, y con filtro
    ?sucursal_id= devuelve solo esa sucursal (fix B4),
  - /reports/vendedores con ?period=today == ?desde=&hasta= (fix B6) y NETO de
    devoluciones == dashboard,
  - /reports/margen-por-producto, /reports/devoluciones y /reports/ventas-anuladas
    reflejan las operaciones,
  - una orden en espera (precalculada) NO impacta dashboard ni reportes ni stock.
"""
import json
import unittest
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.core.timezone import TZ, local_day_to_utc_range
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


class DashboardCorrespondenciaTests(unittest.TestCase):
    maxDiff = None

    # ---------------- setup ----------------

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QADC_{uuid4().hex[:8]}"
        self.client = RealHttpClient()
        # Fecha de negocio (Bolivia), no la del reloj UTC del contenedor: así la
        # ventana [desde,hasta] del test coincide con la que usa el dashboard
        # (datetime.now(TZ).date()) incluso entre las 00:00 y 04:00 UTC.
        self.today = datetime.now(TZ).date()
        self.summary = {}
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("DASHBOARD_CORRESPONDENCIA_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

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

        # Dos sucursales, un almacen cada una.
        self.suc1 = inv_models.Sucursal(cuenta_admin_id=self.cuenta.id, nombre=f"{p} Sucursal 1")
        self.suc2 = inv_models.Sucursal(cuenta_admin_id=self.cuenta.id, nombre=f"{p} Sucursal 2")
        self.db.add_all([self.suc1, self.suc2])
        self.db.flush()

        self.alm1 = inv_models.Almacen(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc1.id, nombre=f"{p} Almacen 1")
        self.alm2 = inv_models.Almacen(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc2.id, nombre=f"{p} Almacen 2")
        self.db.add_all([self.alm1, self.alm2])
        self.db.flush()
        self.suc1.almacen_principal_id = self.alm1.id
        self.suc2.almacen_principal_id = self.alm2.id
        self.db.add_all([
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc1.id, almacen_id=self.alm1.id, es_principal=True),
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc2.id, almacen_id=self.alm2.id, es_principal=True),
        ])

        self.prov = inv_models.Proveedor(cuenta_admin_id=self.cuenta.id, nombre=f"{p} Proveedor")
        self.db.add(self.prov)
        self.db.flush()

        self.prod = inv_models.Producto(
            cuenta_admin_id=self.cuenta.id, codigo=f"{p}_P", nombre=f"{p} Producto P",
            proveedor_id=self.prov.id, precio_compra=Decimal("8.00"), precio_venta=Decimal("20.00"),
            unidad="unidad", stock_minimo=Decimal("5"), controlar_stock=True, esta_activo=True,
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
            cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc1.id, esta_activo=True,
        )
        # Segundo usuario para probar agrupacion multi-vendedor en /reports/vendedores.
        self.admin2 = Usuario(
            nombre_usuario=f"{p}_admin2", nombre_completo=f"{p} Admin 2", correo=f"{p}_admin2@example.test",
            password_hash=get_password_hash("secret"), rol_id=admin_role.id,
            cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc2.id, esta_activo=True,
        )
        self.db.add_all([self.admin, self.admin2])
        self.db.flush()

        self.cliente = sales_models.Cliente(cuenta_admin_id=self.cuenta.id, nombre_completo=f"{p} Cliente", nit="0")
        self.db.add(self.cliente)
        self.db.flush()

        self.db.add_all([
            inv_models.SucursalProducto(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc1.id, producto_id=self.prod.id, esta_habilitado_venta=True),
            inv_models.SucursalProducto(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc2.id, producto_id=self.prod.id, esta_habilitado_venta=True),
            inv_models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc1.id, presentacion_id=self.pres.id, precio_venta=Decimal("20.00"), precio_minimo=Decimal("10.00"), esta_activo=True),
            inv_models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta.id, sucursal_id=self.suc2.id, presentacion_id=self.pres.id, precio_venta=Decimal("20.00"), precio_minimo=Decimal("10.00"), esta_activo=True),
            inv_models.Stock(producto_id=self.prod.id, almacen_id=self.alm1.id, cantidad=Decimal("0")),
            inv_models.Stock(producto_id=self.prod.id, almacen_id=self.alm2.id, cantidad=Decimal("0")),
        ])
        self.db.commit()

        self.h = self._token(self.admin)
        self.h2 = self._token(self.admin2)
        self.almacen_ids = [self.alm1.id, self.alm2.id]

        for suc in (self.suc1, self.suc2):
            res = self.client.post("/sales/sesiones-caja", headers=self.h, json={"sucursal_id": str(suc.id), "monto_apertura": 0})
            self.assertEqual(res.status_code, 201, res.text)
        res = self.client.post("/sales/sesiones-caja", headers=self.h2, json={"sucursal_id": str(self.suc2.id), "monto_apertura": 0})
        self.assertEqual(res.status_code, 201, res.text)

    def _cleanup(self):
        # Mismo patron self-cleaning por prefijo que test_flujo_delicado_docker.
        self.db.rollback()
        p = f"{self.prefix}%"
        ex = self.db.execute
        ex(text("DELETE FROM ordenes_en_espera WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": p})
        ex(text("DELETE FROM venta_reversion_lotes WHERE reversion_id IN (SELECT r.id FROM venta_reversiones r JOIN ventas v ON v.id=r.venta_id WHERE v.almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM venta_reversiones WHERE venta_id IN (SELECT id FROM ventas WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM devolucion_lotes WHERE devolucion_id IN (SELECT d.id FROM devoluciones d JOIN ventas v ON v.id=d.venta_id WHERE v.almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM detalle_devoluciones WHERE devolucion_id IN (SELECT d.id FROM devoluciones d JOIN ventas v ON v.id=d.venta_id WHERE v.almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM devoluciones WHERE venta_id IN (SELECT id FROM ventas WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM detalle_venta_lotes WHERE detalle_venta_id IN (SELECT dv.id FROM detalle_ventas dv JOIN ventas v ON v.id=dv.venta_id WHERE v.almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM detalle_ventas WHERE venta_id IN (SELECT id FROM ventas WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM pagos_venta WHERE venta_id IN (SELECT id FROM ventas WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM ventas WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
        ex(text("DELETE FROM movimientos_caja WHERE sesion_caja_id IN (SELECT id FROM sesiones_caja WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p))"), {"p": p})
        ex(text("DELETE FROM sesiones_caja WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p)"), {"p": p})
        ex(text("UPDATE movimientos_stock SET lote_item_id=NULL WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM ajuste_inventario_lotes WHERE ajuste_detalle_id IN (SELECT ai.id FROM ajuste_inventario_items ai JOIN productos pr ON pr.id=ai.producto_id WHERE pr.codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM ajuste_inventario_items WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        ex(text("DELETE FROM ajustes_inventario WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})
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

    # ---------------- helpers ----------------

    def _entrada(self, almacen, cantidad, costo):
        res = self.client.post("/inventory/movimientos/entradas-bulk", headers=self.h, json={
            "almacen_id": str(almacen.id),
            "proveedor_id": str(self.prov.id),
            "numero_factura": f"{self.prefix}-FAC-{uuid4().hex[:8]}",
            "items": [{
                "producto_id": str(self.prod.id), "presentacion_id": str(self.pres.id),
                "cantidad": float(cantidad), "cantidad_presentacion": float(cantidad),
                "precio_compra": float(costo), "precio_venta": 20,
                "actualizar_precios": False, "crear_lote": True,
            }],
        })
        self.assertEqual(res.status_code, 200, res.text)

    def _salida(self, almacen, cantidad, motivo="merma"):
        res = self.client.post("/inventory/movimientos/salidas-bulk", headers=self.h, json={
            "almacen_id": str(almacen.id), "motivo": motivo,
            "observaciones": f"{self.prefix} salida",
            "items": [{"producto_id": str(self.prod.id), "cantidad": float(cantidad), "razon": motivo}],
        })
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json().get("fallidos", 0), 0, res.text)

    def _venta(self, suc, almacen, cantidad, precio=Decimal("20.00"), headers=None):
        cant = Decimal(str(cantidad))
        total = (cant * precio).quantize(Decimal("0.01"))
        res = self.client.post("/sales/ventas", headers=headers or self.h, json={
            "sucursal_id": str(suc.id), "almacen_id": str(almacen.id), "cliente_id": str(self.cliente.id),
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

    def _numero_nota(self, venta_id):
        return self.db.query(sales_models.Venta.numero_nota).filter(sales_models.Venta.id == venta_id).scalar()

    def _stock(self, almacen):
        row = self.db.query(inv_models.Stock).filter_by(producto_id=self.prod.id, almacen_id=almacen.id).first()
        return Decimal(str(row.cantidad)) if row else Decimal("0")

    def _gt(self, sql, extra=None):
        s, e = local_day_to_utc_range(self.today.isoformat())
        params = {"s": s, "e": e, "aids": self.almacen_ids}
        if extra:
            params.update(extra)
        return self.db.execute(text(sql), params).scalar()

    def _campo_verdad(self, almacen_ids):
        """(ventas_netas, tickets, ganancia_neta) directo de las tablas, imputado a la fecha de la venta."""
        s, e = local_day_to_utc_range(self.today.isoformat())
        params = {"s": s, "e": e, "aids": almacen_ids}
        bruto = float(self.db.execute(text(
            "SELECT COALESCE(SUM(total),0) FROM ventas WHERE anulada=false AND creado_en>=:s AND creado_en<:e AND almacen_id = ANY(:aids)"
        ), params).scalar())
        tickets = int(self.db.execute(text(
            "SELECT COUNT(*) FROM ventas WHERE anulada=false AND creado_en>=:s AND creado_en<:e AND almacen_id = ANY(:aids)"
        ), params).scalar())
        costo_bruto = float(self.db.execute(text(
            "SELECT COALESCE(SUM(dv.costo_unitario*COALESCE(dv.cantidad_base,dv.cantidad)),0) FROM detalle_ventas dv "
            "JOIN ventas v ON v.id=dv.venta_id WHERE v.anulada=false AND v.creado_en>=:s AND v.creado_en<:e AND v.almacen_id = ANY(:aids)"
        ), params).scalar())
        refund = float(self.db.execute(text(
            "SELECT COALESCE(SUM(d.total),0) FROM devoluciones d JOIN ventas v ON v.id=d.venta_id "
            "WHERE d.anulada=false AND v.anulada=false AND v.creado_en>=:s AND v.creado_en<:e AND v.almacen_id = ANY(:aids)"
        ), params).scalar())
        costo_dev = float(self.db.execute(text(
            "SELECT COALESCE(SUM(dl.cantidad*dl.costo_unitario),0) FROM devolucion_lotes dl JOIN devoluciones d ON d.id=dl.devolucion_id "
            "JOIN ventas v ON v.id=d.venta_id WHERE d.anulada=false AND v.anulada=false AND v.creado_en>=:s AND v.creado_en<:e AND v.almacen_id = ANY(:aids)"
        ), params).scalar())
        ventas_netas = round(bruto - refund, 2)
        ganancia_neta = round((bruto - costo_bruto) - (refund - costo_dev), 2)
        return ventas_netas, tickets, ganancia_neta

    # ---------------- test ----------------

    def test_correspondencia_dashboard_reportes(self):
        D = Decimal

        # ===== 1) ENTRADAS: S1 100@8, S2 100@10 =====
        self._entrada(self.alm1, 100, "8.00")
        self._entrada(self.alm2, 100, "10.00")
        self.db.expire_all()
        self.assertEqual(self._stock(self.alm1), D("100"))
        self.assertEqual(self._stock(self.alm2), D("100"))

        # ===== 2) SALIDA / merma en S1: 10u =====
        self._salida(self.alm1, 10)
        self.db.expire_all()
        self.assertEqual(self._stock(self.alm1), D("90"))
        self.summary["entradas_salida"] = "S1 100@8 -10 merma = 90; S2 100@10"

        # ===== 3) VENTAS =====
        va = self._venta(self.suc1, self.alm1, 10)   # 200, costo 80
        vb = self._venta(self.suc1, self.alm1, 20)   # 400, costo 160  -> devolucion de 5
        vc = self._venta(self.suc1, self.alm1, 8)    # 160             -> correccion a 6
        vd = self._venta(self.suc1, self.alm1, 5)    # 100             -> anulacion
        ve = self._venta(self.suc2, self.alm2, 15)   # 300, costo 150  (sucursal 2)
        self.db.expire_all()
        self.assertEqual(self._stock(self.alm1), D("47"))   # 90 - 10 - 20 - 8 - 5
        self.assertEqual(self._stock(self.alm2), D("85"))   # 100 - 15
        dvb = self._detalle_venta(vb)

        # ===== 4) DEVOLUCION parcial de VB: 5u @ costo 8 =====
        dev = self.client.post("/sales/devoluciones", headers=self.h, json={
            "venta_id": str(vb), "sucursal_id": str(self.suc1.id), "total": 100.0,
            "motivo": f"{self.prefix} devolucion parcial", "tipo_reembolso": "efectivo",
            "detalles": [{
                "detalle_venta_id": str(dvb.id), "producto_id": str(self.prod.id),
                "cantidad": 5, "costo_unitario": 8.00, "precio_unitario": 20.00, "subtotal": 100.0,
            }],
        })
        self.assertEqual(dev.status_code, 201, dev.text)
        dev_id = UUID(dev.json()["id"])
        self.db.expire_all()
        self.assertEqual(self._stock(self.alm1), D("52"), "devolucion de 5 restaura stock 47 -> 52")

        # ===== 5) CORRECCION de VC: 8u -> 6u =====
        n_vc = self._numero_nota(vc)
        corr = self.client.post(f"/sales/ventas/{vc}/corregir", headers=self.h, json={
            "motivo": f"{self.prefix} correccion",
            "venta": {
                "sucursal_id": str(self.suc1.id), "almacen_id": str(self.alm1.id), "cliente_id": str(self.cliente.id),
                "total_bruto": 120.0, "total": 120.0, "descuento": 0, "descuento_tipo": "bs",
                "metodo_pago": "efectivo",
                "pagos": [{"metodo_pago": "efectivo", "monto": 120.0, "monto_recibido": 120.0}],
                "detalles": [{
                    "producto_id": str(self.prod.id), "presentacion_id": str(self.pres.id),
                    "cantidad": 6, "cantidad_presentacion": 6, "cantidad_base": 6,
                    "factor_unidad_base_snapshot": 1, "unidad_base_snapshot": "unidad",
                    "presentacion_nombre_snapshot": "Unidad",
                    "producto_nombre_snapshot": self.prod.nombre, "producto_codigo_snapshot": self.prod.codigo,
                    "costo_unitario": 0, "precio_unitario": 20.00, "subtotal": 120.0,
                }],
            },
        })
        self.assertEqual(corr.status_code, 200, corr.text)
        vc2 = UUID(corr.json()["venta_corregida_id"])
        self.db.expire_all()
        self.assertTrue(self.db.query(sales_models.Venta).filter_by(id=vc).one().anulada)
        self.assertFalse(self.db.query(sales_models.Venta).filter_by(id=vc2).one().anulada)
        # 52 + 8 (revierte VC) - 6 (VC2) = 54
        self.assertEqual(self._stock(self.alm1), D("54"))

        # ===== 6) ANULACION de VD =====
        n_vd = self._numero_nota(vd)
        anul = self.client.post(f"/sales/ventas/{vd}/anular", headers=self.h, json={"motivo": f"{self.prefix} anulacion"})
        self.assertEqual(anul.status_code, 200, anul.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.alm1), D("59"), "anulacion de VD restaura 5")
        self.summary["ops"] = "VA 200, VB 400 (-dev 100), VC->VC2 120, VD 100 anulada, VE 300 (S2)"

        # ===== 7) ORDEN EN ESPERA (precalculada): NO debe impactar nada =====
        dash_antes = self.client.get("/dashboard", headers=self.h, params={"period": "today"}).json()
        oe = self.client.post("/sales/ordenes-espera", headers=self.h, json={
            "sucursal_id": str(self.suc1.id), "total": 999.0, "metodo_pago": "efectivo",
            "items": [{"producto_id": str(self.prod.id), "cantidad": 50, "precio": 20}],
        })
        self.assertEqual(oe.status_code, 201, oe.text)
        destinatarios_proforma = self.client.get(
            "/sales/ordenes-espera/destinatarios",
            headers=self.h,
            params={"orden_id": oe.json()["id"]},
        )
        self.assertEqual(destinatarios_proforma.status_code, 200, destinatarios_proforma.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.alm1), D("59"), "la precalculada NO mueve stock")
        dash_despues = self.client.get("/dashboard", headers=self.h, params={"period": "today"}).json()
        self.assertEqual(dash_antes["currentSales"], dash_despues["currentSales"], "la precalculada NO altera ventas del dashboard")
        self.assertEqual(dash_antes["currentTickets"], dash_despues["currentTickets"], "la precalculada NO cuenta como ticket")
        ventas_list = self.client.get("/sales/ventas", headers=self.h, params={"fecha_inicio": self.today.isoformat(), "fecha_fin": self.today.isoformat(), "limit": 200})
        self.assertEqual(ventas_list.status_code, 200, ventas_list.text)
        filas = ventas_list.json()["ventas"]
        no_anuladas = [v for v in filas if not v.get("anulada")]
        self.assertEqual(len(no_anuladas), 4, "solo las 4 ventas reales; la precalculada no aparece en /sales/ventas")
        self.assertFalse(any(abs(float(v["total"]) - 999.0) < 0.01 for v in filas),
                         "el total 999 de la orden en espera no aparece como venta")
        self.summary["precalculada"] = "orden en espera creada: 0 impacto en stock / dashboard / lista de ventas"

        # ===== 8) VERDAD DE CAMPO (NETA) =====
        gt_sales, gt_tickets, gt_profit = self._campo_verdad(self.almacen_ids)
        # esperado: bruto VA200 + VB400 + VC2 120 + VE300 = 1020 ; refund 100 ; neto 920
        self.assertAlmostEqual(gt_sales, 920.0, places=2)
        self.assertEqual(gt_tickets, 4)                       # VA, VB, VC2, VE (VC y VD anuladas)
        # costo bruto: 80 + 160 + 48 + 150 = 438 ; profit bruto 582 ; costo_dev 40 ; neto 582-60 = 522
        self.assertAlmostEqual(gt_profit, 522.0, places=2)

        s1_sales, s1_tickets, s1_profit = self._campo_verdad([self.alm1.id])
        s2_sales, s2_tickets, s2_profit = self._campo_verdad([self.alm2.id])
        self.assertAlmostEqual(s1_sales, 620.0, places=2)     # (200+400+120) - 100
        self.assertAlmostEqual(s2_sales, 300.0, places=2)
        self.assertAlmostEqual(s1_profit, 372.0, places=2)    # (720-288) - 60
        self.assertAlmostEqual(s2_profit, 150.0, places=2)
        self.summary["verdad_campo"] = f"global neto={gt_sales}/{gt_tickets}/{gt_profit}; S1={s1_sales}/{s1_profit}; S2={s2_sales}/{s2_profit}"

        # ===== 9) DASHBOARD global (period=today) =====
        dj = self.client.get("/dashboard", headers=self.h, params={"period": "today"}).json()
        self.assertAlmostEqual(dj["currentSales"], gt_sales, places=2)
        self.assertEqual(dj["currentTickets"], gt_tickets)
        self.assertAlmostEqual(dj["gananciaActual"], gt_profit, places=2)

        # trendData: tickets por punto (campo nuevo) y consistencia de agregados
        self.assertTrue(all("tickets" in t for t in dj["trendData"]), "cada punto de trend trae 'tickets'")
        self.assertEqual(sum(int(t["tickets"]) for t in dj["trendData"]), dj["currentTickets"],
                         "suma de tickets del trend == currentTickets")
        self.assertAlmostEqual(sum(float(t["sales"]) for t in dj["trendData"]), dj["currentSales"], places=2,
                               msg="suma de ventas del trend == currentSales (NETO)")

        # sixMonthLabels: 6 meses dinamicos terminando en el mes actual (fix labels hardcodeados)
        meses = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
        now_local = datetime.now(TZ)
        esperado_labels = []
        for i in range(5, -1, -1):
            m = now_local.month - i
            while m < 1:
                m += 12
            esperado_labels.append(meses[m - 1])
        self.assertEqual(dj["sixMonthLabels"], esperado_labels)
        self.assertEqual(len(dj["sixMonthData"]), 6)
        self.assertGreaterEqual(round(float(dj["sixMonthData"][5]), 2), round(gt_sales, 2),
                                "el mes en curso del historico incluye las ventas de hoy")

        # branchPerformance: NETO por sucursal, suma == total (fix B2)
        bp = {b["sucursalNombre"]: b for b in dj["branchPerformance"]}
        self.assertIn(self.suc1.nombre, bp)
        self.assertIn(self.suc2.nombre, bp)
        self.assertAlmostEqual(bp[self.suc1.nombre]["ventas"], s1_sales, places=2)
        self.assertAlmostEqual(bp[self.suc2.nombre]["ventas"], s2_sales, places=2)
        self.assertAlmostEqual(bp[self.suc1.nombre]["ganancia"], s1_profit, places=2)
        self.assertAlmostEqual(bp[self.suc2.nombre]["ganancia"], s2_profit, places=2)
        self.assertAlmostEqual(
            sum(b["ventas"] for b in dj["branchPerformance"] if b["sucursalNombre"] in (self.suc1.nombre, self.suc2.nombre)),
            gt_sales, places=2, msg="suma de ventas por sucursal == currentSales global")

        # ===== 10) DASHBOARD filtrado por sucursal (fix B4) =====
        dj1 = self.client.get("/dashboard", headers=self.h, params={"period": "today", "sucursal_id": str(self.suc1.id)}).json()
        self.assertAlmostEqual(dj1["currentSales"], s1_sales, places=2)
        self.assertAlmostEqual(dj1["gananciaActual"], s1_profit, places=2)
        self.assertEqual(dj1["currentTickets"], s1_tickets)
        nombres_bp1 = [b["sucursalNombre"] for b in dj1["branchPerformance"]]
        self.assertEqual(nombres_bp1, [self.suc1.nombre],
                         "con filtro de sucursal, branchPerformance devuelve solo esa sucursal")
        self.summary["dashboard"] = (
            f"global {dj['currentSales']}/{dj['currentTickets']}/{dj['gananciaActual']} == verdad; "
            f"filtro S1 {dj1['currentSales']}/{dj1['gananciaActual']}; branchPerf suma == total")

        # ===== 11) /reports/vendedores: period == desde/hasta (fix B6) y NETO =====
        rv_period = self.client.get("/reports/vendedores", headers=self.h, params={"period": "today", "top_n": 20})
        self.assertEqual(rv_period.status_code, 200, rv_period.text)
        rv_fechas = self.client.get("/reports/vendedores", headers=self.h,
                                    params={"desde": self.today.isoformat(), "hasta": self.today.isoformat(), "top_n": 20})
        self.assertEqual(rv_fechas.status_code, 200, rv_fechas.text)
        self.assertEqual(rv_period.json()["rows"], rv_fechas.json()["rows"], "period=today == desde=hasta=hoy")
        row_admin = next((r for r in rv_period.json()["rows"] if r["vendedor_id"] == str(self.admin.id)), None)
        self.assertIsNotNone(row_admin)
        self.assertEqual(row_admin["tickets"], gt_tickets)
        self.assertAlmostEqual(row_admin["ventas_bs"], gt_sales, places=2)     # NETO de devoluciones == dashboard
        self.assertAlmostEqual(row_admin["ganancia_bs"], gt_profit, places=2)  # NETO == dashboard.gananciaActual
        # filtro por sucursal en el reporte
        rv_s1 = self.client.get("/reports/vendedores", headers=self.h,
                                params={"period": "today", "sucursal_id": str(self.suc1.id), "top_n": 20}).json()
        row_admin_s1 = next((r for r in rv_s1["rows"] if r["vendedor_id"] == str(self.admin.id)), None)
        self.assertIsNotNone(row_admin_s1)
        self.assertAlmostEqual(row_admin_s1["ventas_bs"], s1_sales, places=2)
        self.assertAlmostEqual(row_admin_s1["ganancia_bs"], s1_profit, places=2)
        self.summary["reporte_vendedores"] = (
            f"period==fechas; admin global {row_admin['ventas_bs']}/{row_admin['ganancia_bs']} == dashboard; "
            f"S1 {row_admin_s1['ventas_bs']}/{row_admin_s1['ganancia_bs']} == verdad S1")

        # ===== 12) /reports/margen-por-producto: NETO y == dashboard =====
        mp = self.client.get("/reports/margen-por-producto", headers=self.h,
                             params={"desde": self.today.isoformat(), "hasta": self.today.isoformat()})
        self.assertEqual(mp.status_code, 200, mp.text)
        row_p = next((r for r in mp.json()["rows"] if r["producto_id"] == str(self.prod.id)), None)
        self.assertIsNotNone(row_p)
        self.assertAlmostEqual(row_p["ventas_bs"], gt_sales, places=2)
        self.assertAlmostEqual(row_p["ganancia_bs"], gt_profit, places=2)
        self.assertAlmostEqual(row_p["cantidad_total"], 46.0, places=2)   # 10+20+6+15 - 5 devueltas
        self.summary["reporte_margen"] = f"P NETO ventas {row_p['ventas_bs']} ganancia {row_p['ganancia_bs']} (== dashboard), cant 46"

        # ===== 13) /reports/devoluciones =====
        rd = self.client.get("/reports/devoluciones", headers=self.h,
                             params={"desde": self.today.isoformat(), "hasta": self.today.isoformat()})
        self.assertEqual(rd.status_code, 200, rd.text)
        rows_rd = [r for r in rd.json()["rows"] if r["devolucion_id"] == str(dev_id)]
        self.assertEqual(len(rows_rd), 1)
        self.assertAlmostEqual(rows_rd[0]["total_bs"], 100.0, places=2)
        self.assertEqual(rows_rd[0]["venta_numero_nota"], self._numero_nota(vb))
        self.summary["reporte_devoluciones"] = "1 devolucion de 100.00 ligada a VB"

        # ===== 14) /reports/ventas-anuladas: VC (correccion) y VD (anulacion) =====
        va_rep = self.client.get("/reports/ventas-anuladas", headers=self.h,
                                 params={"desde": self.today.isoformat(), "hasta": self.today.isoformat()})
        self.assertEqual(va_rep.status_code, 200, va_rep.text)
        notas = {r["numero_nota"]: r for r in va_rep.json()["rows"]}
        self.assertIn(n_vc, notas)
        self.assertIn(n_vd, notas)
        self.assertAlmostEqual(notas[n_vc]["total_bs"], 160.0, places=2)
        self.assertAlmostEqual(notas[n_vd]["total_bs"], 100.0, places=2)
        self.summary["reporte_ventas_anuladas"] = f"contiene VC (#{n_vc}, 160) y VD (#{n_vd}, 100)"

    def test_year_rango_manual_y_vendedores_multi(self):
        """Cubre: group_unit != 'day' (period=year), rango manual desde/hasta,
        /reports/vendedores con 2 vendedores + devolucion TOTAL + filtro almacen_id."""
        D = Decimal
        self._entrada(self.alm1, 200, "10.00")
        self._entrada(self.alm2, 200, "10.00")

        v1 = self._venta(self.suc1, self.alm1, 10, headers=self.h)    # admin  200 (dev total)
        v2 = self._venta(self.suc1, self.alm1, 20, headers=self.h)    # admin  400
        v3 = self._venta(self.suc2, self.alm2, 30, headers=self.h2)   # admin2 600
        self.db.expire_all()
        dv1 = self._detalle_venta(v1)

        # DEVOLUCION TOTAL de V1 (10u): la venta sigue contando como ticket pero neto 0
        dev = self.client.post("/sales/devoluciones", headers=self.h, json={
            "venta_id": str(v1), "sucursal_id": str(self.suc1.id), "total": 200.0,
            "motivo": f"{self.prefix} devolucion total", "tipo_reembolso": "efectivo",
            "detalles": [{
                "detalle_venta_id": str(dv1.id), "producto_id": str(self.prod.id),
                "cantidad": 10, "costo_unitario": 10.00, "precio_unitario": 20.00, "subtotal": 200.0,
            }],
        })
        self.assertEqual(dev.status_code, 201, dev.text)

        gt_sales, gt_tickets, gt_profit = self._campo_verdad(self.almacen_ids)
        self.assertAlmostEqual(gt_sales, 1000.0, places=2)   # (200+400+600) - 200
        self.assertEqual(gt_tickets, 3)                       # V1 sigue siendo ticket pese a devolucion total
        self.assertAlmostEqual(gt_profit, 500.0, places=2)    # 600 bruto - (200 - 100)
        s1_sales, _, s1_profit = self._campo_verdad([self.alm1.id])
        s2_sales, _, s2_profit = self._campo_verdad([self.alm2.id])
        self.assertAlmostEqual(s1_sales, 400.0, places=2)     # (200+400) - 200
        self.assertAlmostEqual(s2_sales, 600.0, places=2)

        # ===== A) period=year -> group_unit='month' =====
        dy = self.client.get("/dashboard", headers=self.h, params={"period": "year"}).json()
        self.assertAlmostEqual(dy["currentSales"], gt_sales, places=2)
        self.assertEqual(dy["currentTickets"], gt_tickets)
        self.assertAlmostEqual(dy["gananciaActual"], gt_profit, places=2)
        self.assertTrue(all("tickets" in t for t in dy["trendData"]))
        self.assertEqual(sum(int(t["tickets"]) for t in dy["trendData"]), dy["currentTickets"],
                         "trend por mes: suma de tickets == currentTickets")
        self.assertAlmostEqual(sum(float(t["sales"]) for t in dy["trendData"]), dy["currentSales"], places=2)

        # ===== B) rango manual desde/hasta = hoy =====
        drng = self.client.get("/dashboard", headers=self.h, params={
            "desde": self.today.isoformat(), "hasta": self.today.isoformat()}).json()
        self.assertAlmostEqual(drng["currentSales"], gt_sales, places=2)
        self.assertAlmostEqual(drng["gananciaActual"], gt_profit, places=2)
        bp = {b["sucursalNombre"]: b for b in drng["branchPerformance"]}
        self.assertAlmostEqual(bp[self.suc1.nombre]["ventas"], s1_sales, places=2)
        self.assertAlmostEqual(bp[self.suc2.nombre]["ventas"], s2_sales, places=2)
        self.assertAlmostEqual(sum(b["ventas"] for b in drng["branchPerformance"]), gt_sales, places=2,
                               msg="branchPerformance con rango manual: suma == currentSales")

        # ===== C) /reports/vendedores con 2 vendedores =====
        rv = self.client.get("/reports/vendedores", headers=self.h, params={"period": "today", "top_n": 20}).json()
        by_id = {r["vendedor_id"]: r for r in rv["rows"]}
        self.assertIn(str(self.admin.id), by_id)
        self.assertIn(str(self.admin2.id), by_id)
        # admin: V1 (200, dev total) + V2 (400) -> ventas 400, ganancia (100+200) - (200-100) = 200
        self.assertEqual(by_id[str(self.admin.id)]["tickets"], 2)
        self.assertAlmostEqual(by_id[str(self.admin.id)]["ventas_bs"], 400.0, places=2)
        self.assertAlmostEqual(by_id[str(self.admin.id)]["ganancia_bs"], 200.0, places=2)
        # admin2: V3 (600), sin devoluciones
        self.assertEqual(by_id[str(self.admin2.id)]["tickets"], 1)
        self.assertAlmostEqual(by_id[str(self.admin2.id)]["ventas_bs"], 600.0, places=2)
        self.assertAlmostEqual(by_id[str(self.admin2.id)]["ganancia_bs"], 300.0, places=2)
        # la suma de vendedores == dashboard
        self.assertAlmostEqual(sum(r["ventas_bs"] for r in rv["rows"]), gt_sales, places=2)
        self.assertAlmostEqual(sum(r["ganancia_bs"] for r in rv["rows"]), gt_profit, places=2)
        # period == desde/hasta
        rv_f = self.client.get("/reports/vendedores", headers=self.h, params={
            "desde": self.today.isoformat(), "hasta": self.today.isoformat(), "top_n": 20}).json()
        self.assertEqual(rv["rows"], rv_f["rows"])

        # ===== D) filtro almacen_id =====
        rv_a1 = self.client.get("/reports/vendedores", headers=self.h, params={
            "period": "today", "almacen_id": str(self.alm1.id), "top_n": 20}).json()
        ids_a1 = {r["vendedor_id"] for r in rv_a1["rows"]}
        self.assertEqual(ids_a1, {str(self.admin.id)}, "almacen_id=alm1 -> solo admin (vendio en S1)")
        self.assertAlmostEqual(rv_a1["rows"][0]["ventas_bs"], 400.0, places=2)
        rv_a2 = self.client.get("/reports/vendedores", headers=self.h, params={
            "period": "today", "almacen_id": str(self.alm2.id), "top_n": 20}).json()
        ids_a2 = {r["vendedor_id"] for r in rv_a2["rows"]}
        self.assertEqual(ids_a2, {str(self.admin2.id)}, "almacen_id=alm2 -> solo admin2 (vendio en S2)")
        self.assertAlmostEqual(rv_a2["rows"][0]["ventas_bs"], 600.0, places=2)

        self.summary["casos_extra"] = (
            f"year: {dy['currentSales']}/{dy['currentTickets']}/{dy['gananciaActual']} == verdad (trend x mes ok); "
            f"rango manual == period; vendedores multi: admin 400/200 + admin2 600/300 == dashboard; almacen_id filtra ok")


if __name__ == "__main__":
    unittest.main()
