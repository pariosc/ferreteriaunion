"""QA end-to-end de GET /inventory/sugerencia-pedido.

Cubre el endpoint nuevo (uncommitted) que no tenia cobertura automatica:
- Alerta = disponible <= stock_minimo; sugerida = ceil(minimo*factor - disponible).
- Agrupacion por proveedor + grupo "Sin proveedor".
- Filtros proveedor_ids / incluir_sin_proveedor.
- Clamp de factor a [1.0, 10.0].
- Scope de almacen (agregacion por almacen + assert_almacen_access -> 403).
- Permiso "inventario" obligatorio (403) y no-admin sin sucursal (403).
- E2E: entrada-bulk (FIFO) baja/sube el disponible; reserva interadmin
  (disponible = stock - reservado) hace aparecer/desaparecer el producto.

Se auto-limpia por prefijo en tearDown; corre contra la BD dev (patron del repo).
"""
import json
import math
import os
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
from app.modules.interadmin import models as ia_models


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

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)

    def post(self, path, headers=None, json=None):
        return self.request("POST", path, headers=headers, json_body=json)


class SugerenciaPedidoDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QASP_{uuid4().hex[:8]}"
        self.client = RealHttpClient(os.getenv("INVENTORY_E2E_BASE_URL", "http://127.0.0.1:8000"))
        self.summary = {}
        self.created = {
            "cuentas": [], "sucursales": [], "almacenes": [], "proveedores": [],
            "productos": [], "presentaciones": [], "usuarios": [], "roles": [],
            "transferencias_ia": [],
        }
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("SUGERENCIA_PEDIDO_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

    # ---------- setup ----------

    def _perm(self, code):
        perm = self.db.query(Permiso).filter(Permiso.codigo == code).first()
        self.assertIsNotNone(perm, code)
        return perm

    def _token(self, user):
        return {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}

    def _mk_role(self, nombre, perms):
        role = Rol(nombre=nombre, descripcion=f"{self.prefix} rol")
        role.permisos = [self._perm(p) for p in perms]
        self.db.add(role)
        self.db.flush()
        self.created["roles"].append(role.id)
        return role

    def _mk_producto(self, code, *, proveedor_id, stock_minimo, precio_compra,
                     esta_activo=True, controlar_stock=True):
        prod = inv_models.Producto(
            cuenta_admin_id=self.cuenta_a.id,
            codigo=f"{self.prefix}_{code}",
            nombre=f"{self.prefix} {code}",
            marca=f"{self.prefix} Marca {code}",
            proveedor_id=proveedor_id,
            precio_compra=Decimal(str(precio_compra)),
            precio_venta=Decimal("10.00"),
            unidad="unidad",
            stock_minimo=Decimal(str(stock_minimo)),
            controlar_stock=controlar_stock,
            esta_activo=esta_activo,
            equivalencia_litros=Decimal("1"),
        )
        self.db.add(prod)
        self.db.flush()
        self.created["productos"].append(prod.id)
        base = inv_models.ProductoPresentacion(
            producto_id=prod.id, cuenta_admin_id=self.cuenta_a.id, nombre="Unidad",
            factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True,
        )
        self.db.add(base)
        self.db.flush()
        self.created["presentaciones"].append(base.id)
        return prod, base

    def _set_stock(self, prod, almacen, cantidad):
        self.db.add(inv_models.Stock(
            producto_id=prod.id, almacen_id=almacen.id, cantidad=Decimal(str(cantidad)),
        ))
        self.db.flush()

    def _setup_base_data(self):
        admin_role = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        if not admin_role:
            admin_role = self._mk_role("admin", ["inventario", "operaciones", "stock_ajustar", "editar"])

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
        self.alm_a2 = inv_models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Secundario A")
        self.alm_b = inv_models.Almacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, nombre=f"{self.prefix} Principal B")
        self.db.add_all([self.alm_a, self.alm_a2, self.alm_b])
        self.db.flush()
        self.created["almacenes"].extend([self.alm_a.id, self.alm_a2.id, self.alm_b.id])
        self.suc_a.almacen_principal_id = self.alm_a.id
        self.suc_b.almacen_principal_id = self.alm_b.id
        self.db.add_all([
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.alm_a.id, es_principal=True),
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.alm_a2.id, es_principal=False),
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, almacen_id=self.alm_b.id, es_principal=True),
        ])

        self.prov_a = inv_models.Proveedor(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} AA Proveedor")
        self.prov_b = inv_models.Proveedor(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} BB Proveedor")
        self.db.add_all([self.prov_a, self.prov_b])
        self.db.flush()
        self.created["proveedores"].extend([self.prov_a.id, self.prov_b.id])

        # P1: prov_a, min 10, stock 5  -> EN ALERTA
        self.p1, self.p1b = self._mk_producto("P1", proveedor_id=self.prov_a.id, stock_minimo=10, precio_compra=2.00)
        # P2: prov_b, min 20, stock 100 -> NO alerta
        self.p2, self.p2b = self._mk_producto("P2", proveedor_id=self.prov_b.id, stock_minimo=20, precio_compra=1.50)
        # P3: sin proveedor, min 5, stock 0 -> EN ALERTA (grupo "Sin proveedor")
        self.p3, self.p3b = self._mk_producto("P3", proveedor_id=None, stock_minimo=5, precio_compra=3.00)
        # P4: prov_a, min 0 -> EXCLUIDO (filtro stock_minimo > 0)
        self.p4, self.p4b = self._mk_producto("P4", proveedor_id=self.prov_a.id, stock_minimo=0, precio_compra=1.00)
        # P5: prov_a, min 10 pero controlar_stock=False -> EXCLUIDO
        self.p5, self.p5b = self._mk_producto("P5", proveedor_id=self.prov_a.id, stock_minimo=10, precio_compra=1.00, controlar_stock=False)
        # P6: prov_a, min 10 pero inactivo -> EXCLUIDO
        self.p6, self.p6b = self._mk_producto("P6", proveedor_id=self.prov_a.id, stock_minimo=10, precio_compra=1.00, esta_activo=False)

        self._set_stock(self.p1, self.alm_a, 5)
        self._set_stock(self.p2, self.alm_a, 100)
        self._set_stock(self.p3, self.alm_a, 0)
        self._set_stock(self.p4, self.alm_a, 0)
        self._set_stock(self.p5, self.alm_a, 0)
        self._set_stock(self.p6, self.alm_a, 0)

        self.admin_a = Usuario(
            nombre_usuario=f"{self.prefix}_admin_a", correo=f"{self.prefix}_admin_a@example.test",
            password_hash=get_password_hash("secret"), rol_id=admin_role.id,
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True,
        )
        # rol con inventario pero no-admin, sin sucursal -> debe dar 403
        inv_role = self._mk_role(f"{self.prefix}_invrole", ["inventario"])
        self.user_nosuc = Usuario(
            nombre_usuario=f"{self.prefix}_nosuc", correo=f"{self.prefix}_nosuc@example.test",
            password_hash=get_password_hash("secret"), rol_id=inv_role.id,
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=None, esta_activo=True,
        )
        # rol sin permiso inventario -> 403
        no_role = self._mk_role(f"{self.prefix}_norole", ["dashboard"])
        self.user_noperm = Usuario(
            nombre_usuario=f"{self.prefix}_noperm", correo=f"{self.prefix}_noperm@example.test",
            password_hash=get_password_hash("secret"), rol_id=no_role.id,
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True,
        )
        self.db.add_all([self.admin_a, self.user_nosuc, self.user_noperm])
        self.db.flush()
        self.created["usuarios"].extend([self.admin_a.id, self.user_nosuc.id, self.user_noperm.id])
        self.db.commit()

        self.h_admin = self._token(self.admin_a)

    # ---------- helpers ----------

    def _sugerencia(self, headers=None, **params):
        qs = "&".join(f"{k}={v}" for k, v in params.items() if v is not None)
        path = "/inventory/sugerencia-pedido" + (f"?{qs}" if qs else "")
        return self.client.get(path, headers=headers or self.h_admin)

    def _grupo(self, body, proveedor_nombre_contains):
        for g in body["grupos"]:
            if proveedor_nombre_contains in g["proveedor_nombre"]:
                return g
        return None

    def _item(self, grupo, codigo_suffix):
        for it in grupo["items"]:
            if it["producto_codigo"].endswith(codigo_suffix):
                return it
        return None

    def _entrada(self, prod, pres, almacen, cantidad, costo):
        res = self.client.post("/inventory/movimientos/entradas-bulk", headers=self.h_admin, json={
            "almacen_id": str(almacen.id),
            "proveedor_id": str(self.prov_a.id),
            "numero_factura": f"{self.prefix}-FAC-{uuid4().hex[:8]}",
            "items": [{
                "producto_id": str(prod.id),
                "presentacion_id": str(pres.id),
                "cantidad": float(cantidad),
                "cantidad_presentacion": float(cantidad),
                "precio_compra": float(costo),
                "precio_venta": 10,
                "actualizar_precios": False,
                "crear_lote": True,
            }],
        })
        self.assertEqual(res.status_code, 200, res.text)
        return res

    def _crear_reserva_ia(self, prod, almacen, cantidad):
        """Crea directamente una reserva FIFO interadmin activa sobre el lote de `prod`."""
        li = (
            self.db.query(inv_models.LoteItem)
            .join(inv_models.Lote, inv_models.Lote.id == inv_models.LoteItem.lote_id)
            .filter(inv_models.LoteItem.producto_id == prod.id, inv_models.Lote.almacen_id == almacen.id)
            .order_by(inv_models.Lote.creado_en.asc())
            .first()
        )
        self.assertIsNotNone(li, "se esperaba un lote_item para reservar")
        tr = ia_models.TransferenciaInteradmin(
            numero=f"{self.prefix[:12]}-R{uuid4().hex[:4]}",
            cuenta_origen_id=self.cuenta_a.id, cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=almacen.id, estado="enviada", creado_por=self.admin_a.id,
        )
        self.db.add(tr)
        self.db.flush()
        self.created["transferencias_ia"].append(tr.id)
        item = ia_models.TransferenciaInteradminItem(
            transferencia_id=tr.id, producto_origen_id=prod.id,
            cantidad_base=Decimal(str(cantidad)), costo_transferencia_base=Decimal("1.00"),
        )
        self.db.add(item)
        self.db.flush()
        self.db.add(ia_models.TransferenciaInteradminLoteOrigen(
            item_id=item.id, lote_item_origen_id=li.id,
            cantidad_reservada=Decimal(str(cantidad)), costo_origen_snapshot=Decimal("1.00"),
            estado="reservada",
        ))
        self.db.commit()
        return tr

    # ---------- tests ----------

    def test_01_agrupacion_alertas_y_calculo(self):
        res = self._sugerencia()
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["factor"], 2.0)

        nombres = [g["proveedor_nombre"] for g in body["grupos"]]
        g_prov_a = self._grupo(body, "AA Proveedor")
        g_prov_b = self._grupo(body, "BB Proveedor")
        g_sin = self._grupo(body, "Sin proveedor")
        self.assertIsNotNone(g_prov_a, nombres)
        self.assertIsNone(g_prov_b, "P2 no esta en alerta; su proveedor no debe aparecer")
        self.assertIsNotNone(g_sin, nombres)

        # Solo P1 y P3 en alerta; P4/P5/P6 excluidos.
        todos_codigos = [it["producto_codigo"] for g in body["grupos"] for it in g["items"]]
        self.assertTrue(any(c.endswith("_P1") for c in todos_codigos))
        self.assertTrue(any(c.endswith("_P3") for c in todos_codigos))
        for excl in ("_P2", "_P4", "_P5", "_P6"):
            self.assertFalse(any(c.endswith(excl) for c in todos_codigos), excl)

        # P1: disp 5, min 10, factor 2 -> objetivo 20 -> sugerida ceil(15)=15, precio fallback 2.00
        it1 = self._item(g_prov_a, "_P1")
        self.assertAlmostEqual(it1["disponible"], 5.0)
        self.assertAlmostEqual(it1["stock_minimo"], 10.0)
        self.assertAlmostEqual(it1["faltante"], 5.0)
        self.assertAlmostEqual(it1["cantidad_sugerida"], 15.0)
        self.assertAlmostEqual(it1["precio_estimado"], 2.00)
        self.assertAlmostEqual(it1["subtotal_estimado"], 30.00)
        self.assertEqual(it1["marca"], self.p1.marca)
        self.assertIsNone(it1["categoria_id"])
        self.assertIsNone(it1["categoria_nombre"])

        # P3: disp 0, min 5, factor 2 -> objetivo 10 -> sugerida 10, precio fallback 3.00
        it3 = self._item(g_sin, "_P3")
        self.assertAlmostEqual(it3["cantidad_sugerida"], 10.0)
        self.assertAlmostEqual(it3["precio_estimado"], 3.00)
        self.assertAlmostEqual(it3["subtotal_estimado"], 30.00)

        self.assertAlmostEqual(g_prov_a["total_estimado_bs"], 30.00)
        self.assertAlmostEqual(body["total_general_bs"], 60.00)
        # grupo "Sin proveedor" va al final
        self.assertEqual(body["grupos"][-1]["proveedor_nombre"], "Sin proveedor")
        self.summary["agrupacion"] = "P1(prov_a)=15u/30bs, P3(sin prov)=10u/30bs, total 60; P2/P4/P5/P6 fuera"

    def test_02_factor_clamp(self):
        low = self._sugerencia(factor=0.5).json()
        self.assertEqual(low["factor"], 1.0)
        it1 = self._item(self._grupo(low, "AA Proveedor"), "_P1")
        # objetivo 10 - disp 5 -> 5
        self.assertAlmostEqual(it1["cantidad_sugerida"], 5.0)

        high = self._sugerencia(factor=50).json()
        self.assertEqual(high["factor"], 10.0)
        it1h = self._item(self._grupo(high, "AA Proveedor"), "_P1")
        # objetivo 100 - disp 5 -> 95
        self.assertAlmostEqual(it1h["cantidad_sugerida"], 95.0)
        self.summary["factor_clamp"] = "0.5->1.0 (sugerida 5), 50->10.0 (sugerida 95)"

    def test_03_filtros_proveedor(self):
        solo_a = self._sugerencia(proveedor_ids=str(self.prov_a.id)).json()
        self.assertIsNotNone(self._grupo(solo_a, "AA Proveedor"))
        self.assertIsNone(self._grupo(solo_a, "Sin proveedor"), "proveedor_ids excluye productos sin proveedor")

        sin_flag = self._sugerencia(incluir_sin_proveedor="false").json()
        self.assertIsNotNone(self._grupo(sin_flag, "AA Proveedor"))
        self.assertIsNone(self._grupo(sin_flag, "Sin proveedor"))

        con_flag = self._sugerencia(incluir_sin_proveedor="true").json()
        self.assertIsNotNone(self._grupo(con_flag, "Sin proveedor"))
        self.summary["filtros"] = "proveedor_ids e incluir_sin_proveedor=false ocultan el grupo Sin proveedor"

    def test_04_scope_almacen(self):
        # En alm_a2 nadie tiene stock -> P1 disp 0 <= 10 -> sugerida ceil(20-0)=20
        body = self._sugerencia(almacen_id=str(self.alm_a2.id)).json()
        it1 = self._item(self._grupo(body, "AA Proveedor"), "_P1")
        self.assertAlmostEqual(it1["disponible"], 0.0)
        self.assertAlmostEqual(it1["cantidad_sugerida"], 20.0)

        # Almacen de otra cuenta -> 403
        res = self._sugerencia(almacen_id=str(self.alm_b.id))
        self.assertEqual(res.status_code, 403, res.text)
        self.summary["scope_almacen"] = "agrega por almacen; almacen ajeno -> 403"

    def test_05_permisos(self):
        r_noperm = self._sugerencia(headers=self._token(self.user_noperm))
        self.assertEqual(r_noperm.status_code, 403, r_noperm.text)

        r_nosuc = self._sugerencia(headers=self._token(self.user_nosuc))
        self.assertEqual(r_nosuc.status_code, 403, r_nosuc.text)
        self.summary["permisos"] = "sin permiso inventario -> 403; no-admin sin sucursal -> 403"

    def test_06_e2e_entrada_y_reserva_interadmin(self):
        # Entrada real: P1 sube a 5 + 30 = 35 (min 10) -> sale de alerta.
        self._entrada(self.p1, self.p1b, self.alm_a, cantidad=30, costo=2.50)
        self.db.expire_all()
        body = self._sugerencia().json()
        self.assertIsNone(self._item(self._grupo(body, "AA Proveedor") or {"items": []}, "_P1"),
                          "P1 con stock 35 > min 10 no debe estar en alerta")

        # Reserva interadmin de 28 -> disponible = 35 - 28 = 7 <= 10 -> reaparece.
        tr = self._crear_reserva_ia(self.p1, self.alm_a, 28)
        self.db.expire_all()
        body2 = self._sugerencia().json()
        it1 = self._item(self._grupo(body2, "AA Proveedor"), "_P1")
        self.assertIsNotNone(it1, "reserva reduce disponible -> P1 vuelve a alerta")
        self.assertAlmostEqual(it1["stock_actual"], 35.0)
        self.assertAlmostEqual(it1["reservado"], 28.0)
        self.assertAlmostEqual(it1["disponible"], 7.0)
        # objetivo 20 - disp 7 -> ceil(13) = 13 ; precio = ultima compra 2.50
        self.assertAlmostEqual(it1["cantidad_sugerida"], 13.0)
        self.assertAlmostEqual(it1["precio_estimado"], 2.50)
        self.assertAlmostEqual(it1["subtotal_estimado"], 32.50)

        # Liberar reserva -> vuelve a salir de alerta.
        self.db.query(ia_models.TransferenciaInteradminLoteOrigen).filter(
            ia_models.TransferenciaInteradminLoteOrigen.item_id.in_(
                self.db.query(ia_models.TransferenciaInteradminItem.id).filter(
                    ia_models.TransferenciaInteradminItem.transferencia_id == tr.id
                )
            )
        ).update({"estado": "liberada"}, synchronize_session=False)
        self.db.commit()
        body3 = self._sugerencia().json()
        self.assertIsNone(self._item(self._grupo(body3, "AA Proveedor") or {"items": []}, "_P1"))
        self.summary["e2e"] = "entrada FIFO saca de alerta; reserva interadmin (disp=stock-reservado) reingresa P1 (13u@2.50); liberar reserva lo saca"

    def test_07_sin_almacenes_devuelve_vacio(self):
        # user_nosuc no aplica aqui; usamos admin pero con almacen valido sin alertas:
        # subimos P1 y P3 por encima del minimo y comprobamos respuesta vacia coherente.
        self._entrada(self.p1, self.p1b, self.alm_a, cantidad=50, costo=2.0)
        self._entrada(self.p3, self.p3b, self.alm_a, cantidad=50, costo=3.0)
        self.db.expire_all()
        body = self._sugerencia().json()
        codigos = [it["producto_codigo"] for g in body["grupos"] for it in g["items"]]
        self.assertFalse(any(c.endswith("_P1") for c in codigos))
        self.assertFalse(any(c.endswith("_P3") for c in codigos))
        self.assertAlmostEqual(body["total_general_bs"], 0.0)
        self.summary["sin_alertas"] = "sin productos bajo minimo -> grupos sin P1/P3 y total 0"

    # ---------- cleanup ----------

    def _cleanup(self):
        self.db.rollback()
        prod_ids = self.created["productos"] or ["00000000-0000-0000-0000-000000000000"]
        alm_ids = self.created["almacenes"] or ["00000000-0000-0000-0000-000000000000"]
        tia_ids = self.created["transferencias_ia"] or ["00000000-0000-0000-0000-000000000000"]

        self.db.execute(text(
            "DELETE FROM transferencia_interadmin_lotes_origen WHERE item_id IN "
            "(SELECT id FROM transferencia_interadmin_items WHERE transferencia_id IN :t)"
        ), {"t": tuple(tia_ids)})
        self.db.execute(text(
            "DELETE FROM transferencia_interadmin_items WHERE transferencia_id IN :t"
        ), {"t": tuple(tia_ids)})
        self.db.execute(text(
            "DELETE FROM transferencias_interadmin WHERE id IN :t"
        ), {"t": tuple(tia_ids)})

        self.db.execute(text("DELETE FROM detalle_compras WHERE compra_id IN (SELECT id FROM compras WHERE numero_factura LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.execute(text("UPDATE lotes SET movimiento_id = NULL WHERE almacen_id IN :a"), {"a": tuple(alm_ids)})
        self.db.execute(text("UPDATE movimientos_stock SET lote_item_id = NULL WHERE producto_id IN :p"), {"p": tuple(prod_ids)})
        self.db.execute(text("DELETE FROM lote_items WHERE producto_id IN :p"), {"p": tuple(prod_ids)})
        self.db.execute(text("DELETE FROM compras WHERE numero_factura LIKE :p"), {"p": f"{self.prefix}%"})
        self.db.execute(text("DELETE FROM lotes WHERE almacen_id IN :a"), {"a": tuple(alm_ids)})
        self.db.execute(text("DELETE FROM movimientos_stock WHERE producto_id IN :p"), {"p": tuple(prod_ids)})

        self.db.query(inv_models.Stock).filter(inv_models.Stock.producto_id.in_(prod_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.ProductoPresentacion).filter(inv_models.ProductoPresentacion.producto_id.in_(prod_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.Producto).filter(inv_models.Producto.id.in_(prod_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.Proveedor).filter(inv_models.Proveedor.id.in_(self.created["proveedores"] or [])).delete(synchronize_session=False)
        self.db.query(inv_models.SucursalAlmacen).filter(inv_models.SucursalAlmacen.almacen_id.in_(alm_ids)).delete(synchronize_session=False)
        self.db.execute(text("UPDATE sucursales SET almacen_principal_id = NULL WHERE id IN :s"), {"s": tuple(self.created["sucursales"] or ["00000000-0000-0000-0000-000000000000"])})
        self.db.query(inv_models.Almacen).filter(inv_models.Almacen.id.in_(alm_ids)).delete(synchronize_session=False)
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
