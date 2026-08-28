import json
import unittest
import threading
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

    def put(self, path, headers=None, json=None):
        return self.request("PUT", path, headers=headers, json_body=json)

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)


class Phase7PostSaleReversalsDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QA7_{uuid4().hex[:10]}"
        self.client = RealHttpClient()
        self.summary = {}
        self.created = {
            "cuentas": [], "sucursales": [], "almacenes": [], "proveedores": [],
            "productos": [], "presentaciones": [], "usuarios": [], "roles": [],
            "lotes": [], "ventas": [], "reversiones": [], "devoluciones": [],
        }
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("PHASE7_DOCKER_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

    def _perm(self, code):
        perm = self.db.query(Permiso).filter(Permiso.codigo == code).first()
        self.assertIsNotNone(perm, code)
        return perm

    def _token(self, user):
        return {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}

    def _setup_base_data(self):
        admin_role = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        if not admin_role:
            admin_role = Rol(nombre="admin", descripcion="QA Fase 7 admin")
            admin_role.permisos = [self._perm(p) for p in ["operaciones", "inventario", "stock_ajustar", "editar"]]
            self.db.add(admin_role)
            self.db.flush()
            self.created["roles"].append(admin_role.id)

        self.cuenta_a = CuentaAdmin(nombre=f"{self.prefix} Cuenta A", codigo=f"{self.prefix}_A", esta_activo=True)
        self.cuenta_b = CuentaAdmin(nombre=f"{self.prefix} Cuenta B", codigo=f"{self.prefix}_B", esta_activo=True)
        self.db.add_all([self.cuenta_a, self.cuenta_b])
        self.db.flush()
        self.created["cuentas"].extend([self.cuenta_a.id, self.cuenta_b.id])

        self.suc_a = inv_models.Sucursal(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Sucursal A")
        self.suc_b = inv_models.Sucursal(cuenta_admin_id=self.cuenta_b.id, nombre=f"{self.prefix} Sucursal B")
        self.db.add_all([self.suc_a, self.suc_b])
        self.db.flush()
        self.created["sucursales"].extend([self.suc_a.id, self.suc_b.id])

        self.alm_a = inv_models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Principal A")
        self.alm_b = inv_models.Almacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, nombre=f"{self.prefix} Principal B")
        self.db.add_all([self.alm_a, self.alm_b])
        self.db.flush()
        self.created["almacenes"].extend([self.alm_a.id, self.alm_b.id])
        self.suc_a.almacen_principal_id = self.alm_a.id
        self.suc_b.almacen_principal_id = self.alm_b.id
        self.db.add_all([
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.alm_a.id, es_principal=True),
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, almacen_id=self.alm_b.id, es_principal=True),
        ])

        self.prov_a = inv_models.Proveedor(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Proveedor A")
        self.db.add(self.prov_a)
        self.db.flush()
        self.created["proveedores"].append(self.prov_a.id)

        self.prod_a = inv_models.Producto(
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
        self.db.add(self.prod_a)
        self.db.flush()
        self.created["productos"].append(self.prod_a.id)

        self.base_a = inv_models.ProductoPresentacion(producto_id=self.prod_a.id, cuenta_admin_id=self.cuenta_a.id, nombre="Unidad", factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True)
        self.db.add(self.base_a)
        self.db.flush()
        self.created["presentaciones"].append(self.base_a.id)

        self.admin_a = Usuario(nombre_usuario=f"{self.prefix}_admin_a", correo=f"{self.prefix}_admin_a@example.test", password_hash=get_password_hash("secret"), rol_id=admin_role.id, cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True)
        self.admin_b = Usuario(nombre_usuario=f"{self.prefix}_admin_b", correo=f"{self.prefix}_admin_b@example.test", password_hash=get_password_hash("secret"), rol_id=admin_role.id, cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, esta_activo=True)
        self.db.add_all([self.admin_a, self.admin_b])
        self.db.flush()
        self.created["usuarios"].extend([self.admin_a.id, self.admin_b.id])

        self.db.add(inv_models.SucursalProducto(
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id,
            producto_id=self.prod_a.id, esta_habilitado_venta=True,
        ))
        self.db.add(inv_models.SucursalPresentacionPrecio(
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id,
            presentacion_id=self.base_a.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True,
        ))
        self.db.add(inv_models.Stock(producto_id=self.prod_a.id, almacen_id=self.alm_a.id, cantidad=Decimal("0")))
        self.db.commit()

        self.h_admin_a = self._token(self.admin_a)
        self.h_admin_b = self._token(self.admin_b)

    # ---------- helpers ----------

    def _entrada_directa(self, cantidad_base="100", costo="50", cantidad_presentacion="100"):
        res = self.client.post("/inventory/movimientos/entradas-bulk", headers=self.h_admin_a, json={
            "almacen_id": str(self.alm_a.id),
            "proveedor_id": str(self.prov_a.id),
            "numero_factura": f"{self.prefix}-FAC-{uuid4().hex[:8]}",
            "items": [{
                "producto_id": str(self.prod_a.id),
                "presentacion_id": str(self.base_a.id),
                "cantidad": float(Decimal(cantidad_presentacion)),
                "cantidad_presentacion": float(Decimal(cantidad_presentacion)),
                "precio_compra": float(Decimal(costo)),
                "precio_venta": 1,
                "actualizar_precios": False,
                "crear_lote": True,
            }],
        })
        self.assertEqual(res.status_code, 200, res.text)
        return res

    def _lote_items(self):
        return self.db.query(inv_models.LoteItem).filter(inv_models.LoteItem.producto_id == self.prod_a.id).order_by(inv_models.LoteItem.id).all()

    def _stock(self):
        stock = self.db.query(inv_models.Stock).filter_by(producto_id=self.prod_a.id, almacen_id=self.alm_a.id).first()
        return Decimal(str(stock.cantidad if stock else 0))

    def _abrir_caja(self, headers=None, sucursal=None):
        res = self.client.post("/sales/sesiones-caja", headers=headers or self.h_admin_a, json={"sucursal_id": str((sucursal or self.suc_a).id), "monto_apertura": 0})
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()["id"]

    def _crear_venta(self, cantidad="5", metodo_pago="efectivo", headers=None, total=None):
        cant = Decimal(cantidad)
        precio = Decimal("1.00")
        total = total or (cant * precio).quantize(Decimal("0.01"))
        res = self.client.post("/sales/ventas", headers=headers or self.h_admin_a, json={
            "sucursal_id": str(self.suc_a.id),
            "almacen_id": str(self.alm_a.id),
            "total_bruto": float(total),
            "total": float(total),
            "descuento": 0,
            "descuento_tipo": "bs",
            "metodo_pago": metodo_pago,
            "pagos": [{"metodo_pago": metodo_pago, "monto": float(total), "monto_recibido": float(total)}],
            "detalles": [{
                "producto_id": str(self.prod_a.id),
                "presentacion_id": str(self.base_a.id),
                "cantidad": float(cant),
                "cantidad_presentacion": float(cant),
                "cantidad_base": float(cant),
                "factor_unidad_base_snapshot": 1,
                "unidad_base_snapshot": "unidad",
                "presentacion_nombre_snapshot": "Unidad",
                "producto_nombre_snapshot": self.prod_a.nombre,
                "producto_codigo_snapshot": self.prod_a.codigo,
                "costo_unitario": 0.50,
                "precio_unitario": float(precio),
                "subtotal": float(total),
            }],
        })
        self.assertEqual(res.status_code, 201, res.text)
        venta_id = UUID(res.json()["id"])
        self.created["ventas"].append(venta_id)
        return venta_id

    def _dvl(self, venta_id):
        return self.db.query(sales_models.DetalleVentaLote).join(
            sales_models.DetalleVenta, sales_models.DetalleVentaLote.detalle_venta_id == sales_models.DetalleVenta.id
        ).filter(sales_models.DetalleVenta.venta_id == venta_id).all()

    def _anular(self, venta_id, headers=None, motivo="QA anulacion"):
        return self.client.post(f"/sales/ventas/{venta_id}/anular", headers=headers or self.h_admin_a, json={"motivo": motivo})

    def _reversion(self, venta_id):
        return self.db.query(sales_models.VentaReversion).filter(sales_models.VentaReversion.venta_id == venta_id).first()

    # ---------- tests ----------

    def test_phase7_post_sale_operations(self):
        # Stock inicial con dos capas FIFO de costos distintos.
        self._entrada_directa(cantidad_base="100", costo="50")
        self._entrada_directa(cantidad_base="100", costo="65")
        self.db.expire_all()
        lote_items = self._lote_items()
        self.assertEqual(len(lote_items), 2)
        self.assertEqual(sorted(Decimal(str(li.costo_unitario)) for li in lote_items), [Decimal("50.00"), Decimal("65.00")])
        self.assertEqual(self._stock(), Decimal("200.000000"))
        self.summary["setup"] = "two FIFO layers (costo 0.50 / 0.65), stock=200"

        self._abrir_caja()
        venta_id = self._crear_venta(cantidad="10", total="10.00")
        self.db.expire_all()
        self.assertEqual(self._stock(), Decimal("190.000000"))
        dvls = self._dvl(venta_id)
        self.assertEqual(len(dvls), 1)
        dvl = dvls[0]
        consumido_lote_id = dvl.lote_item_id
        lote1 = self.db.query(inv_models.LoteItem).filter(inv_models.LoteItem.id == consumido_lote_id).one()
        self.assertEqual(Decimal(str(lote1.cantidad_original)), Decimal("100.000000"))
        self.assertEqual(Decimal(str(lote1.cantidad_restante)), Decimal("90.000000"))
        self.assertEqual(Decimal(str(dvl.cantidad)), Decimal("10.000000"))
        self.summary["sale_consumption"] = "venta 10 unidades consume capa 0.50; cantidad_restante 100->90"

        # --- Anulación FIFO exacta ---
        res = self._anular(venta_id)
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        self.assertEqual(self._stock(), Decimal("200.000000"))
        reversion = self._reversion(venta_id)
        self.assertIsNotNone(reversion)
        self.assertEqual(reversion.tipo, "anulacion")
        self.assertEqual(reversion.estado, "completada")
        # Restauró exactamente al mismo LoteItem, sin lote sintético.
        lote1 = self.db.query(inv_models.LoteItem).filter(inv_models.LoteItem.id == consumido_lote_id).one()
        self.assertEqual(Decimal(str(lote1.cantidad_restante)), Decimal("100.000000"))
        self.assertLessEqual(Decimal(str(lote1.cantidad_restante)), Decimal(str(lote1.cantidad_original)))
        # Trazabilidad VentaReversionLote con el lote restaurado.
        rl = self.db.query(sales_models.VentaReversionLote).filter(sales_models.VentaReversionLote.reversion_id == reversion.id).all()
        self.assertEqual(len(rl), 1)
        self.assertEqual(rl[0].lote_item_id, consumido_lote_id)
        self.assertEqual(Decimal(str(rl[0].cantidad)), Decimal("10.000000"))
        self.assertEqual(rl[0].costo_unitario, dvl.costo_unitario)
        # MovimientoStock compensatorio entrada con ref_id = reversion.id.
        mov = self.db.query(inv_models.MovimientoStock).filter(
            inv_models.MovimientoStock.ref_id == reversion.id,
            inv_models.MovimientoStock.tipo == "entrada",
        ).all()
        self.assertEqual(len(mov), 1)
        self.assertEqual(Decimal(str(mov[0].cantidad)), Decimal("10.000000"))
        # No se creó lote sintético.
        self.assertEqual(len(self._lote_items()), 2)
        # Venta marcada como anulada (legacy) + historial intacto.
        venta = self.db.query(sales_models.Venta).filter(sales_models.Venta.id == venta_id).one()
        self.assertTrue(venta.anulada)
        self.assertEqual(venta.anulada_motivo, "QA anulacion")
        self.assertEqual(venta.venta_original_id, None)
        # Idempotencia: doble anulación rechazada.
        res2 = self._anular(venta_id)
        self.assertGreaterEqual(res2.status_code, 400, res2.text)
        self.assertEqual(len(self.db.query(sales_models.VentaReversion).filter(sales_models.VentaReversion.venta_id == venta_id).all()), 1)
        self.summary["reversal_fifo"] = "restored exact LoteItem 90->100, cantidad_restante<=original, no synthetic lot, MovimientoStock entrada ref=reversion, unique reversion"

        # --- Rollback: fallo forzado en medio de la reversión ---
        v2 = self._crear_venta(cantidad="10", total="10.00")
        self.db.expire_all()
        stock_before = self._stock()
        self.db.execute(text("""
            CREATE OR REPLACE FUNCTION qa7_fail_reversion() RETURNS trigger AS $$
            BEGIN
                IF NEW.reversion_id IS NOT NULL THEN
                    RAISE EXCEPTION 'QA7 forced reversion failure';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """))
        self.db.execute(text("CREATE TRIGGER qa7_fail_reversion_trg BEFORE INSERT ON venta_reversion_lotes FOR EACH ROW EXECUTE FUNCTION qa7_fail_reversion()"))
        self.db.commit()
        try:
            res = self._anular(v2)
            self.assertGreaterEqual(res.status_code, 400, res.text)
        finally:
            self.db.rollback()
            self.db.execute(text("DROP TRIGGER IF EXISTS qa7_fail_reversion_trg ON venta_reversion_lotes"))
            self.db.execute(text("DROP FUNCTION IF EXISTS qa7_fail_reversion()"))
            self.db.commit()
        self.db.expire_all()
        self.assertEqual(self._stock(), stock_before)
        self.assertIsNone(self._reversion(v2))
        venta_v2 = self.db.query(sales_models.Venta).filter(sales_models.Venta.id == v2).one()
        self.assertFalse(venta_v2.anulada)
        self.summary["atomicity"] = "forced failure during reversal rolled back stock/reversion/legacy flag"

        # --- Devolución parcial con trazabilidad ---
        v3 = self._crear_venta(cantidad="20", total="20.00")
        self.db.expire_all()
        dv3 = self.db.query(sales_models.DetalleVenta).filter(sales_models.DetalleVenta.venta_id == v3).one()
        dev = self.client.post("/sales/devoluciones", headers=self.h_admin_a, json={
            "venta_id": str(v3),
            "sucursal_id": str(self.suc_a.id),
            "total": 5.0,
            "motivo": "QA devolucion parcial",
            "tipo_reembolso": "efectivo",
            "detalles": [{
                "detalle_venta_id": str(dv3.id),
                "producto_id": str(self.prod_a.id),
                "cantidad": 5,
                "costo_unitario": 0.50,
                "precio_unitario": 1.00,
                "subtotal": 5.0,
            }],
        })
        self.assertEqual(dev.status_code, 201, dev.text)
        self.db.expire_all()
        self.assertEqual(self._stock(), Decimal("175.000000"))
        dev_obj = self.db.query(sales_models.Devolucion).filter(sales_models.Devolucion.id == UUID(dev.json()["id"])).one()
        self.created["devoluciones"].append(dev_obj.id)
        # cantidad_devuelta acumulada en el detalle de venta (sin modificar cantidad vendida).
        dv3 = self.db.query(sales_models.DetalleVenta).filter(sales_models.DetalleVenta.id == dv3.id).one()
        self.assertEqual(Decimal(str(dv3.cantidad)), Decimal("20.000000"))
        self.assertEqual(Decimal(str(dv3.cantidad_devuelta)), Decimal("5.000000"))
        # Trazabilidad DevolucionLote registrada con el LoteItem reabierto.
        dl = self.db.query(sales_models.DevolucionLote).filter(sales_models.DevolucionLote.devolucion_id == dev_obj.id).all()
        self.assertEqual(len(dl), 1)
        self.assertEqual(Decimal(str(dl[0].cantidad)), Decimal("5.000000"))
        li = self.db.query(inv_models.LoteItem).filter(inv_models.LoteItem.id == dl[0].lote_item_id).one()
        self.assertLessEqual(Decimal(str(li.cantidad_restante)), Decimal(str(li.cantidad_original)))
        # Costo de la devolución correcto en DetalleDevolucion.
        det_dev = self.db.query(sales_models.DetalleDevolucion).filter(sales_models.DetalleDevolucion.devolucion_id == dev_obj.id).one()
        self.assertEqual(Decimal(str(det_dev.costo_unitario)), Decimal("0.50"))
        # Devolución excesiva rechazada (límite = vendido - devuelto).
        excesivo = self.client.post("/sales/devoluciones", headers=self.h_admin_a, json={
            "venta_id": str(v3),
            "sucursal_id": str(self.suc_a.id),
            "total": 16.0,
            "motivo": "QA excesivo",
            "tipo_reembolso": "efectivo",
            "detalles": [{
                "detalle_venta_id": str(dv3.id),
                "producto_id": str(self.prod_a.id),
                "cantidad": 16,
                "costo_unitario": 0.50,
                "precio_unitario": 1.00,
                "subtotal": 16.0,
            }],
        })
        self.assertGreaterEqual(excesivo.status_code, 400, excesivo.text)
        self.summary["partial_return"] = "cantidad vendida intacta=20, devuelta=5, DevolucionLote trazable, costo 0.50, excesiva rechazada"

        # --- Anulación de venta con caja cerrada (efectivo) ---
        v4 = self._crear_venta(cantidad="10", total="10.00")
        sesion_venta = self.db.query(sales_models.SesionCaja).filter(sales_models.SesionCaja.usuario_id == self.admin_a.id, sales_models.SesionCaja.estado == "abierta").first()
        sesion_venta.estado = "cerrada"
        sesion_venta.cierre_en = None
        self.db.commit()
        # Sin caja abierta actual -> debe pedir abrir caja.
        res = self._anular(v4)
        self.assertEqual(res.status_code, 400, res.text)
        # Abrir nueva caja y anular -> egreso compensatorio en la nueva sesión.
        nueva_sesion_id = self._abrir_caja()
        res = self._anular(v4)
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        egresos = self.db.query(sales_models.MovimientoCaja).filter(
            sales_models.MovimientoCaja.sesion_caja_id == UUID(nueva_sesion_id),
            sales_models.MovimientoCaja.tipo == "egreso",
        ).all()
        self.assertEqual(len(egresos), 1)
        self.assertEqual(Decimal(str(egresos[0].monto)), Decimal("10.00"))
        # La sesión cerrada original no se alteró y la venta original no se borró.
        sesion_venta = self.db.query(sales_models.SesionCaja).filter(sales_models.SesionCaja.id == sesion_venta.id).one()
        self.assertEqual(sesion_venta.estado, "cerrada")
        self.assertTrue(self.db.query(sales_models.Venta).filter(sales_models.Venta.id == v4).one().anulada)
        self.summary["closed_cash_reversal"] = "efectivo con caja cerrada exige caja abierta; egreso -10 en nueva sesión; +10 original no borrado"

        # --- Anulación de venta NO efectivo (sin egreso) ---
        def _egresos_admin():
            return self.db.query(sales_models.MovimientoCaja).join(
                sales_models.SesionCaja, sales_models.MovimientoCaja.sesion_caja_id == sales_models.SesionCaja.id
            ).filter(
                sales_models.SesionCaja.usuario_id == self.admin_a.id,
                sales_models.MovimientoCaja.tipo == "egreso",
            ).count()

        egresos_before = _egresos_admin()
        v5 = self._crear_venta(cantidad="10", total="10.00", metodo_pago="transferencia")
        res = self._anular(v5)
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        self.assertEqual(_egresos_admin(), egresos_before)
        self.summary["non_cash_reversal"] = "venta transferencia anulada sin egreso de caja"

        # --- Corrección atómica ---
        v6 = self._crear_venta(cantidad="10", total="10.00")
        self.db.expire_all()
        stock_before_corr = self._stock()
        res = self.client.post(f"/sales/ventas/{v6}/corregir", headers=self.h_admin_a, json={
            "motivo": "QA correccion",
            "venta": {
                "sucursal_id": str(self.suc_a.id),
                "almacen_id": str(self.alm_a.id),
                "total_bruto": 8.0,
                "total": 8.0,
                "descuento": 0,
                "descuento_tipo": "bs",
                "metodo_pago": "efectivo",
                "pagos": [{"metodo_pago": "efectivo", "monto": 8.0, "monto_recibido": 8.0}],
                "detalles": [{
                    "producto_id": str(self.prod_a.id),
                    "presentacion_id": str(self.base_a.id),
                    "cantidad": 8,
                    "cantidad_presentacion": 8,
                    "cantidad_base": 8,
                    "factor_unidad_base_snapshot": 1,
                    "unidad_base_snapshot": "unidad",
                    "presentacion_nombre_snapshot": "Unidad",
                    "producto_codigo_snapshot": self.prod_a.codigo,
                    "costo_unitario": 0.50,
                    "precio_unitario": 1.00,
                    "subtotal": 8.0,
                }],
            },
        })
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        # La original quedó revertida con tipo correccion; la nueva venta vinculada.
        reversion6 = self._reversion(v6)
        self.assertIsNotNone(reversion6)
        self.assertEqual(reversion6.tipo, "correccion")
        nueva = self.db.query(sales_models.Venta).filter(sales_models.Venta.id == UUID(res.json()["venta_corregida_id"])).one()
        self.created["ventas"].append(nueva.id)
        self.assertEqual(nueva.venta_original_id, v6)
        self.assertEqual(reversion6.venta_corregida_id, nueva.id)
        # Stock neto: la original consumió 10, la corregida consume 8; la reversión
        # devuelve las 10 de la original -> stock_final = stock_before_corr + 2.
        self.assertEqual(self._stock(), stock_before_corr + Decimal("2.000000"))
        # No se puede anular una venta corregida directamente.
        res = self._anular(nueva.id)
        self.assertGreaterEqual(res.status_code, 400, res.text)
        self.summary["correction"] = "original revertida tipo=correccion, nueva venta_original_id vinculada, stock neto correcto, corregida no anulable directa"

        # --- Tenancy: admin B no puede operar ventas de A ---
        v7 = self._crear_venta(cantidad="10", total="10.00")
        res = self._anular(v7, headers=self.h_admin_b)
        self.assertGreaterEqual(res.status_code, 403, res.text)
        res = self.client.post(f"/sales/ventas/{v7}/corregir", headers=self.h_admin_b, json={"motivo": "x", "venta": {"sucursal_id": str(self.suc_a.id), "almacen_id": str(self.alm_a.id), "total": 1, "metodo_pago": "efectivo", "pagos": [{"metodo_pago": "efectivo", "monto": 1, "monto_recibido": 1}], "detalles": []}})
        self.assertGreaterEqual(res.status_code, 403, res.text)
        self.summary["tenancy"] = "admin B rechazado (403) sobre ventas de cuenta A"

        # --- Concurrencia: dos anulaciones simultáneas, solo una efectiva ---
        v8 = self._crear_venta(cantidad="10", total="10.00")
        resultados = []

        def try_anular():
            r = self.client.post(f"/sales/ventas/{v8}/anular", headers=self.h_admin_a, json={"motivo": "QA conc"})
            resultados.append(r.status_code)

        threads = [threading.Thread(target=try_anular) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        ok = [c for c in resultados if c == 200]
        self.assertEqual(len(ok), 1, resultados)
        self.db.expire_all()
        self.assertEqual(len(self.db.query(sales_models.VentaReversion).filter(sales_models.VentaReversion.venta_id == v8).all()), 1)
        self.summary["concurrency"] = f"2 anulaciones concurrentes -> {ok[0] if ok else 0} éxito único, 1 reversion en DB"

    def _cleanup(self):
        self.db.rollback()
        self.db.execute(text("DROP TRIGGER IF EXISTS qa7_fail_reversion_trg ON venta_reversion_lotes"))
        self.db.execute(text("DROP FUNCTION IF EXISTS qa7_fail_reversion()"))
        self.db.execute(text("DROP TRIGGER IF EXISTS qa7_fail_lote_item_trg ON lote_items"))
        self.db.execute(text("DROP FUNCTION IF EXISTS qa7_fail_lote_item()"))
        producto_ids = self.created["productos"] or ["00000000-0000-0000-0000-000000000000"]
        venta_ids = self.created["ventas"] or ["00000000-0000-0000-0000-000000000000"]
        dev_ids = self.created["devoluciones"] or ["00000000-0000-0000-0000-000000000000"]
        # Reversiones y trazabilidad de ventas del prefijo.
        self.db.execute(text("""
            DELETE FROM venta_reversion_lotes WHERE reversion_id IN (
                SELECT r.id FROM venta_reversiones r JOIN ventas v ON v.id = r.venta_id
                WHERE v.id IN :vids
            )
        """), {"vids": tuple(venta_ids)})
        self.db.execute(text("""
            DELETE FROM venta_reversiones WHERE venta_id IN :vids
        """), {"vids": tuple(venta_ids)})
        # Devoluciones de las ventas del prefijo.
        self.db.execute(text("""
            DELETE FROM devolucion_lotes WHERE devolucion_id IN (
                SELECT id FROM devoluciones WHERE venta_id IN :vids
            )
        """), {"vids": tuple(venta_ids)})
        self.db.execute(text("""
            DELETE FROM detalle_devoluciones WHERE devolucion_id IN (
                SELECT id FROM devoluciones WHERE venta_id IN :vids
            )
        """), {"vids": tuple(venta_ids)})
        self.db.execute(text("DELETE FROM devoluciones WHERE venta_id IN :vids"), {"vids": tuple(venta_ids)})
        # Detalles de ventas del prefijo.
        self.db.execute(text("DELETE FROM detalle_venta_lotes WHERE detalle_venta_id IN (SELECT id FROM detalle_ventas WHERE venta_id IN :vids)"), {"vids": tuple(venta_ids)})
        self.db.execute(text("DELETE FROM detalle_ventas WHERE venta_id IN :vids"), {"vids": tuple(venta_ids)})
        self.db.execute(text("DELETE FROM ventas WHERE id IN :vids"), {"vids": tuple(venta_ids)})
        # Compras creadas por las entradas-bulk del test.
        self.db.execute(text("DELETE FROM detalle_compras WHERE compra_id IN (SELECT id FROM compras WHERE numero_factura LIKE :p)"), {"p": f"{self.prefix}%"})
        # Liberar FKs antes de borrar lotes/movimientos.
        self.db.execute(text("UPDATE lotes SET movimiento_id = NULL WHERE almacen_id IN :aids"), {"aids": tuple(self.created["almacenes"] or [])})
        self.db.execute(text("UPDATE movimientos_stock SET lote_item_id = NULL WHERE producto_id IN :pids"), {"pids": tuple(producto_ids)})
        self.db.execute(text("DELETE FROM lote_items WHERE producto_id IN :pids"), {"pids": tuple(producto_ids)})
        self.db.execute(text("DELETE FROM compras WHERE numero_factura LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM lotes WHERE almacen_id IN :aids"), {"aids": tuple(self.created["almacenes"] or [])})
        self.db.execute(text("DELETE FROM movimientos_stock WHERE producto_id IN :pids"), {"pids": tuple(producto_ids)})
        # Sesiones / movimientos de caja de los usuarios del prefijo.
        self.db.execute(text("""
            DELETE FROM movimientos_caja WHERE sesion_caja_id IN (
                SELECT id FROM sesiones_caja WHERE usuario_id IN :uids
            )
        """), {"uids": tuple(self.created["usuarios"] or [])})
        self.db.execute(text("DELETE FROM sesiones_caja WHERE usuario_id IN :uids"), {"uids": tuple(self.created["usuarios"] or [])})
        self.db.query(inv_models.Stock).filter(inv_models.Stock.producto_id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.SucursalPresentacionPrecio).filter(inv_models.SucursalPresentacionPrecio.presentacion_id.in_(self.created["presentaciones"] or [])).delete(synchronize_session=False)
        self.db.query(inv_models.SucursalProducto).filter(inv_models.SucursalProducto.producto_id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.ProductoPresentacion).filter(inv_models.ProductoPresentacion.id.in_(self.created["presentaciones"] or [])).delete(synchronize_session=False)
        self.db.query(inv_models.Producto).filter(inv_models.Producto.id.in_(producto_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.Proveedor).filter(inv_models.Proveedor.id.in_(self.created["proveedores"] or [])).delete(synchronize_session=False)
        self.db.query(inv_models.SucursalAlmacen).filter(inv_models.SucursalAlmacen.almacen_id.in_(self.created["almacenes"] or [])).delete(synchronize_session=False)
        self.db.query(inv_models.Almacen).filter(inv_models.Almacen.id.in_(self.created["almacenes"] or [])).delete(synchronize_session=False)
        self.db.execute(text("DELETE FROM notificaciones WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.query(Usuario).filter(Usuario.id.in_(self.created["usuarios"] or [])).delete(synchronize_session=False)
        self.db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id.in_(self.created["sucursales"] or [])).delete(synchronize_session=False)
        for role_id in self.created["roles"]:
            role = self.db.query(Rol).filter_by(id=role_id).first()
            if role:
                role.permisos = []
                self.db.delete(role)
        self.db.query(CuentaAdmin).filter(CuentaAdmin.id.in_(self.created["cuentas"] or [])).delete(synchronize_session=False)
        self.db.commit()


if __name__ == "__main__":
    unittest.main()