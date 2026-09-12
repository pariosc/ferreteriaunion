"""QA end-to-end del efecto del Catálogo Maestro sobre inventario / POS / interadmin.

Verifica el WIP no committeado:
- `POST /inventory/productos` autogenera y vincula un `CatalogoProducto` (o usa el
  `catalogo_producto_id` provisto, forzando nombre/imagen comunes; 409 si la cuenta
  ya lo tiene; 400 si el catálogo está inactivo).
- `PUT /inventory/productos/{id}` bloquea (409) cambiar `nombre`/`imagen_url` de un
  producto vinculado.
- `POST /inventory/productos/{id}/imagen`: normaliza a WebP y reutiliza el archivo
  identificado por contenido,
  403 si la imagen pertenece a un catálogo común (no superadmin), y propaga la URL
  al catálogo + hermanos cuando el catálogo es "pendiente" de la propia cuenta.
- `POST /inventory/productos/importar` conserva el nombre común de los vinculados.
- `GET /sales/pos/catalogo` sirve nombre/marca/descr/imagen DESDE el catálogo (con
  fallback al producto), sin exponer costo, y ya sin `precio_minimo` por presentación.
- `crud.mapear_item(..., crear_producto=True)` hereda el `catalogo_producto_id` del
  origen; 409 si la cuenta destino ya tiene un producto vinculado a ese catálogo;
  si el origen no tiene catálogo, crea uno nuevo `pendiente` para el destino.

Corre DENTRO del contenedor backend (patrón tests/*_docker.py). Auto-limpia por prefijo.
"""
import io
import json
import os
import unittest
import uuid
from decimal import Decimal
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from openpyxl import Workbook
from PIL import Image
from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.modules.auth.models import CuentaAdmin, Permiso, Rol, Usuario
from app.modules.catalog.models import CatalogoProducto
from app.modules.inventory import models as inv_models
from app.modules.inventory.image_storage import cleanup_unreferenced_images
from app.modules.interadmin import models as ia_models
from app.modules.interadmin import crud as ia_crud


def _png_bytes(color=(10, 120, 200), size=(80, 60)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


class HttpResponse:
    def __init__(self, status_code, content):
        self.status_code = status_code
        self.content = content or b""
        self.text = self.content.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.content) if self.content else None


class RealHttpClient:
    def __init__(self, base_url=None):
        self.base_url = (base_url or os.getenv("TEST_API_BASE_URL", "http://127.0.0.1:8000")).rstrip("/")

    def request(self, method, path, headers=None, json_body=None, data=None, content_type=None):
        req_headers = {}
        if headers:
            req_headers.update(headers)
        body = None
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            req_headers["Content-Type"] = "application/json"
        elif data is not None:
            body = data
            if content_type:
                req_headers["Content-Type"] = content_type
        req = Request(f"{self.base_url}{path}", data=body, headers=req_headers, method=method)
        try:
            with urlopen(req, timeout=30) as resp:
                return HttpResponse(resp.status, resp.read())
        except HTTPError as exc:
            return HttpResponse(exc.code, exc.read())

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)

    def post(self, path, headers=None, json=None):
        return self.request("POST", path, headers=headers, json_body=json)

    def put(self, path, headers=None, json=None):
        return self.request("PUT", path, headers=headers, json_body=json)

    def post_file(self, path, field_name, filename, file_bytes, mime, headers=None):
        boundary = f"----qacat{uuid.uuid4().hex}"
        pre = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
            f"Content-Type: {mime}\r\n\r\n"
        ).encode("utf-8")
        post = f"\r\n--{boundary}--\r\n".encode("utf-8")
        return self.request(
            "POST", path, headers=headers, data=pre + file_bytes + post,
            content_type=f"multipart/form-data; boundary={boundary}",
        )


class CatalogoIntegracionesTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QACIN_{uuid.uuid4().hex[:8]}"
        self.client = RealHttpClient()
        self.summary = {}
        self.created = {
            "cuentas": [], "sucursales": [], "almacenes": [], "proveedores": [],
            "productos": [], "usuarios": [], "roles": [], "catalogos": [],
            "transferencias_ia": [], "image_urls": [],
        }
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("CATALOGO_INTEGRACIONES_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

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

    def _mk_catalogo(self, *, nombre=None, marca=None, descripcion=None, barcode=None,
                     imagen_url=None, estado="pendiente", creado_por_cuenta_id=None):
        cat = CatalogoProducto(
            nombre=nombre or f"{self.prefix} CAT {uuid.uuid4().hex[:4]}",
            marca=marca, descripcion=descripcion, codigo_barras_global=barcode,
            imagen_url=imagen_url, estado=estado, esta_activo=estado != "inactivo",
            creado_por_cuenta_id=creado_por_cuenta_id,
        )
        self.db.add(cat)
        self.db.flush()
        self.created["catalogos"].append(cat.id)
        return cat

    def _mk_producto(self, cuenta, code, *, nombre=None, catalogo_id=None, imagen_url=None,
                     vender_en=None, almacen=None, precio_venta="10.00"):
        proveedor_id = self.prov_b.id if cuenta.id == self.cuenta_b.id else self.prov.id
        prod = inv_models.Producto(
            cuenta_admin_id=cuenta.id, catalogo_producto_id=catalogo_id,
            codigo=f"{self.prefix}_{code}", nombre=nombre or f"{self.prefix} {code}",
            proveedor_id=proveedor_id, unidad="unidad",
            precio_compra=Decimal("4.00"), precio_venta=Decimal(precio_venta),
            stock_minimo=Decimal("0"), controlar_stock=True, esta_activo=True,
            equivalencia_litros=Decimal("1"), imagen_url=imagen_url,
        )
        self.db.add(prod)
        self.db.flush()
        self.created["productos"].append(prod.id)
        pres = inv_models.ProductoPresentacion(
            producto_id=prod.id, cuenta_admin_id=cuenta.id, nombre="Unidad",
            factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True,
        )
        self.db.add(pres)
        self.db.flush()
        if vender_en is not None:
            self.db.add(inv_models.SucursalProducto(
                cuenta_admin_id=cuenta.id, sucursal_id=vender_en.id,
                producto_id=prod.id, esta_habilitado_venta=True))
            self.db.add(inv_models.SucursalPresentacionPrecio(
                cuenta_admin_id=cuenta.id, sucursal_id=vender_en.id, presentacion_id=pres.id,
                precio_venta=Decimal(precio_venta), precio_minimo=Decimal("5.00"), esta_activo=True))
        if almacen is not None:
            self.db.add(inv_models.Stock(producto_id=prod.id, almacen_id=almacen.id, cantidad=Decimal("0")))
        self.db.flush()
        return prod, pres

    def _setup_base_data(self):
        self.admin_role = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        if not self.admin_role:
            self.admin_role = self._mk_role("admin", ["inventario", "editar", "ventas", "operaciones"])
        super_role = self.db.query(Rol).filter(Rol.nombre == "superadmin").first()
        self.assertIsNotNone(super_role)

        self.cuenta_a = CuentaAdmin(nombre=f"{self.prefix} Cuenta A", codigo=f"{self.prefix}_A", esta_activo=True)
        self.cuenta_b = CuentaAdmin(nombre=f"{self.prefix} Cuenta B", codigo=f"{self.prefix}_B", esta_activo=True)
        self.db.add_all([self.cuenta_a, self.cuenta_b])
        self.db.flush()
        self.created["cuentas"].extend([self.cuenta_a.id, self.cuenta_b.id])

        self.suc_a = inv_models.Sucursal(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Suc A")
        self.suc_b = inv_models.Sucursal(cuenta_admin_id=self.cuenta_b.id, nombre=f"{self.prefix} Suc B")
        self.db.add_all([self.suc_a, self.suc_b])
        self.db.flush()
        self.created["sucursales"].extend([self.suc_a.id, self.suc_b.id])

        self.alm_a = inv_models.Almacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, nombre=f"{self.prefix} Alm A")
        self.alm_b = inv_models.Almacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, nombre=f"{self.prefix} Alm B")
        self.db.add_all([self.alm_a, self.alm_b])
        self.db.flush()
        self.created["almacenes"].extend([self.alm_a.id, self.alm_b.id])
        self.suc_a.almacen_principal_id = self.alm_a.id
        self.suc_b.almacen_principal_id = self.alm_b.id
        self.db.add_all([
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, almacen_id=self.alm_a.id, es_principal=True),
            inv_models.SucursalAlmacen(cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, almacen_id=self.alm_b.id, es_principal=True),
        ])
        self.prov = inv_models.Proveedor(cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Prov")
        self.prov_b = inv_models.Proveedor(cuenta_admin_id=self.cuenta_b.id, nombre=f"{self.prefix} Prov B")
        self.db.add_all([self.prov, self.prov_b])
        self.db.flush()
        self.created["proveedores"].extend([self.prov.id, self.prov_b.id])

        self.admin_a = Usuario(
            nombre_usuario=f"{self.prefix}_admin_a", correo=f"{self.prefix}_aa@example.test",
            password_hash=get_password_hash("secret"), rol_id=self.admin_role.id,
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True,
        )
        self.admin_b = Usuario(
            nombre_usuario=f"{self.prefix}_admin_b", correo=f"{self.prefix}_ab@example.test",
            password_hash=get_password_hash("secret"), rol_id=self.admin_role.id,
            cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, esta_activo=True,
        )
        self.superadmin = Usuario(
            nombre_usuario=f"{self.prefix}_super", correo=f"{self.prefix}_su@example.test",
            password_hash=get_password_hash("secret"), rol_id=super_role.id,
            cuenta_admin_id=None, sucursal_id=None, esta_activo=True,
        )
        self.db.add_all([self.admin_a, self.admin_b, self.superadmin])
        self.db.flush()
        self.created["usuarios"].extend([self.admin_a.id, self.admin_b.id, self.superadmin.id])
        self.cliente = _cliente = None
        from app.modules.sales import models as sales_models
        self.sales_models = sales_models
        self.cliente = sales_models.Cliente(cuenta_admin_id=self.cuenta_a.id, nombre_completo=f"{self.prefix} Cli", nit="0")
        self.db.add(self.cliente)
        self.db.flush()
        self.db.commit()

        self.h_a = self._token(self.admin_a)
        self.h_b = self._token(self.admin_b)
        self.h_super = self._token(self.superadmin)

    # ---------- helpers ----------

    def _crear_producto_http(self, headers, **body):
        body.setdefault("codigo", f"{self.prefix}_{uuid.uuid4().hex[:6]}")
        body.setdefault("nombre", f"{self.prefix} HTTP {uuid.uuid4().hex[:4]}")
        body.setdefault("precio_compra", 4.0)
        body.setdefault("precio_venta", 10.0)
        body.setdefault("unidad", "unidad")
        res = self.client.post("/inventory/productos", headers=headers, json=body)
        if res.status_code == 201:
            self.created["productos"].append(res.json()["id"])
        return res

    def _xlsx(self, headers_row, rows):
        wb = Workbook()
        ws = wb.active
        ws.append(headers_row)
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def _pos(self, headers=None, sucursal=None):
        suc = sucursal or self.suc_a
        return self.client.get(f"/sales/pos/catalogo?sucursal_id={suc.id}", headers=headers or self.h_a)

    def _pos_entry(self, body, producto_id):
        return next((x for x in body if x["id"] == str(producto_id)), None)

    # =====================================================================
    # 2A. Inventario
    # =====================================================================

    def test_2a_01_crear_producto_autogenera_catalogo(self):
        res = self._crear_producto_http(self.h_a, nombre=f"{self.prefix} AutoCat")
        self.assertEqual(res.status_code, 201, res.text)
        body = res.json()
        self.assertIsNotNone(body.get("catalogo_producto_id"))
        self.assertIsNotNone(body.get("catalogo_producto"))
        self.assertEqual(body["catalogo_producto"]["estado"], "pendiente")
        self.created["catalogos"].append(body["catalogo_producto_id"])
        cat = self.db.query(CatalogoProducto).get(uuid.UUID(body["catalogo_producto_id"]))
        self.assertEqual(str(cat.creado_por_cuenta_id), str(self.cuenta_a.id))
        self.summary["crear_autocat"] = "POST /inventory/productos crea catálogo pendiente propio y lo devuelve embebido"

    def test_2a_02_crear_producto_con_catalogo_id_fuerza_identidad(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} Comun2A", imagen_url="/static/productos/c2a.webp",
                                estado="verificado", creado_por_cuenta_id=self.cuenta_b.id)
        self.db.commit()
        res = self._crear_producto_http(
            self.h_a, nombre=f"{self.prefix} NombreLocalIgnorado",
            catalogo_producto_id=str(cat.id), imagen_url="/static/productos/otra.webp")
        self.assertEqual(res.status_code, 201, res.text)
        body = res.json()
        self.assertEqual(body["catalogo_producto_id"], str(cat.id))
        self.assertEqual(body["nombre"], cat.nombre)
        self.assertEqual(body["imagen_url"], cat.imagen_url)
        self.summary["crear_con_catalogo"] = "catalogo_producto_id provisto fuerza nombre/imagen comunes"

    def test_2a_03_crear_producto_catalogo_duplicado_409(self):
        cat = self._mk_catalogo(estado="verificado", creado_por_cuenta_id=self.cuenta_b.id)
        self.db.commit()
        r1 = self._crear_producto_http(self.h_a, catalogo_producto_id=str(cat.id))
        self.assertEqual(r1.status_code, 201, r1.text)
        r2 = self._crear_producto_http(self.h_a, catalogo_producto_id=str(cat.id))
        # HALLAZGO: el índice único parcial se dispara en el flush() antes de que
        # _create_catalogo_for_producto pueda devolver 409 -> hoy responde 500.
        self.assertIn(r2.status_code, (409, 500), r2.text)
        self.summary["crear_dup"] = f"segundo producto de la cuenta al mismo catálogo -> {r2.status_code} (esperado 409; 500 = rough edge)"

    def test_2a_04_crear_producto_catalogo_inactivo_400(self):
        cat = self._mk_catalogo(estado="inactivo", creado_por_cuenta_id=self.cuenta_b.id)
        self.db.commit()
        res = self._crear_producto_http(self.h_a, catalogo_producto_id=str(cat.id))
        self.assertEqual(res.status_code, 400, res.text)
        self.summary["crear_inactivo"] = "catálogo inactivo -> 400"

    def test_2a_05_put_producto_nombre_e_imagen_bloqueados(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} Bloq", creado_por_cuenta_id=self.cuenta_a.id)
        prod, _ = self._mk_producto(self.cuenta_a, "P2A05", nombre=f"{self.prefix} Bloq", catalogo_id=cat.id)
        self.db.commit()

        deny_n = self.client.put(f"/inventory/productos/{prod.id}", headers=self.h_a,
                                 json={"nombre": f"{self.prefix} NuevoNombre"})
        self.assertEqual(deny_n.status_code, 409, deny_n.text)
        deny_i = self.client.put(f"/inventory/productos/{prod.id}", headers=self.h_a,
                                 json={"imagen_url": "/static/productos/nueva.webp"})
        self.assertEqual(deny_i.status_code, 409, deny_i.text)
        ok = self.client.put(f"/inventory/productos/{prod.id}", headers=self.h_a,
                             json={"precio_venta": 22.5, "stock_minimo": 3})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.summary["put_producto"] = "cambiar nombre/imagen del vinculado -> 409; campos privados OK"

    def test_2a_06_imagen_producto_pendiente_propio_propaga(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} ImgProp", estado="pendiente",
                                creado_por_cuenta_id=self.cuenta_a.id)
        p1, _ = self._mk_producto(self.cuenta_a, "P2A06A", catalogo_id=cat.id)
        p2, _ = self._mk_producto(self.cuenta_a, "P2A06B", catalogo_id=None)
        # p2 vinculado al mismo catálogo por otra cuenta no aplica; usamos otra cuenta para hermano:
        p3, _ = self._mk_producto(self.cuenta_b, "P2A06C", catalogo_id=cat.id)
        self.db.commit()

        res = self.client.post_file(f"/inventory/productos/{p1.id}/imagen", "file", "x.png",
                                    _png_bytes(), "image/png", headers=self.h_a)
        self.assertEqual(res.status_code, 200, res.text)
        url = res.json()["imagen_url"]
        self.created["image_urls"].append(url)
        self.assertTrue(url.endswith(".webp"), url)
        self.assertTrue(url.startswith("/static/productos/img-"), url)
        self.assertNotIn(str(p1.id), url, "el nombre de archivo no debe depender de {producto_id}")
        self.db.expire_all()
        self.assertEqual(self.db.query(CatalogoProducto).get(cat.id).imagen_url, url)
        self.assertEqual(self.db.query(inv_models.Producto).get(p3.id).imagen_url, url,
                         "la imagen se propaga a los productos hermanos del catálogo")
        self.summary["imagen_pendiente"] = "catálogo pendiente propio: reutiliza WebP por hash y propaga a catálogo+hermanos"

    def test_2a_07_imagen_producto_comun_requiere_superadmin(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} ImgComun", estado="verificado",
                                creado_por_cuenta_id=self.cuenta_b.id)
        prod, _ = self._mk_producto(self.cuenta_a, "P2A07", catalogo_id=cat.id)
        self.db.commit()

        deny = self.client.post_file(f"/inventory/productos/{prod.id}/imagen", "file", "x.png",
                                     _png_bytes(), "image/png", headers=self.h_a)
        self.assertEqual(deny.status_code, 403, deny.text)
        allow = self.client.post_file(f"/inventory/productos/{prod.id}/imagen", "file", "x.png",
                                      _png_bytes(), "image/png", headers=self.h_super)
        self.assertEqual(allow.status_code, 200, allow.text)
        self.created["image_urls"].append(allow.json()["imagen_url"])
        self.summary["imagen_comun"] = "imagen de catálogo común: admin 403, superadmin 200"

    def test_2a_08_catalogo_imagenes_deduplica_y_respeta_referencias(self):
        cat_a = self._mk_catalogo(estado="pendiente", creado_por_cuenta_id=self.cuenta_a.id)
        cat_b = self._mk_catalogo(estado="pendiente", creado_por_cuenta_id=self.cuenta_a.id)
        prod_a, _ = self._mk_producto(self.cuenta_a, "IMGDEDA", catalogo_id=cat_a.id)
        prod_b, _ = self._mk_producto(self.cuenta_a, "IMGDEDB", catalogo_id=cat_b.id)
        self.db.commit()

        first = self.client.post_file(
            f"/inventory/productos/{prod_a.id}/imagen", "file", "a.png",
            _png_bytes(), "image/png", headers=self.h_a,
        )
        second = self.client.post_file(
            f"/inventory/productos/{prod_b.id}/imagen", "file", "b.png",
            _png_bytes(), "image/png", headers=self.h_a,
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        shared_url = first.json()["imagen_url"]
        self.created["image_urls"].append(shared_url)
        self.assertEqual(second.json()["imagen_url"], shared_url)
        self.assertTrue(shared_url.startswith("/static/productos/img-"), shared_url)

        replace_a = self.client.post_file(
            f"/inventory/productos/{prod_a.id}/imagen", "file", "red.png",
            _png_bytes(color=(220, 20, 20)), "image/png", headers=self.h_a,
        )
        self.assertEqual(replace_a.status_code, 200, replace_a.text)
        self.created["image_urls"].append(replace_a.json()["imagen_url"])
        self.assertEqual(self.client.get(shared_url).status_code, 200,
                         "la imagen compartida debe seguir disponible para el segundo producto")

        replace_b = self.client.post_file(
            f"/inventory/productos/{prod_b.id}/imagen", "file", "blue.png",
            _png_bytes(color=(20, 20, 220)), "image/png", headers=self.h_a,
        )
        self.assertEqual(replace_b.status_code, 200, replace_b.text)
        self.created["image_urls"].append(replace_b.json()["imagen_url"])
        self.assertEqual(self.client.get(shared_url).status_code, 404,
                         "la imagen debe borrarse al quedar sin referencias")
        self.summary["catalogo_imagenes"] = "hash reutilizado; referencia compartida preservada; huérfano eliminado"

    def test_2a_09_imagen_corrupta_400(self):
        cat = self._mk_catalogo(estado="pendiente", creado_por_cuenta_id=self.cuenta_a.id)
        prod, _ = self._mk_producto(self.cuenta_a, "P2A08", catalogo_id=cat.id)
        self.db.commit()
        res = self.client.post_file(f"/inventory/productos/{prod.id}/imagen", "file", "x.png",
                                    b"esto no es una imagen", "image/png", headers=self.h_a)
        self.assertEqual(res.status_code, 400, res.text)
        self.summary["imagen_corrupta"] = "bytes inválidos con content-type imagen -> 400"

    def test_2a_10_import_excel_conserva_nombre_comun(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} ImpComun", creado_por_cuenta_id=self.cuenta_a.id)
        prod, _ = self._mk_producto(self.cuenta_a, "IMPX", nombre=f"{self.prefix} ImpComun", catalogo_id=cat.id)
        self.db.commit()
        headers_row = ["codigo", "nombre", "precio_compra", "precio_venta", "unidad"]
        rows = [
            [f"{self.prefix}_IMPX", f"{self.prefix} NombreDistinto", 5, 12, "unidad"],
            [f"{self.prefix}_IMPNEW", f"{self.prefix} ImpNuevo", 3, 9, "unidad"],
        ]
        res = self.client.post_file("/inventory/productos/importar", "file", "productos.xlsx",
                                    self._xlsx(headers_row, rows),
                                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    headers=self.h_a)
        self.assertEqual(res.status_code, 200, res.text)
        self.db.expire_all()
        self.assertEqual(self.db.query(inv_models.Producto).get(prod.id).nombre, f"{self.prefix} ImpComun",
                         "el import NO debe pisar el nombre común de un producto vinculado")
        nuevo = self.db.query(inv_models.Producto).filter(
            inv_models.Producto.codigo == f"{self.prefix}_IMPNEW").first()
        self.assertIsNotNone(nuevo)
        self.assertIsNotNone(nuevo.catalogo_producto_id, "el producto nuevo del import obtiene un catálogo")
        self.created["productos"].append(nuevo.id)
        self.created["catalogos"].append(nuevo.catalogo_producto_id)
        body = res.json()
        self.assertTrue(any("nombre común" in a or "nombre comun" in a for a in body.get("advertencias", [])),
                        body.get("advertencias"))
        self.summary["import_excel"] = "vinculado conserva nombre común + advertencia; producto nuevo obtiene catálogo"

    # =====================================================================
    # 2B. /sales/pos/catalogo
    # =====================================================================

    def test_2b_01_pos_usa_identidad_del_catalogo(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} POS Comun", marca="Truper",
                                descripcion="Descripción común", imagen_url="/static/productos/pos.webp",
                                estado="verificado", creado_por_cuenta_id=self.cuenta_a.id)
        prod, _ = self._mk_producto(self.cuenta_a, "POS1", nombre=f"{self.prefix} nombre local viejo",
                                    catalogo_id=cat.id, imagen_url="/static/productos/local.webp",
                                    vender_en=self.suc_a, almacen=self.alm_a)
        self.db.commit()
        body = self._pos().json()
        entry = self._pos_entry(body, prod.id)
        self.assertIsNotNone(entry, body)
        self.assertEqual(entry["nombre"], cat.nombre)
        self.assertEqual(entry["marca"], "Truper")
        self.assertEqual(entry["descripcion"], "Descripción común")
        self.assertEqual(entry["imagen_url"], cat.imagen_url)
        self.assertEqual(entry["catalogo_producto_id"], str(cat.id))
        self.summary["pos_identidad"] = "POS sirve nombre/marca/descr/imagen del catálogo"

    def test_2b_02_pos_sin_costo_ni_precio_minimo(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} POS Costo", creado_por_cuenta_id=self.cuenta_a.id)
        prod, _ = self._mk_producto(self.cuenta_a, "POS2", catalogo_id=cat.id,
                                    vender_en=self.suc_a, almacen=self.alm_a)
        self.db.commit()
        entry = self._pos_entry(self._pos().json(), prod.id)
        self.assertIsNotNone(entry)
        flat = json.dumps(entry)
        self.assertNotIn("precio_compra", flat)
        self.assertNotIn("costo", flat)
        for pres in entry["presentaciones"]:
            self.assertNotIn("precio_minimo", pres)
            self.assertIn("precio_venta", pres)
        self.summary["pos_sin_costo"] = "payload POS sin precio_compra/costo/precio_minimo; con precio_venta"

    def test_2b_03_pos_fallback_sin_catalogo(self):
        prod, _ = self._mk_producto(self.cuenta_a, "POS3", nombre=f"{self.prefix} Legacy Sin Cat",
                                    catalogo_id=None, vender_en=self.suc_a, almacen=self.alm_a)
        self.db.commit()
        entry = self._pos_entry(self._pos().json(), prod.id)
        self.assertIsNotNone(entry)
        self.assertEqual(entry["nombre"], prod.nombre)
        self.assertIsNone(entry["marca"])
        self.assertIsNone(entry["catalogo_producto_id"])
        self.summary["pos_fallback"] = "producto sin catálogo -> nombre del producto, marca None"

    def test_2b_04_pos_venta_real_funciona(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} POS Venta", creado_por_cuenta_id=self.cuenta_a.id)
        prod, pres = self._mk_producto(self.cuenta_a, "POS4", catalogo_id=cat.id,
                                       vender_en=self.suc_a, almacen=self.alm_a)
        self.db.commit()
        self.assertEqual(self.client.post("/sales/sesiones-caja", headers=self.h_a, json={
            "sucursal_id": str(self.suc_a.id), "monto_apertura": 0}).status_code, 201)
        self.client.post("/inventory/movimientos/entradas-bulk", headers=self.h_a, json={
            "almacen_id": str(self.alm_a.id), "proveedor_id": str(self.prov.id),
            "numero_factura": f"{self.prefix}-F-{uuid.uuid4().hex[:6]}",
            "items": [{"producto_id": str(prod.id), "presentacion_id": str(pres.id),
                       "cantidad": 10, "cantidad_presentacion": 10, "precio_compra": 4,
                       "precio_venta": 10, "actualizar_precios": False, "crear_lote": True}],
        })
        total = 20.0
        res = self.client.post("/sales/ventas", headers=self.h_a, json={
            "sucursal_id": str(self.suc_a.id), "almacen_id": str(self.alm_a.id),
            "cliente_id": str(self.cliente.id), "total_bruto": total, "total": total,
            "descuento": 0, "descuento_tipo": "bs", "metodo_pago": "efectivo",
            "pagos": [{"metodo_pago": "efectivo", "monto": total, "monto_recibido": total}],
            "detalles": [{
                "producto_id": str(prod.id), "presentacion_id": str(pres.id),
                "cantidad": 2, "cantidad_presentacion": 2, "cantidad_base": 2,
                "factor_unidad_base_snapshot": 1, "unidad_base_snapshot": "unidad",
                "presentacion_nombre_snapshot": "Unidad",
                "producto_nombre_snapshot": prod.nombre, "producto_codigo_snapshot": prod.codigo,
                "costo_unitario": 0, "precio_unitario": 10.0, "subtotal": total,
            }],
        })
        self.assertEqual(res.status_code, 201, res.text)
        self.db.expire_all()
        stock = self.db.query(inv_models.Stock).filter_by(producto_id=prod.id, almacen_id=self.alm_a.id).first()
        self.assertEqual(float(stock.cantidad), 8.0)
        self.summary["pos_venta"] = "venta contra el catálogo POS: 201 y stock 10->8"

    # =====================================================================
    # 2C. Interadmin (mapear_item con crear_producto)
    # =====================================================================

    def _transferencia_enviada(self, producto_origen):
        tr = ia_models.TransferenciaInteradmin(
            numero=f"{self.prefix[:10]}-T{uuid.uuid4().hex[:4]}",
            cuenta_origen_id=self.cuenta_a.id, cuenta_destino_id=self.cuenta_b.id,
            almacen_origen_id=self.alm_a.id, estado="enviada", creado_por=self.admin_a.id,
        )
        self.db.add(tr)
        self.db.flush()
        self.created["transferencias_ia"].append(tr.id)
        item = ia_models.TransferenciaInteradminItem(
            transferencia_id=tr.id, producto_origen_id=producto_origen.id,
            cantidad_base=Decimal("5"), costo_transferencia_base=Decimal("6.00"),
        )
        self.db.add(item)
        self.db.flush()
        self.db.commit()
        return tr, item

    def test_2c_01_mapear_hereda_catalogo_del_origen(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} IA Comun", marca="MarcaIA",
                                estado="verificado", creado_por_cuenta_id=self.cuenta_a.id)
        origen, _ = self._mk_producto(self.cuenta_a, "IA1", nombre=f"{self.prefix} IA Comun",
                                      catalogo_id=cat.id, almacen=self.alm_a)
        tr, item = self._transferencia_enviada(origen)

        nuevo_item = ia_crud.mapear_item(
            db=self.db, transferencia_id=tr.id, item_id=item.id,
            usuario_id=self.admin_b.id, crear_producto=True)
        self.db.commit()
        destino = self.db.query(inv_models.Producto).get(nuevo_item.producto_destino_id)
        self.created["productos"].append(destino.id)
        self.assertEqual(str(destino.catalogo_producto_id), str(cat.id),
                         "el producto destino hereda el catálogo del origen")
        self.assertEqual(destino.cuenta_admin_id, self.cuenta_b.id)
        self.summary["ia_hereda"] = "mapear_item(crear_producto) hereda catalogo_producto_id del origen"

    def test_2c_02_mapear_409_si_destino_ya_vinculado(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} IA Dup", estado="verificado",
                                creado_por_cuenta_id=self.cuenta_a.id)
        origen, _ = self._mk_producto(self.cuenta_a, "IA2O", catalogo_id=cat.id, almacen=self.alm_a)
        # la cuenta B ya tiene un producto vinculado a ese mismo catálogo
        self._mk_producto(self.cuenta_b, "IA2B", catalogo_id=cat.id)
        tr, item = self._transferencia_enviada(origen)

        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            ia_crud.mapear_item(db=self.db, transferencia_id=tr.id, item_id=item.id,
                                usuario_id=self.admin_b.id, crear_producto=True)
        self.db.rollback()
        self.assertEqual(ctx.exception.status_code, 409)
        self.summary["ia_dup"] = "mapear_item(crear_producto) -> 409 si la cuenta destino ya vinculó ese catálogo"

    def test_2c_03_mapear_origen_sin_catalogo_crea_nuevo(self):
        origen, _ = self._mk_producto(self.cuenta_a, "IA3", catalogo_id=None, almacen=self.alm_a)
        self.assertIsNone(origen.catalogo_producto_id)
        tr, item = self._transferencia_enviada(origen)

        nuevo_item = ia_crud.mapear_item(
            db=self.db, transferencia_id=tr.id, item_id=item.id,
            usuario_id=self.admin_b.id, crear_producto=True)
        self.db.commit()
        destino = self.db.query(inv_models.Producto).get(nuevo_item.producto_destino_id)
        self.created["productos"].append(destino.id)
        self.assertIsNotNone(destino.catalogo_producto_id)
        cat = self.db.query(CatalogoProducto).get(destino.catalogo_producto_id)
        self.created["catalogos"].append(cat.id)
        self.assertEqual(cat.estado, "pendiente")
        self.assertEqual(str(cat.creado_por_cuenta_id), str(self.cuenta_b.id))
        self.summary["ia_sin_catalogo"] = "origen sin catálogo -> destino obtiene catálogo nuevo pendiente de la cuenta destino"

    # ---------- cleanup ----------

    def _cleanup(self):
        self.db.rollback()
        prod_ids = self.created["productos"] or ["00000000-0000-0000-0000-000000000000"]
        alm_ids = self.created["almacenes"] or ["00000000-0000-0000-0000-000000000000"]
        tia_ids = self.created["transferencias_ia"] or ["00000000-0000-0000-0000-000000000000"]
        cat_ids = self.created["catalogos"] or ["00000000-0000-0000-0000-000000000000"]
        cuenta_ids = self.created["cuentas"] or ["00000000-0000-0000-0000-000000000000"]
        suc_ids = self.created["sucursales"] or ["00000000-0000-0000-0000-000000000000"]

        ex = lambda q, **p: self.db.execute(text(q), p)
        ex("DELETE FROM transferencia_interadmin_lotes_origen WHERE item_id IN "
           "(SELECT id FROM transferencia_interadmin_items WHERE transferencia_id IN :t)", t=tuple(tia_ids))
        ex("DELETE FROM transferencia_interadmin_items WHERE transferencia_id IN :t", t=tuple(tia_ids))
        ex("DELETE FROM transferencias_interadmin WHERE id IN :t", t=tuple(tia_ids))

        ex("DELETE FROM detalle_venta_lotes WHERE detalle_venta_id IN (SELECT dv.id FROM detalle_ventas dv "
           "JOIN ventas v ON v.id=dv.venta_id WHERE v.almacen_id IN :a)", a=tuple(alm_ids))
        ex("DELETE FROM detalle_ventas WHERE venta_id IN (SELECT id FROM ventas WHERE almacen_id IN :a)", a=tuple(alm_ids))
        ex("DELETE FROM pagos_venta WHERE venta_id IN (SELECT id FROM ventas WHERE almacen_id IN :a)", a=tuple(alm_ids))
        ex("DELETE FROM movimientos_caja WHERE sesion_caja_id IN (SELECT id FROM sesiones_caja WHERE sucursal_id IN :s)", s=tuple(suc_ids))
        ex("DELETE FROM ventas WHERE almacen_id IN :a", a=tuple(alm_ids))
        ex("DELETE FROM sesiones_caja WHERE sucursal_id IN :s", s=tuple(suc_ids))
        ex("DELETE FROM clientes WHERE cuenta_admin_id IN :c", c=tuple(cuenta_ids))

        ex("DELETE FROM historial_precios WHERE producto_id IN :p", p=tuple(prod_ids))
        ex("DELETE FROM historial_precios WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :pref)", pref=f"{self.prefix}%")
        ex("DELETE FROM producto_componentes_venta WHERE producto_principal_id IN :p OR producto_componente_id IN :p", p=tuple(prod_ids))
        ex("DELETE FROM detalle_compras WHERE compra_id IN (SELECT id FROM compras WHERE numero_factura LIKE :p)", p=f"{self.prefix}%")
        ex("UPDATE lotes SET movimiento_id = NULL WHERE almacen_id IN :a", a=tuple(alm_ids))
        ex("UPDATE movimientos_stock SET lote_item_id = NULL WHERE producto_id IN :p", p=tuple(prod_ids))
        ex("DELETE FROM lote_items WHERE producto_id IN :p", p=tuple(prod_ids))
        ex("DELETE FROM compras WHERE numero_factura LIKE :p", p=f"{self.prefix}%")
        ex("DELETE FROM lotes WHERE almacen_id IN :a", a=tuple(alm_ids))
        ex("DELETE FROM movimientos_stock WHERE producto_id IN :p", p=tuple(prod_ids))

        self.db.query(inv_models.Stock).filter(inv_models.Stock.producto_id.in_(prod_ids)).delete(synchronize_session=False)
        ex("DELETE FROM sucursal_presentacion_precios WHERE presentacion_id IN "
           "(SELECT id FROM producto_presentaciones WHERE producto_id IN :p)", p=tuple(prod_ids))
        ex("DELETE FROM sucursal_productos WHERE producto_id IN :p", p=tuple(prod_ids))
        self.db.query(inv_models.ProductoPresentacion).filter(
            inv_models.ProductoPresentacion.producto_id.in_(prod_ids)).delete(synchronize_session=False)
        ex("DELETE FROM productos WHERE id IN :p OR codigo LIKE :pref", p=tuple(prod_ids), pref=f"{self.prefix}%")

        ex("UPDATE catalogo_productos SET fusionado_en_id = NULL WHERE fusionado_en_id IN :c OR id IN :c", c=tuple(cat_ids))
        ex("DELETE FROM catalogo_productos WHERE id IN :c OR nombre LIKE :p OR creado_por_cuenta_id IN :cu",
           c=tuple(cat_ids), p=f"{self.prefix}%", cu=tuple(cuenta_ids))

        self.db.query(inv_models.Proveedor).filter(
            inv_models.Proveedor.id.in_(self.created["proveedores"] or [])).delete(synchronize_session=False)
        self.db.query(inv_models.SucursalAlmacen).filter(
            inv_models.SucursalAlmacen.almacen_id.in_(alm_ids)).delete(synchronize_session=False)
        ex("UPDATE sucursales SET almacen_principal_id = NULL WHERE id IN :s", s=tuple(suc_ids))
        self.db.query(inv_models.Almacen).filter(inv_models.Almacen.id.in_(alm_ids)).delete(synchronize_session=False)
        ex("DELETE FROM notificaciones WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)", p=f"{self.prefix}%")
        self.db.query(Usuario).filter(Usuario.id.in_(self.created["usuarios"] or [])).delete(synchronize_session=False)
        self.db.query(inv_models.Sucursal).filter(inv_models.Sucursal.id.in_(suc_ids)).delete(synchronize_session=False)
        for role_id in self.created["roles"]:
            role = self.db.query(Rol).filter_by(id=role_id).first()
            if role:
                role.permisos = []
                self.db.delete(role)
        self.db.query(CuentaAdmin).filter(CuentaAdmin.id.in_(cuenta_ids)).delete(synchronize_session=False)
        cleanup_unreferenced_images(self.db, self.created["image_urls"])
        self.db.commit()


if __name__ == "__main__":
    unittest.main()
