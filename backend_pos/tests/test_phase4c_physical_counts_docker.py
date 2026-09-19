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


class HttpResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text

    def json(self):
        return json.loads(self.text) if self.text else None


class RealHttpClient:
    def __init__(self, base_url=None):
        self.base_url = (base_url or os.environ.get("TEST_API_BASE_URL", "http://127.0.0.1:8000")).rstrip("/")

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


class Phase4CPhysicalCountsAndAdjustmentsDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QA4C_{uuid4().hex[:10]}"
        self.client = RealHttpClient()
        self.summary = {}
        self.created = {k: [] for k in ["cuentas", "sucursales", "almacenes", "productos", "presentaciones", "proveedores", "usuarios", "roles"]}
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("PHASE4C_DOCKER_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

    def _perm(self, code):
        perm = self.db.query(Permiso).filter(Permiso.codigo == code).first()
        self.assertIsNotNone(perm, code)
        return perm

    def _role(self, name, perms):
        role = Rol(nombre=f"{self.prefix}_{name}", descripcion="QA Fase 4C")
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
        self.prod_pos = self._producto(self.cuenta_a.id, self.prov_a.id, "POS")
        self.prod_adj = self._producto(self.cuenta_a.id, self.prov_a.id, "ADJ")
        self.prod_roll = self._producto(self.cuenta_a.id, self.prov_a.id, "ROLL")
        self.prod_tenant_b = self._producto(self.cuenta_b.id, self.prov_b.id, "TENANTB")
        self.db.add_all([self.prod_a, self.prod_b, self.prod_pos, self.prod_adj, self.prod_roll, self.prod_tenant_b])
        self.db.flush()
        self.created["productos"].extend([self.prod_a.id, self.prod_b.id, self.prod_pos.id, self.prod_adj.id, self.prod_roll.id, self.prod_tenant_b.id])

        self.base_a, self.caja_a = self._presentaciones(self.prod_a, self.cuenta_a.id, "A")
        self.base_b, self.caja_b = self._presentaciones(self.prod_b, self.cuenta_a.id, "B")
        self.base_pos, self.caja_pos = self._presentaciones(self.prod_pos, self.cuenta_a.id, "POS")
        self.base_adj, self.caja_adj = self._presentaciones(self.prod_adj, self.cuenta_a.id, "ADJ")
        self.base_roll, self.caja_roll = self._presentaciones(self.prod_roll, self.cuenta_a.id, "ROLL")
        self.base_tenant_b, self.caja_tenant_b = self._presentaciones(self.prod_tenant_b, self.cuenta_b.id, "TB")
        self.db.add_all([self.base_a, self.caja_a, self.base_b, self.caja_b, self.base_pos, self.caja_pos, self.base_adj, self.caja_adj, self.base_roll, self.caja_roll, self.base_tenant_b, self.caja_tenant_b])
        self.db.flush()
        self.created["presentaciones"].extend([self.base_a.id, self.caja_a.id, self.base_b.id, self.caja_b.id, self.base_pos.id, self.caja_pos.id, self.base_adj.id, self.caja_adj.id, self.base_roll.id, self.caja_roll.id, self.base_tenant_b.id, self.caja_tenant_b.id])
        self.db.add_all([
            models.SucursalProducto(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, producto_id=self.prod_a.id, esta_habilitado_venta=True),
            models.SucursalProducto(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, producto_id=self.prod_b.id, esta_habilitado_venta=True),
            models.SucursalProducto(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, producto_id=self.prod_pos.id, esta_habilitado_venta=True),
            models.SucursalProducto(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, producto_id=self.prod_adj.id, esta_habilitado_venta=True),
            models.SucursalProducto(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, producto_id=self.prod_roll.id, esta_habilitado_venta=True),
            models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, presentacion_id=self.base_a.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True),
            models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, presentacion_id=self.base_b.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True),
            models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, presentacion_id=self.base_pos.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True),
            models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, presentacion_id=self.base_adj.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True),
            models.SucursalPresentacionPrecio(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, presentacion_id=self.base_roll.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True),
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

    def _set_stock(self, almacen, producto, cantidad):
        stock = self.db.query(models.Stock).filter_by(producto_id=producto.id, almacen_id=almacen.id).first()
        if stock:
            stock.cantidad = Decimal(str(cantidad))
        else:
            self.db.add(models.Stock(producto_id=producto.id, almacen_id=almacen.id, cantidad=Decimal(str(cantidad))))
        self.db.commit()

    def _crear_conteo(self, almacen, headers=None):
        res = self.client.post("/inventory/conteos", headers=headers or self.h_admin_a, json={"almacen_id": str(almacen.id)})
        self.assertEqual(res.status_code, 201, res.text)
        cid = res.json()["id"]
        res2 = self.client.post(f"/inventory/conteos/{cid}/iniciar", headers=headers or self.h_admin_a, json={"almacen_id": str(almacen.id)})
        self.assertEqual(res2.status_code, 200, res2.text)
        return res2.json()

    def _guardar_lineas(self, conteo_id, lineas, headers=None):
        return self.client.put(f"/inventory/conteos/{conteo_id}/lineas", headers=headers or self.h_admin_a, json={"lineas": lineas})

    def _completar(self, conteo_id, headers=None, motivo=None, observacion=None):
        body = {"nota": "QA 4C", "motivo": motivo, "observacion": observacion}
        return self.client.post(f"/inventory/conteos/{conteo_id}/completar", headers=headers or self.h_admin_a, json=body)

    def test_phase4c_draft_count_no_effect(self):
        self._seed_lote(self.principal_a, self.prod_a, "100", "0.30", 1)
        conteo = self._crear_conteo(self.principal_a)
        before = self._stock(self.principal_a)
        self.assertEqual(before, Decimal("100"))
        res = self._guardar_lineas(conteo["id"], [{"producto_id": str(self.prod_a.id), "cantidad_contada": "90"}])
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(self._stock(self.principal_a), Decimal("100"))
        self.assertEqual(self.db.query(models.MovimientoStock).filter(models.MovimientoStock.producto_id == self.prod_a.id).count(), 0)
        self.summary["draft_no_effect"] = "conteo en borrador/en_progreso no modifica stock ni crea movimientos"

    def test_manual_lot_is_a_traced_stock_entry(self):
        res = self.client.post("/inventory/lotes", headers=self.h_admin_a, json={
            "almacen_id": str(self.principal_a.id),
            "numero_lote": f"{self.prefix}-MANUAL",
            "nota": "Regularización documentada",
            "items": [{
                "producto_id": str(self.prod_a.id),
                "cantidad": "3.25",
                "costo_unitario": "2.50",
            }],
        })
        self.assertEqual(res.status_code, 201, res.text)
        lote = res.json()
        self.assertEqual(self._stock(self.principal_a), Decimal("3.25"))
        movimiento = self.db.query(models.MovimientoStock).filter(
            models.MovimientoStock.id == UUID(lote["movimiento_id"]),
        ).one()
        self.assertEqual(movimiento.tipo, "entrada")
        self.assertEqual(movimiento.cantidad, Decimal("3.25"))
        self.assertEqual(movimiento.ref_id, UUID(lote["id"]))

        invalido = self.client.post("/inventory/lotes", headers=self.h_admin_a, json={
            "almacen_id": str(self.principal_a.id),
            "items": [{
                "producto_id": str(self.prod_b.id),
                "cantidad": "-1",
                "costo_unitario": "2.50",
            }],
        })
        self.assertEqual(invalido.status_code, 422, invalido.text)
        self.assertEqual(self._stock(self.principal_a, self.prod_b), Decimal("0"))
        self.summary["manual_lot_entry"] = "lote manual crea stock, capa FIFO y movimiento de entrada; negativos se rechazan"

    def test_phase4c_fifo_negative(self):
        self._seed_lote(self.principal_a, self.prod_a, "20", "10", 1)
        self._seed_lote(self.principal_a, self.prod_a, "100", "12", 2)
        self.assertEqual(self._stock(self.principal_a), Decimal("120"))
        conteo = self._crear_conteo(self.principal_a)
        detalle = next(d for d in conteo["detalles"] if d["producto_id"] == str(self.prod_a.id))
        self.assertEqual(Decimal(str(detalle["stock_actual"])), Decimal("120"))
        self.assertEqual(Decimal(str(detalle["stock_lotes"])), Decimal("120"))
        self.assertEqual(Decimal(str(detalle["diferencia_stock_lotes"])), Decimal("0"))
        self.assertEqual(detalle["total_lotes"], 2)
        self.assertEqual(Decimal(str(detalle["costo_sugerido"])), Decimal("11.67"))
        self.assertEqual(detalle["costo_sugerido_origen"], "promedio ponderado de lotes")
        self.assertEqual(conteo["total_inconsistencias_lotes"], 0)
        res = self._guardar_lineas(conteo["id"], [{"producto_id": str(self.prod_a.id), "cantidad_contada": "70"}])
        self.assertEqual(res.status_code, 200, res.text)
        res2 = self._completar(conteo["id"], motivo="merma")
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a), Decimal("70"))
        capa_a = self.db.query(models.LoteItem).filter(models.LoteItem.producto_id == self.prod_a.id, models.LoteItem.costo_unitario == Decimal("10")).first()
        capa_b = self.db.query(models.LoteItem).filter(models.LoteItem.producto_id == self.prod_a.id, models.LoteItem.costo_unitario == Decimal("12")).first()
        self.assertEqual(capa_a.cantidad_restante, Decimal("0"))
        self.assertEqual(capa_b.cantidad_restante, Decimal("70"))
        trazabilidad = self.db.query(models.AjusteInventarioLote).join(models.AjusteInventarioItem).filter(models.AjusteInventarioItem.producto_id == self.prod_a.id).all()
        pares = sorted([(lt.cantidad_base, lt.costo_unitario) for lt in trazabilidad], key=lambda x: (x[0], x[1]))
        self.assertEqual(pares, [(Decimal("20"), Decimal("10")), (Decimal("30"), Decimal("12"))])
        self.summary["fifo_negative"] = "stock 120, conteo 70 => capa 20@10 y 30@12 consumidas FIFO; stock 70"
        self.summary["no_average"] = "consumo FIFO exacto por lotes, sin costo promedio"

    def test_phase4c_positive_requires_cost(self):
        self._seed_lote(self.principal_a, self.prod_pos, "100", "15", 1)
        conteo = self._crear_conteo(self.principal_a)
        res = self._guardar_lineas(conteo["id"], [{"producto_id": str(self.prod_pos.id), "cantidad_contada": "110"}])
        self.assertEqual(res.status_code, 200, res.text)
        res2 = self._completar(conteo["id"], motivo="sobrante físico")
        self.assertEqual(res2.status_code, 400, res2.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a, self.prod_pos), Decimal("100"))
        self.summary["positive_without_cost_fails"] = "sobrante sin costo explícito => 400 y stock intacto"

    def test_phase4c_positive_with_cost(self):
        self._seed_lote(self.principal_a, self.prod_pos, "100", "15", 1)
        conteo = self._crear_conteo(self.principal_a)
        res = self._guardar_lineas(conteo["id"], [{"producto_id": str(self.prod_pos.id), "cantidad_contada": "110", "costo_unitario": "15"}])
        self.assertEqual(res.status_code, 200, res.text)
        res2 = self._completar(conteo["id"], motivo="sobrante físico")
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a, self.prod_pos), Decimal("110"))
        nuevo = self.db.query(models.LoteItem).join(models.MovimientoStock, models.MovimientoStock.lote_item_id == models.LoteItem.id).filter(models.MovimientoStock.tipo == "ajuste_entrada", models.MovimientoStock.producto_id == self.prod_pos.id).first()
        self.assertIsNotNone(nuevo)
        self.assertEqual(nuevo.cantidad_original, Decimal("10"))
        self.assertEqual(nuevo.costo_unitario, Decimal("15"))
        mov = self.db.query(models.MovimientoStock).filter(models.MovimientoStock.producto_id == self.prod_pos.id, models.MovimientoStock.tipo == "ajuste_entrada").first()
        self.assertIsNotNone(mov)
        self.assertEqual(mov.cantidad, Decimal("10"))
        self.assertEqual(mov.lote_item_id, nuevo.id)
        lote_nuevo = self.db.query(models.Lote).filter(models.Lote.id == nuevo.lote_id).first()
        self.assertIsNotNone(lote_nuevo)
        self.assertEqual(lote_nuevo.numero_lote, mov.numero_operacion)
        self.assertFalse(lote_nuevo.numero_lote.startswith("AJU-AJU-"))
        self.summary["positive_with_cost"] = "sobrante 10 con costo 15 => stock 110 y capa 10@15 + movimiento ajuste_entrada"

    def test_phase4c_snapshot_revalidation(self):
        self._seed_lote(self.principal_a, self.prod_b, "100", "0.40", 1)
        conteo = self._crear_conteo(self.principal_a)
        self._set_stock(self.principal_a, self.prod_b, "90")
        res = self._guardar_lineas(conteo["id"], [{"producto_id": str(self.prod_b.id), "cantidad_contada": "95"}])
        self.assertEqual(res.status_code, 200, res.text)
        res2 = self._completar(conteo["id"], motivo="merma")
        self.assertEqual(res2.status_code, 409, res2.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a, self.prod_b), Decimal("90"))
        self.summary["snapshot_revalidation"] = "stock cambió entre conteo y confirmación => 409 y stock real intacto (90)"

    def test_phase4c_lot_inconsistency(self):
        self._seed_lote(self.principal_a, self.prod_b, "40", "0.40", 1)
        self._set_stock(self.principal_a, self.prod_b, "100")
        conteo = self._crear_conteo(self.principal_a)
        detalle = next(d for d in conteo["detalles"] if d["producto_id"] == str(self.prod_b.id))
        self.assertEqual(Decimal(str(detalle["stock_actual"])), Decimal("100"))
        self.assertEqual(Decimal(str(detalle["stock_lotes"])), Decimal("40"))
        self.assertEqual(Decimal(str(detalle["diferencia_stock_lotes"])), Decimal("60"))
        self.assertEqual(conteo["total_inconsistencias_lotes"], 1)
        res = self._guardar_lineas(conteo["id"], [{"producto_id": str(self.prod_b.id), "cantidad_contada": "50"}])
        self.assertEqual(res.status_code, 200, res.text)
        res2 = self._completar(conteo["id"], motivo="merma")
        self.assertEqual(res2.status_code, 409, res2.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a, self.prod_b), Decimal("100"))
        self.assertEqual(self.db.query(models.LoteItem).filter(models.LoteItem.producto_id == self.prod_b.id).count(), 1)
        self.summary["lot_inconsistency"] = "stock 100 pero lotes solo 40, ajuste -50 => 409, sin lote sintético"

    def test_phase4c_multiproduct_rollback(self):
        self._seed_lote(self.principal_a, self.prod_roll, "40", "0.40", 1)
        self._seed_lote(self.principal_a, self.prod_a, "100", "0.30", 2)
        self._set_stock(self.principal_a, self.prod_roll, "100")
        conteo = self._crear_conteo(self.principal_a)
        res = self._guardar_lineas(conteo["id"], [
            {"producto_id": str(self.prod_a.id), "cantidad_contada": "90"},
            {"producto_id": str(self.prod_roll.id), "cantidad_contada": "50"},
        ])
        self.assertEqual(res.status_code, 200, res.text)
        res2 = self._completar(conteo["id"], motivo="merma")
        self.assertEqual(res2.status_code, 409, res2.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a), Decimal("100"))
        self.assertEqual(self._stock(self.principal_a, self.prod_roll), Decimal("100"))
        self.summary["multiproduct_rollback"] = "item válido y item inconsistente => todo revierte, nada se aplica"

    def test_phase4c_idempotency(self):
        self._seed_lote(self.principal_a, self.prod_a, "100", "0.30", 1)
        conteo = self._crear_conteo(self.principal_a)
        res = self._guardar_lineas(conteo["id"], [{"producto_id": str(self.prod_a.id), "cantidad_contada": "80"}])
        self.assertEqual(res.status_code, 200, res.text)
        res2 = self._completar(conteo["id"], motivo="merma")
        self.assertEqual(res2.status_code, 200, res2.text)
        stock_after_first = self._stock(self.principal_a)
        res3 = self._completar(conteo["id"], motivo="merma")
        self.assertEqual(res3.status_code, 400, res3.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a), stock_after_first)
        ajustes = self.db.query(models.AjusteInventario).filter(models.AjusteInventario.conteo_id == UUID(conteo["id"])).count()
        self.assertEqual(ajustes, 1)
        self.summary["idempotency"] = "confirmar dos veces => un solo efecto y un solo ajuste"

    def test_phase4c_tenant_and_vendor(self):
        lote_b = self._seed_lote(self.principal_b, self.prod_tenant_b, "7", "3.50", 1)
        lotes_visibles = self.client.get("/inventory/lotes", headers=self.h_admin_a)
        self.assertEqual(lotes_visibles.status_code, 200, lotes_visibles.text)
        self.assertNotIn(str(lote_b.lote_id), {lote["id"] for lote in lotes_visibles.json()})
        lotes_producto_b = self.client.get(f"/inventory/productos/{self.prod_tenant_b.id}/lotes", headers=self.h_admin_a)
        self.assertEqual(lotes_producto_b.status_code, 200, lotes_producto_b.text)
        self.assertEqual(lotes_producto_b.json(), [])
        res = self.client.post("/inventory/conteos", headers=self.h_admin_a, json={"almacen_id": str(self.principal_b.id)})
        self.assertEqual(res.status_code, 403, res.text)
        res2 = self.client.post("/inventory/conteos", headers=self.h_admin_a, json={"almacen_id": str(self.principal_a.id), "incluir_sin_stock": True})
        self.assertEqual(res2.status_code, 201, res2.text)
        cid = res2.json()["id"]
        for method, path, body in [
            ("GET", f"/inventory/conteos/{cid}", None),
            ("POST", f"/inventory/conteos/{cid}/iniciar", {"almacen_id": str(self.principal_a.id)}),
            ("PUT", f"/inventory/conteos/{cid}/lineas", {"lineas": []}),
            ("POST", f"/inventory/conteos/{cid}/anular", {}),
        ]:
            denied = self.client.request(method, path, headers=self.h_admin_b, json_body=body)
            self.assertEqual(denied.status_code, 403, denied.text)
        res3 = self.client.post(f"/inventory/conteos/{cid}/iniciar", headers=self.h_admin_a, json={"almacen_id": str(self.principal_a.id), "incluir_sin_stock": True})
        self.assertEqual(res3.status_code, 200, res3.text)
        self.assertNotIn(str(self.prod_tenant_b.id), {d["producto_id"] for d in res3.json()["detalles"]})
        res4 = self.client.put(f"/inventory/conteos/{cid}/lineas", headers=self.h_admin_a, json={"lineas": [{"producto_id": str(self.prod_tenant_b.id), "cantidad_contada": "5"}]})
        self.assertEqual(res4.status_code, 400, res4.text)
        lineas_cuenta_a = [
            {"producto_id": detalle["producto_id"], "cantidad_contada": detalle["stock_sistema"]}
            for detalle in res3.json()["detalles"]
        ]
        guardado = self._guardar_lineas(cid, lineas_cuenta_a)
        self.assertEqual(guardado.status_code, 200, guardado.text)
        res5 = self._completar(cid)
        self.assertEqual(res5.status_code, 200, res5.text)
        res6 = self.client.post("/inventory/conteos", headers=self.h_vendor_a, json={"almacen_id": str(self.principal_a.id)})
        self.assertEqual(res6.status_code, 403, res6.text)
        res7 = self.client.post("/inventory/ajustes", headers=self.h_vendor_a, json={"almacen_id": str(self.principal_a.id), "motivo": "merma", "items": [{"producto_id": str(self.prod_a.id), "cantidad_base": "-5"}]})
        self.assertEqual(res7.status_code, 403, res7.text)
        self.summary["tenant_vendor"] = "admin A no accede almacén/producto de B; vendedor 403 en conteos y ajustes"

    def test_phase4c_shared_secondary_counted_once(self):
        self._seed_lote(self.casa, self.prod_a, "500", "0.30", 1)
        conteo = self._crear_conteo(self.casa)
        res = self._guardar_lineas(conteo["id"], [{"producto_id": str(self.prod_a.id), "cantidad_contada": "490"}])
        self.assertEqual(res.status_code, 200, res.text)
        res2 = self._completar(conteo["id"], motivo="merma")
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()
        stocks_casa = self.db.query(models.Stock).filter_by(almacen_id=self.casa.id, producto_id=self.prod_a.id).count()
        self.assertEqual(stocks_casa, 1)
        self.assertEqual(self._stock(self.casa), Decimal("490"))
        self.summary["shared_secondary"] = "almacén secundario (secundario) se cuenta una sola vez (500 => 490), sin stocks por cuenta"

    def test_phase4c_manual_adjustment_same_engine(self):
        self._seed_lote(self.principal_a, self.prod_adj, "20", "10", 1)
        self._seed_lote(self.principal_a, self.prod_adj, "100", "12", 2)
        self.assertEqual(self._stock(self.principal_a, self.prod_adj), Decimal("120"))
        res = self.client.post("/inventory/ajustes", headers=self.h_admin_a, json={
            "almacen_id": str(self.principal_a.id),
            "motivo": "rotura",
            "items": [{"producto_id": str(self.prod_adj.id), "cantidad_base": "-5"}],
        })
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a, self.prod_adj), Decimal("115"))
        capa_a = self.db.query(models.LoteItem).filter(models.LoteItem.producto_id == self.prod_adj.id, models.LoteItem.costo_unitario == Decimal("10")).first()
        self.assertEqual(capa_a.cantidad_restante, Decimal("15"))
        ajuste = self.db.query(models.AjusteInventario).order_by(models.AjusteInventario.creado_en.desc()).first()
        self.assertEqual(ajuste.motivo, "rotura")
        self.assertEqual(ajuste.tipo_origen, "manual")
        trazabilidad = self.db.query(models.AjusteInventarioLote).join(models.AjusteInventarioItem).filter(models.AjusteInventarioItem.producto_id == self.prod_adj.id).all()
        self.assertEqual(len(trazabilidad), 1)
        self.assertEqual(trazabilidad[0].cantidad_base, Decimal("5"))
        self.assertEqual(trazabilidad[0].costo_unitario, Decimal("10"))
        self.summary["manual_adjustment"] = "ajuste manual -5 rotura usa el mismo motor FIFO (capa 5@10 consumida)"

    def test_phase4c_manual_adjustment_motivo_otro_requires_observacion(self):
        res = self.client.post("/inventory/ajustes", headers=self.h_admin_a, json={
            "almacen_id": str(self.principal_a.id),
            "motivo": "otro",
            "items": [{"producto_id": str(self.prod_adj.id), "cantidad_base": "-5"}],
        })
        self.assertEqual(res.status_code, 400, res.text)
        self.summary["motivo_otro_requires_obs"] = "motivo 'otro' exige observación => 400"

    def test_phase4c_manual_adjustment_positive_requires_cost(self):
        res = self.client.post("/inventory/ajustes", headers=self.h_admin_a, json={
            "almacen_id": str(self.principal_a.id),
            "motivo": "sobrante físico",
            "items": [{"producto_id": str(self.prod_adj.id), "cantidad_base": "5"}],
        })
        self.assertEqual(res.status_code, 400, res.text)
        res2 = self.client.post("/inventory/ajustes", headers=self.h_admin_a, json={
            "almacen_id": str(self.principal_a.id),
            "motivo": "sobrante físico",
            "items": [{"producto_id": str(self.prod_adj.id), "cantidad_base": "5", "costo_unitario": "14"}],
        })
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()
        self.assertEqual(self._stock(self.principal_a, self.prod_adj), Decimal("5"))
        self.summary["manual_positive"] = "ajuste manual positivo exige costo; con costo crea capa y stock"

    def _cleanup(self):
        self.db.rollback()
        self.db.execute(text("DELETE FROM ajuste_inventario_lotes WHERE ajuste_detalle_id IN (SELECT id FROM ajuste_inventario_items WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p))"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM ajuste_inventario_items WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM ajustes_inventario WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM conteos_fisicos_detalle WHERE conteo_id IN (SELECT id FROM conteos_fisicos WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM conteos_fisicos WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("UPDATE movimientos_stock SET lote_item_id=NULL WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("UPDATE lotes SET movimiento_id=NULL WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM lote_items WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM lotes WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM movimientos_stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM producto_presentaciones WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM sucursal_presentacion_precios WHERE cuenta_admin_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM sucursal_productos WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM productos WHERE codigo LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM proveedores WHERE nombre LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM operaciones_secuencia WHERE numero LIKE 'AJU-%' AND operacion_id NOT IN (SELECT id FROM ajustes_inventario)"), {"p": "x"})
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
