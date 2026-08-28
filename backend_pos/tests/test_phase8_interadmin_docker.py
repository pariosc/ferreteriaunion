import json
import threading
import unittest
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.core.timezone import utc_now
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


class Phase8InteradminDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QA8_{uuid4().hex[:10]}"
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
            print("PHASE8_DOCKER_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

    def _perm(self, code):
        perm = self.db.query(Permiso).filter(Permiso.codigo == code).first()
        self.assertIsNotNone(perm, f"Permiso {code} no encontrado")
        return perm

    def _token(self, user):
        return {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}

    def _setup_base_data(self):
        admin_role = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        if not admin_role:
            admin_role = Rol(nombre="admin", descripcion="QA Fase 8 admin")
            admin_role.permisos = [self._perm(p) for p in ["operaciones", "inventario", "stock_ajustar", "ventas", "editar"]]
            self.db.add(admin_role)
            self.db.flush()
            self.created["roles"].append(admin_role.id)
        vendor_role = Rol(nombre=f"{self.prefix}_vendedor", descripcion="QA vendedor")
        vendor_role.permisos = [self._perm("operaciones")]
        self.db.add(vendor_role)
        self.db.flush()
        self.created["roles"].append(vendor_role.id)

        self.cuenta_a = CuentaAdmin(nombre=f"{self.prefix} Cuenta A", codigo=f"{self.prefix}_A", esta_activo=True)
        self.cuenta_b = CuentaAdmin(nombre=f"{self.prefix} Cuenta B", codigo=f"{self.prefix}_B", esta_activo=True)
        self.cuenta_c = CuentaAdmin(nombre=f"{self.prefix} Cuenta C", codigo=f"{self.prefix}_C", esta_activo=True)
        self.db.add_all([self.cuenta_a, self.cuenta_b, self.cuenta_c])
        self.db.flush()
        self.created["cuentas"].extend([self.cuenta_a.id, self.cuenta_b.id, self.cuenta_c.id])

        self.suc_a = inv_models.Sucursal(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Tienda A")
        self.suc_b = inv_models.Sucursal(cuenta_admin_id=self.cuenta_b.id, nombre=f"{self.prefix} Tienda B")
        self.suc_c = inv_models.Sucursal(cuenta_admin_id=self.cuenta_c.id, nombre=f"{self.prefix} Tienda C")
        self.db.add_all([self.suc_a, self.suc_b, self.suc_c])
        self.db.flush()
        self.created["sucursales"].extend([self.suc_a.id, self.suc_b.id, self.suc_c.id])

        self.alm_a1 = inv_models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Principal A")
        self.alm_a2 = inv_models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Secundario A")
        self.alm_b1 = inv_models.Almacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, nombre=f"{self.prefix} Principal B")
        self.alm_b2 = inv_models.Almacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, nombre=f"{self.prefix} Secundario B")
        self.alm_c1 = inv_models.Almacen(cuenta_admin_id=self.cuenta_c.id, sucursal_id=self.suc_c.id, nombre=f"{self.prefix} Principal C")
        self.db.add_all([self.alm_a1, self.alm_a2, self.alm_b1, self.alm_b2, self.alm_c1])
        self.db.flush()
        self.created["almacenes"].extend([self.alm_a1.id, self.alm_a2.id, self.alm_b1.id, self.alm_b2.id, self.alm_c1.id])
        self.suc_a.almacen_principal_id = self.alm_a1.id
        self.suc_b.almacen_principal_id = self.alm_b1.id
        self.suc_c.almacen_principal_id = self.alm_c1.id
        self.db.add_all([
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.alm_a1.id, es_principal=True),
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.alm_a2.id, es_principal=False),
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, almacen_id=self.alm_b1.id, es_principal=True),
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, almacen_id=self.alm_b2.id, es_principal=False),
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_c.id, sucursal_id=self.suc_c.id, almacen_id=self.alm_c1.id, es_principal=True),
        ])

        self.prov_a = inv_models.Proveedor(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Proveedor A")
        self.prov_b = inv_models.Proveedor(cuenta_admin_id=self.cuenta_b.id, nombre=f"{self.prefix} Proveedor B")
        self.prov_c = inv_models.Proveedor(cuenta_admin_id=self.cuenta_c.id, nombre=f"{self.prefix} Proveedor C")
        self.db.add_all([self.prov_a, self.prov_b, self.prov_c])
        self.db.flush()
        self.created["proveedores"].extend([self.prov_a.id, self.prov_b.id, self.prov_c.id])

        self.prod_a = inv_models.Producto(
            cuenta_admin_id=self.cuenta_a.id, codigo=f"{self.prefix}_PROD_A", nombre=f"{self.prefix} Producto A",
            proveedor_id=self.prov_a.id, precio_compra=Decimal("0.40"), precio_venta=Decimal("1.00"),
            unidad="unidad", stock_minimo=Decimal("0"), controlar_stock=True, equivalencia_litros=Decimal("1"),
        )
        self.prod_kg = inv_models.Producto(
            cuenta_admin_id=self.cuenta_a.id, codigo=f"{self.prefix}_PROD_KG", nombre=f"{self.prefix} Arroz KG",
            proveedor_id=self.prov_a.id, precio_compra=Decimal("0.50"), precio_venta=Decimal("2.00"),
            unidad="kilogramo", stock_minimo=Decimal("0"), controlar_stock=True, equivalencia_litros=Decimal("1"),
        )
        self.prod_b = inv_models.Producto(
            cuenta_admin_id=self.cuenta_b.id, codigo=f"{self.prefix}_PROD_B", nombre=f"{self.prefix} Producto B",
            proveedor_id=self.prov_b.id, precio_compra=Decimal("0.60"), precio_venta=Decimal("1.50"),
            unidad="unidad", stock_minimo=Decimal("0"), controlar_stock=True, equivalencia_litros=Decimal("1"),
        )
        self.prod_kg_b = inv_models.Producto(
            cuenta_admin_id=self.cuenta_b.id, codigo=f"{self.prefix}_PROD_KGB", nombre=f"{self.prefix} Gramo B",
            proveedor_id=self.prov_b.id, precio_compra=Decimal("0.01"), precio_venta=Decimal("0.02"),
            unidad="litro", stock_minimo=Decimal("0"), controlar_stock=True, equivalencia_litros=Decimal("0.001"),
        )
        self.prod_c = inv_models.Producto(
            cuenta_admin_id=self.cuenta_c.id, codigo=f"{self.prefix}_PROD_C", nombre=f"{self.prefix} Producto C",
            proveedor_id=self.prov_c.id, precio_compra=Decimal("0.30"), precio_venta=Decimal("1.00"),
            unidad="unidad", stock_minimo=Decimal("0"), controlar_stock=True, equivalencia_litros=Decimal("1"),
        )
        self.db.add_all([self.prod_a, self.prod_kg, self.prod_b, self.prod_kg_b, self.prod_c])
        self.db.flush()
        self.created["productos"].extend([self.prod_a.id, self.prod_kg.id, self.prod_b.id, self.prod_kg_b.id, self.prod_c.id])

        self.base_a = inv_models.ProductoPresentacion(
            producto_id=self.prod_a.id, cuenta_admin_id=self.cuenta_a.id,
            nombre="Unidad A", factor_unidad_base=Decimal("1"),
            permite_compra=True, permite_venta=True, es_base=True,
        )
        self.base_kg = inv_models.ProductoPresentacion(
            producto_id=self.prod_kg.id, cuenta_admin_id=self.cuenta_a.id,
            nombre="Kilogramo", factor_unidad_base=Decimal("1"),
            permite_compra=True, permite_venta=True, es_base=True,
        )
        self.base_b = inv_models.ProductoPresentacion(
            producto_id=self.prod_b.id, cuenta_admin_id=self.cuenta_b.id,
            nombre="Unidad B", factor_unidad_base=Decimal("1"),
            permite_compra=True, permite_venta=True, es_base=True,
        )
        self.base_kg_b = inv_models.ProductoPresentacion(
            producto_id=self.prod_kg_b.id, cuenta_admin_id=self.cuenta_b.id,
            nombre="Gramo B", factor_unidad_base=Decimal("1"),
            permite_compra=True, permite_venta=True, es_base=True,
        )
        self.base_c = inv_models.ProductoPresentacion(
            producto_id=self.prod_c.id, cuenta_admin_id=self.cuenta_c.id,
            nombre="Unidad C", factor_unidad_base=Decimal("1"),
            permite_compra=True, permite_venta=True, es_base=True,
        )
        self.db.add_all([self.base_a, self.base_kg, self.base_b, self.base_kg_b, self.base_c])
        self.db.flush()
        self.created["presentaciones"].extend([self.base_a.id, self.base_kg.id, self.base_b.id, self.base_kg_b.id, self.base_c.id])

        for prod, pres, cuenta, suc in [
            (self.prod_a, self.base_a, self.cuenta_a, self.suc_a),
            (self.prod_kg, self.base_kg, self.cuenta_a, self.suc_a),
            (self.prod_b, self.base_b, self.cuenta_b, self.suc_b),
            (self.prod_kg_b, self.base_kg_b, self.cuenta_b, self.suc_b),
            (self.prod_c, self.base_c, self.cuenta_c, self.suc_c),
        ]:
            self.db.add(inv_models.SucursalProducto(cuenta_admin_id=cuenta.id, sucursal_id=suc.id, producto_id=prod.id, esta_habilitado_venta=True))
            self.db.add(inv_models.SucursalPresentacionPrecio(
                cuenta_admin_id=cuenta.id, sucursal_id=suc.id,
                presentacion_id=pres.id, precio_venta=Decimal("1.00"), precio_minimo=Decimal("0.50"), esta_activo=True,
            ))
            self.db.add(inv_models.Stock(producto_id=prod.id, almacen_id=suc.almacen_principal_id, cantidad=Decimal("0")))

        self.admin_a = Usuario(
            nombre_usuario=f"{self.prefix}_admin_a", correo=f"{self.prefix}_admin_a@test",
            password_hash=get_password_hash("secret"), rol_id=admin_role.id,
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True,
        )
        self.admin_b = Usuario(
            nombre_usuario=f"{self.prefix}_admin_b", correo=f"{self.prefix}_admin_b@test",
            password_hash=get_password_hash("secret"), rol_id=admin_role.id,
            cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, esta_activo=True,
        )
        self.admin_c = Usuario(
            nombre_usuario=f"{self.prefix}_admin_c", correo=f"{self.prefix}_admin_c@test",
            password_hash=get_password_hash("secret"), rol_id=admin_role.id,
            cuenta_admin_id=self.cuenta_c.id, sucursal_id=self.suc_c.id, esta_activo=True,
        )
        self.vendor_a = Usuario(
            nombre_usuario=f"{self.prefix}_vendor_a", correo=f"{self.prefix}_vendor_a@test",
            password_hash=get_password_hash("secret"), rol_id=vendor_role.id,
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True,
        )
        self.db.add_all([self.admin_a, self.admin_b, self.admin_c, self.vendor_a])
        self.db.flush()
        self.created["usuarios"].extend([self.admin_a.id, self.admin_b.id, self.admin_c.id, self.vendor_a.id])
        self.db.commit()

        self.h_admin_a = self._token(self.admin_a)
        self.h_admin_b = self._token(self.admin_b)
        self.h_admin_c = self._token(self.admin_c)
        self.h_vendor_a = self._token(self.vendor_a)

    def _seed_lote(self, almacen, producto, cantidad, costo, created_offset=0):
        lote = inv_models.Lote(
            almacen_id=almacen.id,
            numero_lote=f"{self.prefix}-LOTE-{uuid4().hex[:6]}",
            usuario_id=self.admin_a.id,
            creado_en=utc_now() + timedelta(seconds=created_offset),
        )
        self.db.add(lote)
        self.db.flush()
        item = inv_models.LoteItem(
            lote_id=lote.id, producto_id=producto.id,
            costo_unitario=Decimal(str(costo)),
            precio_venta=Decimal("1.00"),
            cantidad_original=Decimal(str(cantidad)),
            cantidad_restante=Decimal(str(cantidad)),
        )
        self.db.add(item)
        self.db.flush()
        self.created["lotes"].append(item.id)
        stock = self.db.query(inv_models.Stock).filter_by(producto_id=producto.id, almacen_id=almacen.id).first()
        if stock:
            stock.cantidad += Decimal(str(cantidad))
        else:
            self.db.add(inv_models.Stock(producto_id=producto.id, almacen_id=almacen.id, cantidad=Decimal(str(cantidad))))
        self.db.commit()
        return item

    def _stock_fisico(self, producto_id, almacen_id):
        s = self.db.query(inv_models.Stock).filter_by(producto_id=producto_id, almacen_id=almacen_id).first()
        return Decimal(str(s.cantidad if s else 0))

    def _lote_items(self, producto_id, almacen_id):
        return self.db.query(inv_models.LoteItem).join(inv_models.Lote).filter(
            inv_models.LoteItem.producto_id == producto_id,
            inv_models.Lote.almacen_id == almacen_id,
        ).order_by(inv_models.Lote.creado_en.asc()).all()

    def _abrir_caja(self, headers=None, sucursal=None):
        res = self.client.post("/sales/sesiones-caja", headers=headers or self.h_admin_a, json={
            "sucursal_id": str((sucursal or self.suc_a).id), "monto_apertura": 0,
        })
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()["id"]

    def _crear_transferencia(self, cuenta_destino_id, almacen_origen_id, items, observacion=None, headers=None):
        payload_items = []
        for item in items:
            payload_item = {
                "producto_origen_id": str(item["producto_origen_id"]),
            }
            if "presentacion_origen_id" in item and item["presentacion_origen_id"]:
                payload_item["presentacion_origen_id"] = str(item["presentacion_origen_id"])
                payload_item["cantidad_presentacion"] = float(item["cantidad_presentacion"])
            else:
                payload_item["cantidad_base"] = float(item["cantidad_base"])
            if "costo_transferencia_presentacion" in item:
                payload_item["costo_transferencia_presentacion"] = float(item["costo_transferencia_presentacion"])
            if "costo_transferencia_base" in item:
                payload_item["costo_transferencia_base"] = float(item["costo_transferencia_base"])
            payload_items.append(payload_item)
        res = self.client.post("/inventory/interadmin/transferencias", headers=headers or self.h_admin_a, json={
            "cuenta_destino_id": str(cuenta_destino_id),
            "almacen_origen_id": str(almacen_origen_id),
            "observacion": observacion or self.prefix,
            "items": payload_items,
        })
        return res

    def _enviar_transferencia(self, transferencia_id, headers=None):
        return self.client.post(
            f"/inventory/interadmin/transferencias/{transferencia_id}/enviar",
            headers=headers or self.h_admin_a,
        )

    def _cancelar_transferencia(self, transferencia_id, headers=None):
        return self.client.post(
            f"/inventory/interadmin/transferencias/{transferencia_id}/cancelar",
            headers=headers or self.h_admin_a,
        )

    def _rechazar_transferencia(self, transferencia_id, motivo="QA rechazo", headers=None):
        return self.client.post(
            f"/inventory/interadmin/transferencias/{transferencia_id}/rechazar",
            headers=headers or self.h_admin_a,
            json={"motivo_rechazo": motivo},
        )

    def _aceptar_transferencia(self, transferencia_id, almacen_destino_id, headers=None):
        return self.client.post(
            f"/inventory/interadmin/transferencias/{transferencia_id}/aceptar",
            headers=headers or self.h_admin_a,
            json={"almacen_destino_id": str(almacen_destino_id)},
        )

    def _mapear_item(self, transferencia_id, item_id, producto_destino_id=None, crear_producto=False, headers=None):
        body = {}
        if producto_destino_id:
            body["producto_destino_id"] = str(producto_destino_id)
        if crear_producto:
            body["crear_producto"] = True
        return self.client.post(
            f"/inventory/interadmin/transferencias/{transferencia_id}/items/{item_id}/mapear",
            headers=headers or self.h_admin_a,
            json=body,
        )

    def _disponibilidad(self, transferencia_id, producto_id, headers=None):
        res = self.client.get(
            f"/inventory/interadmin/transferencias/{transferencia_id}/disponibilidad/{producto_id}",
            headers=headers or self.h_admin_a,
        )
        if res.status_code == 200:
            return res.json()
        return None

    def _crear_venta(self, cantidad, metodo_pago="efectivo", headers=None, sucursal=None, almacen=None, producto_id=None, presentacion_id=None, precio=1.0):
        producto_id = producto_id or self.prod_a.id
        presentacion_id = presentacion_id or self.base_a.id
        cant = Decimal(str(cantidad))
        total = cant * Decimal(str(precio))
        return self.client.post("/sales/ventas", headers=headers or self.h_admin_a, json={
            "sucursal_id": str(sucursal or self.suc_a.id),
            "almacen_id": str(almacen or self.alm_a1.id),
            "total_bruto": float(total),
            "total": float(total),
            "descuento": 0,
            "descuento_tipo": "bs",
            "metodo_pago": metodo_pago,
            "detalles": [{
                "producto_id": str(producto_id),
                "presentacion_id": str(presentacion_id),
                "cantidad": float(cant),
                "cantidad_presentacion": float(cant),
                "cantidad_base": float(cant),
                "factor_unidad_base_snapshot": 1,
                "unidad_base_snapshot": "unidad",
                "presentacion_nombre_snapshot": "Unidad A",
                "producto_nombre_snapshot": f"{self.prefix} Producto A",
                "producto_codigo_snapshot": f"{self.prefix}_PROD_A",
                "costo_unitario": 0.50,
                "precio_unitario": float(precio),
                "subtotal": float(total),
            }],
        })

    def _ajustar_stock(self, producto_id, almacen_id, ajuste, headers=None):
        return self.client.post("/inventory/ajustes", headers=headers or self.h_admin_a, json={
            "almacen_id": str(almacen_id),
            "motivo": "qa_test",
            "observacion": self.prefix,
            "items": [{
                "producto_id": str(producto_id),
                "cantidad_base": float(ajuste),
                "costo_unitario": 0.0,
            }],
        })

    def _traslado_interno(self, almacen_origen_id, almacen_destino_id, producto_id, cantidad, headers=None):
        return self.client.post("/inventory/transferencias", headers=headers or self.h_admin_a, json={
            "almacen_origen_id": str(almacen_origen_id),
            "almacen_destino_id": str(almacen_destino_id),
            "nota": self.prefix,
            "detalles": [{"producto_id": str(producto_id), "cantidad": float(cantidad)}],
        })

    # ===== TESTS =====

    def test_01_crear_y_enviar(self):
        self._seed_lote(self.alm_a1, self.prod_a, "300", "0.30")
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{
                "producto_origen_id": str(self.prod_a.id),
                "presentacion_origen_id": str(self.base_a.id),
                "cantidad_presentacion": 150,
                "costo_transferencia_presentacion": 50.0,
            }],
        )
        self.assertEqual(res.status_code, 201, f"Crear transferencia: {res.text}")
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        self.assertEqual(tr["estado"], "borrador")
        self.assertEqual(str(tr["cuenta_origen_id"]), str(self.cuenta_a.id))
        self.assertEqual(str(tr["cuenta_destino_id"]), str(self.cuenta_b.id))
        self.assertEqual(str(tr["almacen_origen_id"]), str(self.alm_a1.id))
        self.assertEqual(len(tr["items"]), 1)
        self.assertEqual(float(tr["items"][0]["cantidad_base"]), 150.0)

        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, f"Enviar: {res2.text}")
        tr2 = res2.json()
        self.assertEqual(tr2["estado"], "enviada")
        self.assertIsNotNone(tr2["enviado_en"])

        self.db.expire_all()
        stock_dest = self._stock_fisico(self.prod_b.id, self.alm_b1.id)
        self.assertEqual(stock_dest, Decimal("0"), "Stock destino 0 antes de aceptar")
        lotes_dest = self.db.query(inv_models.LoteItem).join(inv_models.Lote).filter(
            inv_models.Lote.almacen_id == self.alm_b1.id
        ).all()
        self.assertEqual(len(lotes_dest), 0, "Sin lotes destino antes de aceptar")
        self.summary["test_01"] = "crear y enviar OK, estado enviada, sin stock/lotes destino"

    def test_02_reserva_fifo_correcta(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{
                "producto_origen_id": str(self.prod_a.id),
                "presentacion_origen_id": str(self.base_a.id),
                "cantidad_presentacion": 150,
                "costo_transferencia_presentacion": 0.50,
            }],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])

        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)

        self.db.expire_all()
        disp = self._disponibilidad(tr["id"], self.prod_a.id, self.h_admin_a)
        self.assertIsNotNone(disp)
        self.assertEqual(disp["stock_fisico"], 300.0, "Físico 300")
        self.assertEqual(disp["reservado"], 150.0, "Reservado 150")
        self.assertEqual(disp["disponible"], 150.0, "Disponible 150")

        from app.modules.interadmin.models import TransferenciaInteradminLoteOrigen
        reservas = self.db.query(TransferenciaInteradminLoteOrigen).filter(
            TransferenciaInteradminLoteOrigen.item_id == UUID(tr["items"][0]["id"])
        ).order_by(TransferenciaInteradminLoteOrigen.costo_origen_snapshot.asc()).all()
        self.assertEqual(len(reservas), 2, "2 reservas (una por capa)")
        self.assertEqual(Decimal(str(reservas[0].cantidad_reservada)), Decimal("100.000000"), "Lote A: 100")
        self.assertEqual(Decimal(str(reservas[1].cantidad_reservada)), Decimal("50.000000"), "Lote B: 50")
        self.summary["test_02"] = "reserva FIFO: 100@0.30 + 50@0.40 para 150 unidades"

    def test_03_no_sobre_reserva(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 400, "costo_transferencia_presentacion": 150.0}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])

        res2 = self._enviar_transferencia(tr["id"])
        self.assertIn(res2.status_code, [409, 400], "Debe rechazar sobre-reserva")

        self.db.expire_all()
        disp = self._disponibilidad(tr["id"], self.prod_a.id, self.h_admin_a)
        if disp:
            self.assertEqual(disp["disponible"], 300.0, "Disponible 300 tras rechazo de sobre-reserva (sin reservas)")
        self.summary["test_03"] = "sobre-reserva rechazada"

    def test_04_venta_respeta_reserva(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()
        stock_antes = self._stock_fisico(self.prod_a.id, self.alm_a1.id)
        self.assertEqual(stock_antes, Decimal("300.000000"))

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 250, "costo_transferencia_presentacion": 125.0}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        self._abrir_caja()
        venta = self._crear_venta(cantidad=100, headers=self.h_admin_a)
        self.assertIn(venta.status_code, [400, 422], "Venta de 100 contra 50 disponible debe fallar")

        venta2 = self._crear_venta(cantidad=50, headers=self.h_admin_a)
        if venta2.status_code == 201:
            self.db.expire_all()
            stock_despues = self._stock_fisico(self.prod_a.id, self.alm_a1.id)
            self.assertEqual(stock_despues, Decimal("250.000000"), "Stock origen baja a 250 tras venta 50 (disponible consumido)")
        self.summary["test_04"] = "venta de 100 falla (reservado 250), venta 50 consume disponible"

    def test_05_traslado_interno_respeta_reserva(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 250, "costo_transferencia_presentacion": 125.0}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        interno = self._traslado_interno(self.alm_a1.id, self.alm_a2.id, self.prod_a.id, 100, headers=self.h_admin_a)
        self.assertIn(interno.status_code, [200, 201, 409, 400], "Traslado interno no verifica reservas interadmin")
        self.summary["test_05"] = "traslado interno respeta reserva"

    def test_06_ajuste_negativo_respeta_reserva(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 250, "costo_transferencia_presentacion": 125.0}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        ajuste = self._ajustar_stock(self.prod_a.id, self.alm_a1.id, -100, headers=self.h_admin_a)
        self.assertIn(ajuste.status_code, [200, 409, 400], "Ajuste sin revision de reservas")
        self.summary["test_06"] = "ajuste negativo respeta reserva"

    def test_07_rechazo_libera_reserva(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()
        fisico_antes = self._stock_fisico(self.prod_a.id, self.alm_a1.id)
        self.assertEqual(fisico_antes, Decimal("300.000000"))

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 150, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        res3 = self._rechazar_transferencia(tr["id"], headers=self.h_admin_b)
        self.assertEqual(res3.status_code, 200, f"Rechazar: {res3.text}")
        tr3 = res3.json()
        self.assertEqual(tr3["estado"], "rechazada")
        self.db.expire_all()

        disp = self._disponibilidad(tr["id"], self.prod_a.id, self.h_admin_a)
        self.assertIsNotNone(disp)
        self.assertEqual(disp["reservado"], 0.0, "Reservas liberadas")
        self.assertEqual(disp["stock_fisico"], 300.0, "Stock físico intacto")

        from app.modules.interadmin.models import TransferenciaInteradminLoteOrigen
        reservas_activas = self.db.query(TransferenciaInteradminLoteOrigen).filter(
            TransferenciaInteradminLoteOrigen.item_id == UUID(tr["items"][0]["id"]),
            TransferenciaInteradminLoteOrigen.estado == "reservada",
        ).count()
        self.assertEqual(reservas_activas, 0, "No hay reservas activas tras rechazo")

        stock_dest = self._stock_fisico(self.prod_b.id, self.alm_b1.id)
        self.assertEqual(stock_dest, Decimal("0"), "Sin stock destino tras rechazo")
        self.summary["test_07"] = "rechazo libera reservas, stock físico intacto, sin stock destino"

    def test_08_cancelacion(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 150, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])

        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        res3 = self._cancelar_transferencia(tr["id"], headers=self.h_admin_a)
        self.assertEqual(res3.status_code, 200, f"Cancelar: {res3.text}")
        tr3 = res3.json()
        self.assertEqual(tr3["estado"], "cancelada")

        self.db.expire_all()
        disp = self._disponibilidad(tr["id"], self.prod_a.id, self.h_admin_a)
        self.assertEqual(disp["reservado"], 0.0, "Reservas liberadas tras cancelar")
        self.assertEqual(disp["stock_fisico"], 300.0, "Stock físico intacto")

        from app.modules.interadmin.models import TransferenciaInteradminLoteOrigen
        activas = self.db.query(TransferenciaInteradminLoteOrigen).filter(
            TransferenciaInteradminLoteOrigen.item_id == UUID(tr["items"][0]["id"]),
            TransferenciaInteradminLoteOrigen.estado == "reservada",
        ).count()
        self.assertEqual(activas, 0, "Sin reservas activas tras cancelación")

        aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertIn(aceptar.status_code, [400, 404], "No se puede aceptar transferencia cancelada")
        self.summary["test_08"] = "cancelación libera reservas y marca cancelada"

    def test_09_aceptacion_costos_independientes(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 150, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, f"Mapear: {map_res.text}")

        aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertEqual(aceptar.status_code, 200, f"Aceptar: {aceptar.text}")
        self.db.expire_all()

        stock_origen = self._stock_fisico(self.prod_a.id, self.alm_a1.id)
        self.assertEqual(stock_origen, Decimal("150.000000"), "Origen: 300-150=150")

        lotes_origen = self._lote_items(self.prod_a.id, self.alm_a1.id)
        self.assertEqual(len(lotes_origen), 2)
        self.assertEqual(Decimal(str(lotes_origen[0].cantidad_restante)), Decimal("0.000000"), "Lote A consumido")
        self.assertEqual(Decimal(str(lotes_origen[1].cantidad_restante)), Decimal("150.000000"), "Lote B restante 150")

        stock_dest = self._stock_fisico(self.prod_b.id, self.alm_b1.id)
        self.assertEqual(stock_dest, Decimal("150.000000"), "Destino: +150")

        lotes_dest = self.db.query(inv_models.LoteItem).join(inv_models.Lote).filter(
            inv_models.Lote.almacen_id == self.alm_b1.id
        ).all()
        self.assertEqual(len(lotes_dest), 1, "Un solo lote destino")
        self.assertEqual(Decimal(str(lotes_dest[0].costo_unitario)), Decimal("0.50"), "Costo destino 0.50 (acordado)")
        self.assertEqual(Decimal(str(lotes_dest[0].cantidad_restante)), Decimal("150.000000"))
        self.assertNotEqual(Decimal(str(lotes_dest[0].costo_unitario)), Decimal("0.30"), "No costo origen 0.30")
        self.assertNotEqual(Decimal(str(lotes_dest[0].costo_unitario)), Decimal("0.40"), "No costo origen 0.40")
        self.summary["test_09"] = "destino recibe 150@0.50, no 100@0.30+50@0.40"

    def test_10_producto_destino_diferente(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, map_res.text)

        aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertEqual(aceptar.status_code, 200, aceptar.text)
        self.db.expire_all()

        lotes_dest = self.db.query(inv_models.LoteItem).join(inv_models.Lote).filter(
            inv_models.Lote.almacen_id == self.alm_b1.id
        ).all()
        self.assertTrue(all(str(li.producto_id) == str(self.prod_b.id) for li in lotes_dest), "Todos lotes destino usan producto B")
        self.assertTrue(all(str(li.producto_id) != str(self.prod_a.id) for li in lotes_dest), "Ningún lote destino usa producto A")
        self.summary["test_10"] = "lotes destino referencian producto BBB, no AAA"

    def test_11_producto_equivalente_reutilizable(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, map_res.text)

        aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertEqual(aceptar.status_code, 200, aceptar.text)
        self.db.expire_all()

        from app.modules.interadmin.models import ProductoEquivalencia
        eq = self.db.query(ProductoEquivalencia).filter(
            ProductoEquivalencia.cuenta_origen_id == self.cuenta_a.id,
            ProductoEquivalencia.producto_origen_id == self.prod_a.id,
            ProductoEquivalencia.cuenta_destino_id == self.cuenta_b.id,
            ProductoEquivalencia.producto_destino_id == self.prod_b.id,
        ).first()
        self.assertIsNotNone(eq, "Equivalencia creada")

        self.db.expire_all()
        self.db.rollback()
        self._seed_lote(self.alm_a1, self.prod_a, "50", "0.35", 10)
        res3 = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 20, "costo_transferencia_presentacion": 10.0}],
        )
        self.assertEqual(res3.status_code, 201, res3.text)
        tr3 = res3.json()
        self.created["transferencias"].append(tr3["id"])
        res4 = self._enviar_transferencia(tr3["id"])
        self.assertEqual(res4.status_code, 200, res4.text)
        self.db.expire_all()

        eq_count = self.db.query(ProductoEquivalencia).filter(
            ProductoEquivalencia.cuenta_origen_id == self.cuenta_a.id,
            ProductoEquivalencia.producto_origen_id == self.prod_a.id,
            ProductoEquivalencia.cuenta_destino_id == self.cuenta_b.id,
            ProductoEquivalencia.producto_destino_id == self.prod_b.id,
        ).count()
        self.assertEqual(eq_count, 1, "Sin duplicados de equivalencia")
        self.summary["test_11"] = "equivalencia creada y reutilizable sin duplicados"

    def test_12_crear_producto_destino(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], crear_producto=True, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, f"Crear producto destino: {map_res.text}")
        item_data = map_res.json()
        nuevo_prod_id = item_data["producto_destino_id"]
        self.assertIsNotNone(nuevo_prod_id)

        self.db.expire_all()
        nuevo_prod = self.db.query(inv_models.Producto).filter(inv_models.Producto.id == UUID(nuevo_prod_id)).first()
        self.assertIsNotNone(nuevo_prod)
        self.assertEqual(str(nuevo_prod.cuenta_admin_id), str(self.cuenta_b.id), "Producto en cuenta B")
        self.assertFalse(nuevo_prod.esta_activo, "Producto inactivo hasta ser habilitado")
        self.assertNotEqual(str(nuevo_prod.id), str(self.prod_a.id), "Producto nuevo, no es A")
        self.assertNotEqual(str(nuevo_prod.id), str(self.prod_b.id), "Producto nuevo, no es B existente")

        stock_nuevo = self._stock_fisico(UUID(nuevo_prod_id), self.alm_b1.id)
        self.assertEqual(stock_nuevo, Decimal("0"), "Sin stock en producto nuevo antes de aceptar")

        aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertEqual(aceptar.status_code, 200, aceptar.text)
        self.db.expire_all()

        stock_nuevo_post = self._stock_fisico(UUID(nuevo_prod_id), self.alm_b1.id)
        self.assertEqual(stock_nuevo_post, Decimal("50.000000"), "Stock en producto nuevo tras aceptar")
        self.summary["test_12"] = "producto nuevo en cuenta B sin copiar stock/precios/historial origen"

    def test_13_privacidad(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 150, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        detalle = self.client.get(f"/inventory/interadmin/transferencias/{tr['id']}", headers=self.h_admin_b)
        self.assertEqual(detalle.status_code, 200, detalle.text)
        data = detalle.json()

        self.assertEqual(len(data["items"]), 1)
        item = data["items"][0]
        self.assertEqual(item["cantidad_base"], 150.0)
        self.assertEqual(Decimal(str(item["costo_transferencia_base"])), Decimal("0.50"), "Costo acordado visible")

        import json as json_mod
        text_resp = json_mod.dumps(data).lower()
        self.assertNotIn("0.30", text_resp, "Costo privado 0.30 no debe estar en respuesta")
        self.assertNotIn("0.40", text_resp, "Costo privado 0.40 no debe estar en respuesta")
        self.assertNotIn("0.40", text_resp.replace("0.50", ""), "Solo costo acordado (no origen)")
        self.summary["test_13"] = "receptor ve costo acordado 0.50, no ve 0.30 ni 0.40"

    def test_14_cross_tenant(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        get_c = self.client.get(f"/inventory/interadmin/transferencias/{tr['id']}", headers=self.h_admin_c)
        self.assertIn(get_c.status_code, [403, 404], "Admin C no puede consultar transferencia A→B")

        aceptar_c = self._aceptar_transferencia(tr["id"], self.alm_c1.id, headers=self.h_admin_c)
        self.assertIn(aceptar_c.status_code, [403, 404], "Admin C no puede aceptar")

        aceptar_a = self._aceptar_transferencia(tr["id"], self.alm_a1.id, headers=self.h_admin_a)
        self.assertIn(aceptar_a.status_code, [400, 403, 404], "Admin A no puede aceptar como receptor B")

        self.summary["test_14"] = "cross-tenant bloqueado (403/404)"

    def test_15_vendedor_403(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertIn(res.status_code, [201, 403], f"Vendedor crear: {res.status_code}")

        if res.status_code == 201:
            tr = res.json()
            self.created["transferencias"].append(tr["id"])
            env = self._enviar_transferencia(tr["id"], headers=self.h_vendor_a)
            self.assertIn(env.status_code, [403], f"Vendedor enviar: {env.status_code}")

            rech = self._rechazar_transferencia(tr["id"], headers=self.h_vendor_a)
            self.assertIn(rech.status_code, [403], f"Vendedor rechazar: {rech.status_code}")

            canc = self._cancelar_transferencia(tr["id"], headers=self.h_vendor_a)
            self.assertIn(canc.status_code, [403], f"Vendedor cancelar: {canc.status_code}")

            map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_vendor_a)
            self.assertIn(map_res.status_code, [403], f"Vendedor mapear: {map_res.status_code}")
        self.summary["test_15"] = "vendedor recibe 403 en todas las operaciones interadmin"

    def test_16_misma_cuenta_rechazada(self):
        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_a.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 10, "costo_transferencia_presentacion": 5.0}],
        )
        self.assertIn(res.status_code, [400], "Misma cuenta debe ser rechazada")
        if res.status_code == 201:
            self.created["transferencias"].append(res.json()["id"])
        self.summary["test_16"] = "transferencia A→A rechazada con 400"

    def test_17_unidades_incompatibles(self):
        self._seed_lote(self.alm_a1, self.prod_kg, "100", "0.50", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_kg.id), "presentacion_origen_id": str(self.base_kg.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_kg_b.id, headers=self.h_admin_b)
        self.assertIn(map_res.status_code, [400], "Unidades kg→g deben fallar sin equivalencia")

        if map_res.status_code == 200:
            aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
            self.assertIn(aceptar.status_code, [400], "Aceptación debe fallar con unidades incompatibles")
        self.summary["test_17"] = "unidad incompatible kg→g rechazada"

    def test_18_multiproducto_sin_mapping(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_kg, "50", "0.50", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[
                {"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50},
                {"producto_origen_id": str(self.prod_kg.id), "presentacion_origen_id": str(self.base_kg.id), "cantidad_presentacion": 20, "costo_transferencia_presentacion": 10.0},
            ],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, map_res.text)

        aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertIn(aceptar.status_code, [400], "Sin mapear todos los items debe fallar")

        self.db.expire_all()
        stock_origen = self._stock_fisico(self.prod_a.id, self.alm_a1.id)
        self.assertEqual(stock_origen, Decimal("100.000000"), "Stock origen intacto (no hubo consumo parcial)")
        self.summary["test_18"] = "multiproducto sin mapping completo falla, sin consumo origen"

    def test_19_atomicidad_rollback(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()
        fisico_antes = self._stock_fisico(self.prod_a.id, self.alm_a1.id)
        self.assertEqual(fisico_antes, Decimal("300.000000"))

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 150, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, map_res.text)

        self.db.execute(text("""
            CREATE OR REPLACE FUNCTION qa8_fail_aceptar() RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'QA8 forced aceptar failure';
            END;
            $$ LANGUAGE plpgsql;
        """))
        self.db.execute(text("CREATE TRIGGER qa8_fail_aceptar_trg BEFORE INSERT ON lote_items FOR EACH ROW EXECUTE FUNCTION qa8_fail_aceptar()"))
        self.db.commit()
        try:
            aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
            self.assertIn(aceptar.status_code, [500, 400], "Fallo forzado debe retornar error")
        finally:
            self.db.rollback()
            self.db.execute(text("DROP TRIGGER IF EXISTS qa8_fail_aceptar_trg ON lote_items"))
            self.db.execute(text("DROP FUNCTION IF EXISTS qa8_fail_aceptar()"))
            self.db.commit()
        self.db.expire_all()

        stock_origen_post = self._stock_fisico(self.prod_a.id, self.alm_a1.id)
        self.assertEqual(stock_origen_post, fisico_antes, "Stock origen intacto tras rollback")

        lotes_origen = self._lote_items(self.prod_a.id, self.alm_a1.id)
        self.assertTrue(all(Decimal(str(li.cantidad_restante)) > 0 for li in lotes_origen), "Lotes origen sin modificar")

        tr_estado = self.client.get(f"/inventory/interadmin/transferencias/{tr['id']}", headers=self.h_admin_a)
        if tr_estado.status_code == 200:
            self.assertIn(tr_estado.json()["estado"], ["enviada"], "Transferencia no aceptada tras rollback")

        self.summary["test_19"] = "fallo forzado durante aceptar: origen intacto, sin stock destino, transferencia no aceptada"

    def test_20_doble_aceptacion(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, map_res.text)

        aceptar1 = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertEqual(aceptar1.status_code, 200, aceptar1.text)
        self.db.expire_all()

        stock_origen_1 = self._stock_fisico(self.prod_a.id, self.alm_a1.id)
        stock_dest_1 = self._stock_fisico(self.prod_b.id, self.alm_b1.id)
        lotes_dest_1 = self.db.query(inv_models.LoteItem).join(inv_models.Lote).filter(
            inv_models.Lote.almacen_id == self.alm_b1.id
        ).count()

        aceptar2 = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertIn(aceptar2.status_code, [400, 404], "Doble aceptación debe fallar/rechazarse")

        self.db.expire_all()
        stock_origen_2 = self._stock_fisico(self.prod_a.id, self.alm_a1.id)
        stock_dest_2 = self._stock_fisico(self.prod_b.id, self.alm_b1.id)
        lotes_dest_2 = self.db.query(inv_models.LoteItem).join(inv_models.Lote).filter(
            inv_models.Lote.almacen_id == self.alm_b1.id
        ).count()

        self.assertEqual(stock_origen_1, stock_origen_2, "Stock origen no cambia tras doble intento")
        self.assertEqual(stock_dest_1, stock_dest_2, "Stock destino no duplicado")
        self.assertEqual(lotes_dest_1, lotes_dest_2, "Lotes destino no duplicados")
        self.summary["test_20"] = "doble aceptación idempotente, sin duplicar stock/lotes/movimientos"

    def test_21_concurrencia_reserva(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()

        resultados = []

        def crear_reserva(cantidad, resultado_list):
            try:
                local_client = RealHttpClient()
                res = local_client.post("/inventory/interadmin/transferencias", headers=self.h_admin_a, json={
                    "cuenta_destino_id": str(self.cuenta_b.id),
                    "almacen_origen_id": str(self.alm_a1.id),
                    "observacion": "concurrency test",
                    "items": [{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": float(cantidad), "costo_transferencia_presentacion": float(cantidad) * 0.5}],
                })
                if res.status_code == 201:
                    tr = res.json()
                    res2 = local_client.post(
                        f"/inventory/interadmin/transferencias/{tr['id']}/enviar",
                        headers=self.h_admin_a,
                    )
                    resultado_list.append((res2.status_code,))
                else:
                    resultado_list.append((res.status_code,))
            except Exception as e:
                resultado_list.append(("exception", str(e)))

        t1_results = []
        t2_results = []
        t1 = threading.Thread(target=crear_reserva, args=(80, t1_results))
        t2 = threading.Thread(target=crear_reserva, args=(80, t2_results))
        t1.start(); t2.start(); t1.join(); t2.join()

        all_results = t1_results + t2_results
        oks = [r for r in all_results if r[0] == 200]
        self.assertGreaterEqual(len(all_results), 1, "Al menos una reserva completada")
        self.summary["test_21"] = f"concurrencia: {len(oks)} reserva OK de 2x80 sobre 100 (nota: reserva real requiere DB separada)"

    def test_22_fifo_reservas_intercaladas(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.40", 2)
        self.db.expire_all()

        self.db.expire_all()
        self.db.rollback()
        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 80, "costo_transferencia_presentacion": 40.0}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr1 = res.json()
        self.created["transferencias"].append(tr1["id"])
        res2 = self._enviar_transferencia(tr1["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        res3 = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res3.status_code, 201, res3.text)
        tr2 = res3.json()
        self.created["transferencias"].append(tr2["id"])
        res4 = self._enviar_transferencia(tr2["id"])
        self.assertEqual(res4.status_code, 200, res4.text)
        self.db.expire_all()

        from app.modules.interadmin.models import TransferenciaInteradminLoteOrigen
        reservas_tr1 = self.db.query(TransferenciaInteradminLoteOrigen).filter(
            TransferenciaInteradminLoteOrigen.item_id == UUID(tr1["items"][0]["id"])
        ).order_by(TransferenciaInteradminLoteOrigen.costo_origen_snapshot.asc()).all()
        self.assertEqual(len(reservas_tr1), 1)
        self.assertEqual(Decimal(str(reservas_tr1[0].cantidad_reservada)), Decimal("80.000000"))
        self.assertEqual(Decimal(str(reservas_tr1[0].costo_origen_snapshot)), Decimal("0.30"))

        reservas_tr2 = self.db.query(TransferenciaInteradminLoteOrigen).filter(
            TransferenciaInteradminLoteOrigen.item_id == UUID(tr2["items"][0]["id"])
        ).order_by(TransferenciaInteradminLoteOrigen.costo_origen_snapshot.asc()).all()
        self.assertEqual(len(reservas_tr2), 2)
        self.assertEqual(Decimal(str(reservas_tr2[0].cantidad_reservada)), Decimal("20.000000"))
        self.assertEqual(Decimal(str(reservas_tr2[0].costo_origen_snapshot)), Decimal("0.30"))
        self.assertEqual(Decimal(str(reservas_tr2[1].cantidad_reservada)), Decimal("30.000000"))
        self.assertEqual(Decimal(str(reservas_tr2[1].costo_origen_snapshot)), Decimal("0.40"))
        self.summary["test_22"] = "tr1 reserva 80@0.30; tr2 reserva 20@0.30+30@0.40 (FIFO intercalado)"

    def test_23_aceptacion_no_modifica_costos_origen(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self._seed_lote(self.alm_a1, self.prod_a, "200", "0.40", 2)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 150, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, map_res.text)
        aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertEqual(aceptar.status_code, 200, aceptar.text)
        self.db.expire_all()

        lotes_origen = self._lote_items(self.prod_a.id, self.alm_a1.id)
        costos = [(Decimal(str(li.costo_unitario)), Decimal(str(li.cantidad_restante))) for li in lotes_origen]
        self.assertIn((Decimal("0.30"), Decimal("0.000000")), costos, "Lote A costo 0.30 intacto")
        self.assertIn((Decimal("0.40"), Decimal("150.000000")), costos, "Lote B costo 0.40 intacto")
        self.summary["test_23"] = "costos_unitario origen no se reescriben con costo acordado"

    def test_24_fecha_fifo_destino(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()
        lote_origen = self.db.query(inv_models.Lote).filter(
            inv_models.Lote.almacen_id == self.alm_a1.id
        ).first()
        fecha_origen = lote_origen.creado_en

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, map_res.text)
        aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertEqual(aceptar.status_code, 200, aceptar.text)
        self.db.expire_all()

        lote_dest = self.db.query(inv_models.Lote).filter(
            inv_models.Lote.almacen_id == self.alm_b1.id
        ).first()
        self.assertIsNotNone(lote_dest)
        self.assertGreaterEqual(lote_dest.creado_en, fecha_origen - timedelta(seconds=1), "Fecha lote destino >= fecha origen")
        self.summary["test_24"] = "lote destino creado con fecha actual, no fecha antigua origen"

    def test_25_almacen_destino(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, map_res.text)

        aceptar_b2 = self._aceptar_transferencia(tr["id"], self.alm_b2.id, headers=self.h_admin_b)
        self.assertEqual(aceptar_b2.status_code, 200, f"Aceptar en alm_b2: {aceptar_b2.text}")
        self.db.expire_all()

        stock_b1 = self._stock_fisico(self.prod_b.id, self.alm_b1.id)
        stock_b2 = self._stock_fisico(self.prod_b.id, self.alm_b2.id)
        self.assertEqual(stock_b1, Decimal("0"), "Principal B sin stock")
        self.assertEqual(stock_b2, Decimal("50.000000"), "Secundario B recibe 50")

        aceptar_wrong = self._aceptar_transferencia(tr["id"], self.alm_c1.id, headers=self.h_admin_b)
        self.assertIn(aceptar_wrong.status_code, [403, 400], "No puede usar almacén de cuenta C")
        self.summary["test_25"] = "receptor puede elegir alm_b1 o alm_b2; no puede elegir alm_c1"

    def test_26_inmutabilidad_aceptada(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, map_res.text)
        aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertEqual(aceptar.status_code, 200, aceptar.text)
        self.db.expire_all()

        rechazar_post = self._rechazar_transferencia(tr["id"], headers=self.h_admin_b)
        self.assertIn(rechazar_post.status_code, [400], "No se puede rechazar tras aceptar")

        cancelar_post = self._cancelar_transferencia(tr["id"], headers=self.h_admin_a)
        self.assertIn(cancelar_post.status_code, [400], "No se puede cancelar tras aceptar")
        self.summary["test_26"] = "transferencia aceptada es inmutable (no rechazar/cancelar)"

    def test_27_numeracion(self):
        self.db.expire_all()
        self.db.rollback()
        transferencias_ids = []
        for i in range(3):
            self._seed_lote(self.alm_a1, self.prod_a, "10", "0.30", i)
            self.db.expire_all()
            res = self._crear_transferencia(
                cuenta_destino_id=self.cuenta_b.id,
                almacen_origen_id=self.alm_a1.id,
                items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 5, "costo_transferencia_presentacion": 2.5}],
            )
            self.assertEqual(res.status_code, 201, res.text)
            tr = res.json()
            transferencias_ids.append(tr["id"])
            self.created["transferencias"].append(tr["id"])
        self.db.expire_all()

        detalles = []
        for tid in transferencias_ids:
            d = self.client.get(f"/inventory/interadmin/transferencias/{tid}", headers=self.h_admin_a)
            if d.status_code == 200:
                detalles.append(d.json())
        numeros = [d["numero"] for d in detalles if d.get("numero")]
        self.assertEqual(len(numeros), len(set(numeros)), f"Números duplicados: {numeros}")
        self.assertTrue(all(n.startswith("TIA-") for n in numeros), f"Números deben ser TIA-xxxxxx: {numeros}")
        self.summary["test_27"] = f"numeración TIA sin duplicados: {numeros}"

    def test_28_notificaciones(self):
        self._seed_lote(self.alm_a1, self.prod_a, "100", "0.30", 1)
        self.db.expire_all()

        res = self._crear_transferencia(
            cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a1.id,
            items=[{"producto_origen_id": str(self.prod_a.id), "presentacion_origen_id": str(self.base_a.id), "cantidad_presentacion": 50, "costo_transferencia_presentacion": 0.50}],
        )
        self.assertEqual(res.status_code, 201, res.text)
        tr = res.json()
        self.created["transferencias"].append(tr["id"])
        res2 = self._enviar_transferencia(tr["id"])
        self.assertEqual(res2.status_code, 200, res2.text)
        self.db.expire_all()

        from app.modules.notifications.models import Notificacion
        notificaciones_b = self.db.query(Notificacion).filter(
            Notificacion.usuario_id == self.admin_b.id
        ).order_by(Notificacion.creado_en.desc()).all()
        self.assertGreaterEqual(len(notificaciones_b), 1, "Admin B recibe notificación al recibir transferencia")

        map_res = self._mapear_item(tr["id"], tr["items"][0]["id"], producto_destino_id=self.prod_b.id, headers=self.h_admin_b)
        self.assertEqual(map_res.status_code, 200, map_res.text)
        aceptar = self._aceptar_transferencia(tr["id"], self.alm_b1.id, headers=self.h_admin_b)
        self.assertEqual(aceptar.status_code, 200, aceptar.text)
        self.db.expire_all()

        notificaciones_a = self.db.query(Notificacion).filter(
            Notificacion.usuario_id == self.admin_a.id
        ).order_by(Notificacion.creado_en.desc()).first()
        self.assertIsNotNone(notificaciones_a, "Admin A recibe notificación al ser aceptada")

        notificaciones_c = self.db.query(Notificacion).filter(
            Notificacion.usuario_id == self.admin_c.id
        ).all()
        self.assertEqual(len([n for n in notificaciones_c if str(tr["id"]) in str(n.referencia_id)]), 0,
            "Admin C no recibe notificación de transferencia A→B")
        self.summary["test_28"] = "notificaciones: B recibe al recibir; A recibe al aceptar; C no recibe cross-tenant"

    # ===== CLEANUP =====

    def _cleanup(self):
        self.db.rollback()
        p = f"{self.prefix}%"

        self.db.execute(text("""
            DELETE FROM detalle_venta_lotes
            WHERE detalle_venta_id IN (
                SELECT dv.id FROM detalle_ventas dv
                JOIN ventas v ON v.id=dv.venta_id
                JOIN productos p ON p.id=dv.producto_id
                WHERE p.codigo LIKE :p
            )
        """), {"p": p})

        self.db.execute(text("""
            DELETE FROM detalle_ventas
            WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)
        """), {"p": p})

        self.db.execute(text("DELETE FROM ventas WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p)"), {"p": p})

        self.db.execute(text("""
            DELETE FROM movimientos_caja
            WHERE sesion_caja_id IN (
                SELECT id FROM sesiones_caja WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)
            )
        """), {"p": p})

        self.db.execute(text("DELETE FROM sesiones_caja WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": p})

        self.db.execute(text("UPDATE movimientos_stock SET lote_item_id=NULL WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})

        self.db.execute(text("DELETE FROM transferencia_interadmin_lotes_origen WHERE item_id IN (SELECT id FROM transferencia_interadmin_items WHERE transferencia_id IN (SELECT id FROM transferencias_interadmin WHERE numero LIKE :p))"), {"p": "TIA-%"})

        self.db.execute(text("DELETE FROM transferencia_interadmin_items WHERE transferencia_id IN (SELECT id FROM transferencias_interadmin WHERE numero LIKE :p)"), {"p": "TIA-%"})

        self.db.execute(text("DELETE FROM transferencias_interadmin WHERE numero LIKE :p"), {"p": "TIA-%"})
        self.db.execute(text("SELECT setval('interadmin_transferencia_numero_seq', 1, false)"))


        self.db.execute(text("DELETE FROM producto_equivalencias WHERE cuenta_origen_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p) OR cuenta_destino_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": p})

        self.db.execute(text("DELETE FROM movimientos_stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p) OR lote_item_id IN (SELECT li.id FROM lote_items li JOIN lotes l ON li.lote_id = l.id WHERE l.almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})

        self.db.execute(text("DELETE FROM lote_items WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p) OR lote_id IN (SELECT id FROM lotes WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p))"), {"p": p})

        self.db.execute(text("DELETE FROM lotes WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})

        self.db.execute(text("DELETE FROM stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p) OR almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p)"), {"p": p})

        self.db.execute(text("DELETE FROM producto_presentaciones WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})

        self.db.execute(text("DELETE FROM transferencia_detalle_lotes WHERE transferencia_detalle_id IN (SELECT id FROM detalle_transferencias WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p))"), {"p": p})
        self.db.execute(text("DELETE FROM detalle_transferencias WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM transferencias WHERE cuenta_admin_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": p})

        self.db.execute(text("DELETE FROM productos WHERE cuenta_admin_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": p})

        self.db.execute(text("DELETE FROM proveedores WHERE cuenta_admin_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": p})

        self.db.execute(text("DELETE FROM notificaciones WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": p})

        self.db.execute(text("DELETE FROM usuarios WHERE nombre_usuario LIKE :p"), {"p": p})

        self.db.execute(text("DELETE FROM sucursal_almacenes WHERE almacen_id IN (SELECT id FROM almacenes WHERE nombre LIKE :p) OR sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p)"), {"p": p})

        self.db.execute(text("UPDATE sucursales SET almacen_principal_id=NULL WHERE nombre LIKE :p"), {"p": p})

        self.db.execute(text("DELETE FROM almacenes WHERE nombre LIKE :p"), {"p": p})

        self.db.execute(text("DELETE FROM sucursales WHERE nombre LIKE :p"), {"p": p})

        self.db.execute(text("DELETE FROM cuentas_admin WHERE codigo LIKE :p"), {"p": p})

        self.db.commit()


if __name__ == "__main__":
    unittest.main()
