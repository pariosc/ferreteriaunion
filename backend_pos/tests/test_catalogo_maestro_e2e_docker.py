"""QA end-to-end del Catálogo Maestro compartido (`/catalog/*`).

Funcionalidad nueva (uncommitted) sin cobertura HTTP real:
- Catálogo compartido entre cuentas admin: identidad común (nombre/marca/imagen/
  código de barras global); precios/costos/stock siguen siendo privados.
- Guardas de rol: `assert_admin` para lectura/vínculo, `assert_superadmin` para
  editar / imagen / fusionar / importar plantilla.
- Aislamiento tenant: un admin sólo vincula/importa productos de SU cuenta.
- Reglas: código de barras único entre `verificado`, índice único parcial
  `uq_productos_cuenta_catalogo_vinculado`, fusión que no colisiona por cuenta,
  propagación de nombre/imagen a los `productos` vinculados (`_sync_legacy_fields`).

Corre contra `TEST_API_BASE_URL` (por defecto http://127.0.0.1:8000, patrón del
repo; ver tests/test_sugerencia_pedido_docker.py). Se auto-limpia por prefijo.
"""
import io
import json
import os
import unittest
import uuid
from decimal import Decimal
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from openpyxl import Workbook, load_workbook
from PIL import Image
from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.modules.auth.models import CuentaAdmin, Permiso, Rol, Usuario
from app.modules.catalog.models import CatalogoProducto, ProveedorGlobal
from app.modules.inventory import models as inv_models
from app.modules.inventory.image_storage import cleanup_unreferenced_images


def _png_bytes(color=(200, 30, 30), size=(64, 48)):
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


class CatalogoMaestroE2ETests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QACAT_{uuid.uuid4().hex[:8]}"
        self.client = RealHttpClient()
        self.summary = {}
        self.created = {
            "cuentas": [], "sucursales": [], "almacenes": [],
            "productos": [], "usuarios": [], "roles": [], "catalogos": [], "image_urls": [],
        }
        self._setup_base_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("CATALOGO_MAESTRO_E2E_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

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

    def _mk_producto(self, cuenta, code, *, nombre=None, catalogo_id=None, esta_activo=True):
        prod = inv_models.Producto(
            cuenta_admin_id=cuenta.id,
            catalogo_producto_id=catalogo_id,
            codigo=f"{self.prefix}_{code}",
            nombre=nombre or f"{self.prefix} {code}",
            unidad="unidad",
            precio_compra=Decimal("2.00"),
            precio_venta=Decimal("10.00"),
            stock_minimo=Decimal("0"),
            controlar_stock=True,
            esta_activo=esta_activo,
            equivalencia_litros=Decimal("1"),
        )
        self.db.add(prod)
        self.db.flush()
        self.created["productos"].append(prod.id)
        return prod

    def _mk_catalogo(self, *, codigo=None, nombre=None, marca=None, barcode=None, estado="pendiente",
                     creado_por_cuenta_id=None, imagen_url=None):
        cat = CatalogoProducto(
            codigo=codigo or f"{self.prefix}-{uuid.uuid4().hex[:10]}".upper(),
            nombre=nombre or f"{self.prefix} CAT {uuid.uuid4().hex[:4]}",
            marca=marca,
            codigo_barras_global=barcode,
            imagen_url=imagen_url,
            estado=estado,
            esta_activo=estado != "inactivo",
            creado_por_cuenta_id=creado_por_cuenta_id,
        )
        self.db.add(cat)
        self.db.flush()
        self.created["catalogos"].append(cat.id)
        return cat

    def _setup_base_data(self):
        admin_role = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        if not admin_role:
            admin_role = self._mk_role("admin", ["inventario", "editar"])
        super_role = self.db.query(Rol).filter(Rol.nombre == "superadmin").first()
        self.assertIsNotNone(super_role, "El seed debe crear el rol superadmin")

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

        self.admin_a = Usuario(
            nombre_usuario=f"{self.prefix}_admin_a", correo=f"{self.prefix}_admin_a@example.test",
            password_hash=get_password_hash("secret"), rol_id=admin_role.id,
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True,
        )
        self.admin_b = Usuario(
            nombre_usuario=f"{self.prefix}_admin_b", correo=f"{self.prefix}_admin_b@example.test",
            password_hash=get_password_hash("secret"), rol_id=admin_role.id,
            cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.suc_b.id, esta_activo=True,
        )
        self.superadmin = Usuario(
            nombre_usuario=f"{self.prefix}_super", correo=f"{self.prefix}_super@example.test",
            password_hash=get_password_hash("secret"), rol_id=super_role.id,
            cuenta_admin_id=None, sucursal_id=None, esta_activo=True,
        )
        noadmin_role = self._mk_role(f"{self.prefix}_noadmin", ["dashboard"])
        self.user_noperm = Usuario(
            nombre_usuario=f"{self.prefix}_noperm", correo=f"{self.prefix}_noperm@example.test",
            password_hash=get_password_hash("secret"), rol_id=noadmin_role.id,
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.suc_a.id, esta_activo=True,
        )
        self.db.add_all([self.admin_a, self.admin_b, self.superadmin, self.user_noperm])
        self.db.flush()
        self.created["usuarios"].extend([
            self.admin_a.id, self.admin_b.id, self.superadmin.id, self.user_noperm.id,
        ])
        self.db.commit()

        self.h_a = self._token(self.admin_a)
        self.h_b = self._token(self.admin_b)
        self.h_super = self._token(self.superadmin)
        self.h_noperm = self._token(self.user_noperm)

    # ---------- helpers ----------

    def _list(self, headers=None, **params):
        qs = "&".join(f"{k}={v}" for k, v in params.items() if v is not None)
        return self.client.get(f"/catalog/productos{'?' + qs if qs else ''}", headers=headers or self.h_a)

    def _find(self, body, cat_id):
        return next((x for x in body if x["id"] == str(cat_id)), None)

    def _crear_catalogo_http(self, headers, **body):
        body.setdefault("codigo", f"{self.prefix}-{uuid.uuid4().hex[:10]}".upper())
        body.setdefault("nombre", f"{self.prefix} H {uuid.uuid4().hex[:4]}")
        res = self.client.post("/catalog/productos", headers=headers, json=body)
        if res.status_code == 201:
            self.created["catalogos"].append(res.json()["id"])
        return res

    def _xlsx(self, headers_row, data_rows):
        wb = Workbook()
        ws = wb.active
        ws.append(headers_row)
        for r in data_rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    # ---------- tests ----------

    def test_01_listado_es_compartido_y_filtra(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} Taladro Bosch", marca="Bosch",
                                barcode="7790001", creado_por_cuenta_id=self.cuenta_a.id)
        self._mk_producto(self.cuenta_a, "P01", catalogo_id=cat.id)
        inactivo = self._mk_catalogo(nombre=f"{self.prefix} Descontinuado", estado="inactivo",
                                     creado_por_cuenta_id=self.cuenta_a.id)
        verificado = self._mk_catalogo(nombre=f"{self.prefix} Verificado", estado="verificado",
                                       creado_por_cuenta_id=self.cuenta_a.id)
        self.db.commit()

        # admin_b (otra cuenta) ve el catálogo de admin_a -> es compartido.
        body_b = self._list(headers=self.h_b, q=self.prefix, limit=500).json()
        row = self._find(body_b, cat.id)
        self.assertIsNotNone(row, "el catálogo es compartido entre cuentas admin")
        self.assertEqual(row["total_vinculos"], 1)
        self.assertEqual(row["marca"], "Bosch")

        # filtro por marca y por código de barras
        self.assertIsNotNone(self._find(self._list(q="Bosch").json(), cat.id))
        self.assertIsNotNone(self._find(self._list(q="7790001").json(), cat.id))

        # filtro estado
        solo_ver = self._list(estado="verificado", q=self.prefix).json()
        self.assertIsNotNone(self._find(solo_ver, verificado.id))
        self.assertIsNone(self._find(solo_ver, cat.id))

        # incluir_inactivos
        self.assertIsNone(self._find(self._list(q=self.prefix, limit=500).json(), inactivo.id))
        self.assertIsNotNone(self._find(
            self._list(q=self.prefix, incluir_inactivos="true", limit=500).json(), inactivo.id))
        self.summary["listado"] = "compartido entre cuentas; filtros q/estado/incluir_inactivos OK"

    def test_02_obtener_y_404(self):
        cat = self._mk_catalogo(creado_por_cuenta_id=self.cuenta_a.id)
        self.db.commit()
        ok = self.client.get(f"/catalog/productos/{cat.id}", headers=self.h_a)
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["total_vinculos"], 0)
        miss = self.client.get(f"/catalog/productos/{uuid.uuid4()}", headers=self.h_a)
        self.assertEqual(miss.status_code, 404, miss.text)
        self.summary["obtener"] = "200 con total_vinculos; 404 inexistente"

    def test_03_crear_admin_fuerza_pendiente(self):
        res = self._crear_catalogo_http(
            self.h_a, nombre=f"{self.prefix} NuevoAdmin", marca="ACME",
            estado="verificado",  # el admin NO puede autoverificar
        )
        self.assertEqual(res.status_code, 201, res.text)
        body = res.json()
        self.assertEqual(body["estado"], "pendiente")
        self.assertEqual(body["creado_por_cuenta_id"], str(self.cuenta_a.id))
        self.assertEqual(body["creado_por_usuario_id"], str(self.admin_a.id))
        self.summary["crear_admin"] = "estado forzado a pendiente; creado_por_cuenta/usuario correctos"

    def test_04_crear_superadmin_respeta_estado(self):
        res = self._crear_catalogo_http(self.h_super, nombre=f"{self.prefix} SuperVerif", estado="verificado")
        self.assertEqual(res.status_code, 201, res.text)
        body = res.json()
        self.assertEqual(body["estado"], "verificado")
        self.assertTrue(body["esta_activo"])
        self.assertIsNone(body["creado_por_cuenta_id"])
        self.summary["crear_super"] = "estado verificado respetado; sin cuenta creadora"

    def test_05_codigo_barras_verificado_unico(self):
        r1 = self._crear_catalogo_http(self.h_super, nombre=f"{self.prefix} V1",
                                       codigo_barras_global="7790777", estado="verificado")
        self.assertEqual(r1.status_code, 201, r1.text)
        # otro verificado con el mismo barcode -> 409
        r2 = self._crear_catalogo_http(self.h_super, nombre=f"{self.prefix} V2",
                                       codigo_barras_global="7790777", estado="verificado")
        self.assertEqual(r2.status_code, 409, r2.text)
        # pendiente con el mismo barcode -> permitido (la regla sólo aplica a verificado)
        r3 = self._crear_catalogo_http(self.h_super, nombre=f"{self.prefix} P3",
                                       codigo_barras_global="7790777", estado="pendiente")
        self.assertEqual(r3.status_code, 201, r3.text)
        self.summary["barcode_unico"] = "duplicado verificado 409; pendiente permitido"

    def test_06_put_solo_superadmin_y_propaga(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} Original", creado_por_cuenta_id=self.cuenta_a.id)
        prod = self._mk_producto(self.cuenta_a, "P06", nombre=f"{self.prefix} Original", catalogo_id=cat.id)
        self.db.commit()

        deny = self.client.put(f"/catalog/productos/{cat.id}", headers=self.h_a,
                               json={"nombre": f"{self.prefix} Hackeado"})
        self.assertEqual(deny.status_code, 403, deny.text)

        ok = self.client.put(f"/catalog/productos/{cat.id}", headers=self.h_super,
                             json={"nombre": f"{self.prefix} Corregido", "marca": "Truper"})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.db.expire_all()
        refreshed = self.db.query(inv_models.Producto).get(prod.id)
        self.assertEqual(refreshed.nombre, f"{self.prefix} Corregido",
                         "PUT debe propagar el nombre a los productos vinculados (_sync_legacy_fields)")
        self.summary["put"] = "admin 403; superadmin 200 y propaga nombre a producto vinculado"

    def test_07_put_sobre_fusionado_409(self):
        destino = self._mk_catalogo(nombre=f"{self.prefix} Destino", estado="verificado",
                                    creado_por_cuenta_id=self.cuenta_a.id)
        origen = self._mk_catalogo(nombre=f"{self.prefix} Fusionado", creado_por_cuenta_id=self.cuenta_a.id)
        origen.fusionado_en_id = destino.id
        origen.estado = "inactivo"
        origen.esta_activo = False
        self.db.commit()
        res = self.client.put(f"/catalog/productos/{origen.id}", headers=self.h_super,
                              json={"nombre": f"{self.prefix} X"})
        self.assertEqual(res.status_code, 409, res.text)
        self.summary["put_fusionado"] = "409 al editar un catálogo fusionado"

    def test_08_put_inactivo_oculta(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} ParaInactivar", estado="verificado",
                                creado_por_cuenta_id=self.cuenta_a.id)
        self.db.commit()
        res = self.client.put(f"/catalog/productos/{cat.id}", headers=self.h_super, json={"estado": "inactivo"})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertFalse(res.json()["esta_activo"])
        self.assertIsNone(self._find(self._list(q=self.prefix, limit=500).json(), cat.id))
        self.summary["put_inactivo"] = "estado inactivo -> esta_activo False y oculto del listado"

    def test_09_imagen_solo_superadmin(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} ConImagen", estado="verificado",
                                creado_por_cuenta_id=self.cuenta_a.id)
        prod = self._mk_producto(self.cuenta_a, "P09", catalogo_id=cat.id)
        self.db.commit()

        deny = self.client.post_file(f"/catalog/productos/{cat.id}/imagen", "file",
                                     "x.png", _png_bytes(), "image/png", headers=self.h_a)
        self.assertEqual(deny.status_code, 403, deny.text)

        ok = self.client.post_file(f"/catalog/productos/{cat.id}/imagen", "file",
                                   "x.png", _png_bytes(), "image/png", headers=self.h_super)
        self.assertEqual(ok.status_code, 200, ok.text)
        url = ok.json()["imagen_url"]
        self.created["image_urls"].append(url)
        self.assertTrue(url.startswith("/static/productos/img-"), url)
        self.assertTrue(url.endswith(".webp"), url)
        self.db.expire_all()
        self.assertEqual(self.db.query(inv_models.Producto).get(prod.id).imagen_url, url,
                         "la imagen del catálogo se propaga al producto vinculado")
        self.summary["imagen"] = "admin 403; superadmin sube webp y propaga URL al producto"

    def test_09b_biblioteca_lista_reutiliza_y_respeta_permisos(self):
        source = self._mk_catalogo(
            nombre=f"{self.prefix} Biblioteca Fuente",
            marca="Truper",
            estado="verificado",
            creado_por_cuenta_id=self.cuenta_b.id,
        )
        self._mk_producto(self.cuenta_b, "LIBSRC", catalogo_id=source.id)
        target = self._mk_catalogo(
            nombre=f"{self.prefix} Biblioteca Destino",
            estado="pendiente",
            creado_por_cuenta_id=self.cuenta_a.id,
        )
        target_product = self._mk_producto(self.cuenta_a, "LIBDST", catalogo_id=target.id)
        target_product_b = self._mk_producto(self.cuenta_b, "LIBDSTB", catalogo_id=target.id)
        private_b = self._mk_producto(
            self.cuenta_b,
            "LIBPRIVATE",
            nombre=f"{self.prefix} Privada B",
            catalogo_id=None,
        )
        private_b.imagen_url = "/static/productos/qa-private-b.webp"
        self.db.commit()

        uploaded = self.client.post_file(
            f"/catalog/productos/{source.id}/imagen",
            "file",
            "library.png",
            _png_bytes(color=(25, 115, 205)),
            "image/png",
            headers=self.h_super,
        )
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        shared_url = uploaded.json()["imagen_url"]
        self.created["image_urls"].append(shared_url)

        listed = self.client.get(
            f"/catalog/imagenes?q={self.prefix}%20Biblioteca%20Fuente",
            headers=self.h_a,
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        matching = [item for item in listed.json()["items"] if item["imagen_url"] == shared_url]
        self.assertEqual(len(matching), 1, listed.text)
        self.assertEqual(matching[0]["origen"], "catalogo")

        hidden = self.client.get(
            f"/catalog/imagenes?q={self.prefix}%20Privada%20B",
            headers=self.h_a,
        )
        self.assertEqual(hidden.status_code, 200, hidden.text)
        self.assertEqual(hidden.json()["items"], [], hidden.text)

        assigned = self.client.put(
            f"/inventory/productos/{target_product.id}/imagen-existente",
            headers=self.h_a,
            json={"imagen_url": shared_url},
        )
        self.assertEqual(assigned.status_code, 200, assigned.text)
        self.db.expire_all()
        self.assertEqual(self.db.get(CatalogoProducto, target.id).imagen_url, shared_url)
        self.assertEqual(self.db.get(inv_models.Producto, target_product.id).imagen_url, shared_url)
        self.assertEqual(self.db.get(inv_models.Producto, target_product_b.id).imagen_url, shared_url)

        denied = self.client.put(
            f"/inventory/productos/{self.db.query(inv_models.Producto).filter(inv_models.Producto.catalogo_producto_id == source.id).first().id}/imagen-existente",
            headers=self.h_b,
            json={"imagen_url": shared_url},
        )
        self.assertEqual(denied.status_code, 403, denied.text)
        self.summary["biblioteca"] = "lista única, oculta imágenes privadas y reutiliza sin duplicar archivo"

    def test_10_vincular(self):
        cat_y = self._mk_catalogo(nombre=f"{self.prefix} Comun Y", marca="Stanley",
                                  imagen_url="/static/productos/y.webp", estado="verificado",
                                  creado_por_cuenta_id=self.cuenta_b.id)
        cat_inactivo = self._mk_catalogo(nombre=f"{self.prefix} Inact", estado="inactivo",
                                         creado_por_cuenta_id=self.cuenta_b.id)
        # producto propio de A con su catálogo autogenerado
        auto = self._mk_catalogo(nombre=f"{self.prefix} Auto A", creado_por_cuenta_id=self.cuenta_a.id)
        prod_a = self._mk_producto(self.cuenta_a, "P10A", nombre=f"{self.prefix} Auto A", catalogo_id=auto.id)
        prod_a2 = self._mk_producto(self.cuenta_a, "P10A2", catalogo_id=self._mk_catalogo(
            creado_por_cuenta_id=self.cuenta_a.id).id)
        prod_b = self._mk_producto(self.cuenta_b, "P10B", catalogo_id=self._mk_catalogo(
            creado_por_cuenta_id=self.cuenta_b.id).id)
        self.db.commit()

        # éxito: A vincula su producto al catálogo común Y
        ok = self.client.post(f"/catalog/productos/{cat_y.id}/vincular", headers=self.h_a,
                              json={"producto_id": str(prod_a.id)})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.db.expire_all()
        r = self.db.query(inv_models.Producto).get(prod_a.id)
        self.assertEqual(str(r.catalogo_producto_id), str(cat_y.id))
        self.assertEqual(r.nombre, cat_y.nombre)
        self.assertEqual(r.imagen_url, cat_y.imagen_url)

        # A no puede vincular un producto de la cuenta B -> 403
        cross = self.client.post(f"/catalog/productos/{cat_y.id}/vincular", headers=self.h_a,
                                 json={"producto_id": str(prod_b.id)})
        self.assertEqual(cross.status_code, 403, cross.text)

        # segundo producto de A al MISMO catálogo -> 409 (regla + índice único parcial)
        dup = self.client.post(f"/catalog/productos/{cat_y.id}/vincular", headers=self.h_a,
                               json={"producto_id": str(prod_a2.id)})
        self.assertEqual(dup.status_code, 409, dup.text)

        # catálogo inactivo -> 404
        inact = self.client.post(f"/catalog/productos/{cat_inactivo.id}/vincular", headers=self.h_a,
                                 json={"producto_id": str(prod_a2.id)})
        self.assertEqual(inact.status_code, 404, inact.text)
        self.summary["vincular"] = "éxito propaga identidad; cross-tenant 403; duplicado 409; inactivo 404"

    def test_11_fusionar(self):
        deny = self.client.post("/catalog/productos/fusionar", headers=self.h_a,
                                json={"origen_id": str(uuid.uuid4()), "destino_id": str(uuid.uuid4())})
        self.assertEqual(deny.status_code, 403, deny.text)

        destino = self._mk_catalogo(nombre=f"{self.prefix} Keep", marca="Real",
                                    imagen_url="/static/productos/keep.webp", estado="verificado",
                                    creado_por_cuenta_id=self.cuenta_a.id)
        origen = self._mk_catalogo(nombre=f"{self.prefix} Dupe", estado="pendiente",
                                   creado_por_cuenta_id=self.cuenta_b.id)
        p_dst = self._mk_producto(self.cuenta_a, "P11DST", catalogo_id=destino.id)
        p_src = self._mk_producto(self.cuenta_b, "P11SRC", nombre=f"{self.prefix} Dupe", catalogo_id=origen.id)
        self.db.commit()

        same = self.client.post("/catalog/productos/fusionar", headers=self.h_super,
                                json={"origen_id": str(origen.id), "destino_id": str(origen.id)})
        self.assertEqual(same.status_code, 400, same.text)

        ok = self.client.post("/catalog/productos/fusionar", headers=self.h_super,
                              json={"origen_id": str(origen.id), "destino_id": str(destino.id)})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["fusionados"], 1)
        self.db.expire_all()
        moved = self.db.query(inv_models.Producto).get(p_src.id)
        self.assertEqual(str(moved.catalogo_producto_id), str(destino.id))
        self.assertEqual(moved.nombre, destino.nombre)
        self.assertEqual(moved.imagen_url, destino.imagen_url)
        o = self.db.query(CatalogoProducto).get(origen.id)
        self.assertEqual(o.estado, "inactivo")
        self.assertFalse(o.esta_activo)
        self.assertEqual(str(o.fusionado_en_id), str(destino.id))

        # re-fusionar el origen ya inactivo -> 409
        again = self.client.post("/catalog/productos/fusionar", headers=self.h_super,
                                 json={"origen_id": str(origen.id), "destino_id": str(destino.id)})
        self.assertEqual(again.status_code, 409, again.text)
        self.summary["fusionar"] = "admin 403; mismo id 400; éxito repunta vínculos + inactiva origen; re-fusión 409"

    def test_12_fusionar_colision_por_cuenta(self):
        destino = self._mk_catalogo(nombre=f"{self.prefix} FD", estado="verificado",
                                    creado_por_cuenta_id=self.cuenta_a.id)
        origen = self._mk_catalogo(nombre=f"{self.prefix} FO", creado_por_cuenta_id=self.cuenta_a.id)
        # la MISMA cuenta A tiene un producto en cada registro
        self._mk_producto(self.cuenta_a, "P12D", catalogo_id=destino.id)
        self._mk_producto(self.cuenta_a, "P12O", catalogo_id=origen.id)
        self.db.commit()
        res = self.client.post("/catalog/productos/fusionar", headers=self.h_super,
                               json={"origen_id": str(origen.id), "destino_id": str(destino.id)})
        self.assertEqual(res.status_code, 409, res.text)
        self.assertIn("cuenta", res.json()["detail"].lower())
        self.summary["fusionar_colision"] = "409 si una cuenta tiene productos en ambos registros"

    def test_13_plantilla_solo_superadmin(self):
        self.assertEqual(self.client.get("/catalog/productos/plantilla", headers=self.h_a).status_code, 403)
        ok = self.client.get("/catalog/productos/plantilla", headers=self.h_super)
        self.assertEqual(ok.status_code, 200, ok.text)
        wb = load_workbook(io.BytesIO(ok.content))
        catalogo = wb["Catalogo"]
        headers = {cell.value: cell for cell in catalogo[1]}
        self.assertNotIn("id", headers)
        self.assertEqual(headers["codigo"].fill.fgColor.rgb, "00DC2626")
        self.assertIn("OBLIGATORIO", headers["codigo"].comment.text)
        self.assertEqual(headers["nombre"].fill.fgColor.rgb, "00DC2626")
        self.assertIn("OBLIGATORIO", headers["nombre"].comment.text)
        self.assertEqual(headers["marca"].fill.fgColor.rgb, "002563EB")
        self.assertIn("OPCIONAL", headers["marca"].comment.text)
        self.assertGreaterEqual(len(catalogo.data_validations.dataValidation), 1)
        self.assertIn("ROJO = obligatorio", "\n".join(
            str(cell.value or "")
            for row in wb["Instrucciones"].iter_rows()
            for cell in row
        ))
        self.summary["plantilla"] = "admin 403; superadmin 200; obligatorio/opcional y lista de estado visibles"

    def test_14_importar_plantilla(self):
        deny = self.client.post_file("/catalog/productos/importar", "file", "x.xlsx",
                                     b"no-es-excel", "application/octet-stream", headers=self.h_a)
        self.assertEqual(deny.status_code, 403, deny.text)

        headers_row = ["codigo", "nombre", "marca", "descripcion", "codigo_barras_global", "imagen_url", "estado"]
        existente = self._mk_catalogo(codigo=f"{self.prefix}-EXISTENTE", nombre=f"{self.prefix} Preexiste", creado_por_cuenta_id=self.cuenta_a.id)
        prod_link = self._mk_producto(self.cuenta_a, "P14", nombre=f"{self.prefix} Preexiste",
                                      catalogo_id=existente.id)
        self.db.commit()
        rows = [
            [f"{self.prefix}-NUEVO", f"{self.prefix} ImpNuevo", "MarcaX", "desc", "", "", "pendiente"],
            [existente.codigo, f"{self.prefix} ImpEditado", "MarcaY", "", "", "", "verificado"],
            [f"{self.prefix}-MALO", f"{self.prefix} ImpMala", "", "", "", "", "estado-invalido"],
            ["PROD-001", "Ejemplo producto", "", "", "", "", "pendiente"],
        ]
        xlsx = self._xlsx(headers_row, rows)
        res = self.client.post_file("/catalog/productos/importar", "file", "catalogo.xlsx", xlsx,
                                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    headers=self.h_super)
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["creados"], 1, body)
        self.assertEqual(body["actualizados"], 1, body)
        self.assertGreaterEqual(body["total_errores"], 1, body)

        self.db.expire_all()
        self.assertEqual(self.db.query(inv_models.Producto).get(prod_link.id).nombre,
                         f"{self.prefix} ImpEditado", "import actualiza y propaga el nombre común")
        creado = self.db.query(CatalogoProducto).filter(
            CatalogoProducto.nombre == f"{self.prefix} ImpNuevo").first()
        self.assertIsNotNone(creado)
        self.created["catalogos"].append(creado.id)
        self.summary["importar"] = "admin 403; 1 creado + 1 actualizado (propaga) + fila inválida a errores; Ejemplo ignorado"

    def test_15_exportar_configuracion_cuenta_scoped(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} ExpComun", marca="M", creado_por_cuenta_id=self.cuenta_a.id)
        pa = self._mk_producto(self.cuenta_a, "PEA", catalogo_id=cat.id)
        pb = self._mk_producto(self.cuenta_b, "PEB", catalogo_id=self._mk_catalogo(
            creado_por_cuenta_id=self.cuenta_b.id).id)
        self.db.commit()
        res = self.client.get("/catalog/mi-cuenta/exportar-configuracion", headers=self.h_a)
        self.assertEqual(res.status_code, 200, res.text)
        ws = load_workbook(io.BytesIO(res.content)).active
        headers_row = [str(c.value or "") for c in ws[1]]
        self.assertIn("nombre_comun_SOLO_LECTURA", headers_row)
        self.assertIn("precio_venta", headers_row)
        ids_col = headers_row.index("producto_id")
        exported_ids = {ws.cell(row=r, column=ids_col + 1).value for r in range(2, ws.max_row + 1)}
        self.assertIn(str(pa.id), exported_ids)
        self.assertNotIn(str(pb.id), exported_ids, "el export sólo incluye productos de la cuenta del usuario")
        self.summary["exportar"] = "xlsx con columnas comunes SOLO_LECTURA; scoped a la cuenta propia"

    def test_16_importar_configuracion_privada_scoped(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} CfgComun", creado_por_cuenta_id=self.cuenta_a.id)
        pa = self._mk_producto(self.cuenta_a, "PCA", nombre=f"{self.prefix} CfgComun", catalogo_id=cat.id)
        pb = self._mk_producto(self.cuenta_b, "PCB", catalogo_id=self._mk_catalogo(
            creado_por_cuenta_id=self.cuenta_b.id).id)
        self.db.commit()
        nombre_original = pa.nombre

        headers_row = ["producto_id", "codigo_interno", "precio_venta", "stock_minimo",
                       "controlar_stock", "esta_activo"]
        rows = [
            [str(pa.id), f"{self.prefix}_PCA_NEW", 33.5, 7, "true", "true"],
            [str(pb.id), f"{self.prefix}_HACK", 999, 1, "true", "true"],  # de otra cuenta -> error
        ]
        xlsx = self._xlsx(headers_row, rows)
        res = self.client.post_file("/catalog/mi-cuenta/importar-configuracion", "file", "cfg.xlsx", xlsx,
                                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    headers=self.h_a)
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["actualizados"], 1, body)
        self.assertGreaterEqual(body["total_errores"], 1, body)

        self.db.expire_all()
        ra = self.db.query(inv_models.Producto).get(pa.id)
        self.assertEqual(ra.codigo, f"{self.prefix}_PCA_NEW")
        self.assertEqual(float(ra.precio_venta), 33.5)
        self.assertEqual(ra.nombre, nombre_original, "el import privado NO toca el nombre común")
        rb = self.db.query(inv_models.Producto).get(pb.id)
        self.assertNotEqual(float(rb.precio_venta), 999.0, "no debe mutar productos de otra cuenta")
        self.summary["importar_config"] = "campos privados aplicados a la cuenta propia; producto ajeno -> error, sin mutar"

    def test_17_guardas_auth(self):
        self.assertIn(self.client.get("/catalog/productos").status_code, (401, 403))
        self.assertEqual(self._list(headers=self.h_noperm).status_code, 403)
        self.summary["guardas"] = "sin token 401/403; no-admin 403 (assert_admin)"

    def test_18_disponibles_excluye_vinculados_y_descartados(self):
        libre = self._mk_catalogo(nombre=f"{self.prefix} Libre", creado_por_cuenta_id=self.cuenta_a.id)
        vinculado = self._mk_catalogo(nombre=f"{self.prefix} YaVinculado", creado_por_cuenta_id=self.cuenta_a.id)
        self._mk_producto(self.cuenta_a, "VINC", catalogo_id=vinculado.id)
        self.db.commit()

        body_a = self.client.get(f"/catalog/productos/disponibles?q={self.prefix}&limit=500", headers=self.h_a).json()
        self.assertIsNotNone(self._find(body_a, libre.id))
        self.assertIsNone(self._find(body_a, vinculado.id), "un catálogo ya vinculado en esta cuenta no debe ofrecerse de nuevo")

        # Descartar oculta del listado de disponibles, pero no afecta a otras cuentas.
        res = self.client.post("/catalog/productos/descartar", headers=self.h_a,
                                json={"catalogo_producto_ids": [str(libre.id)]})
        self.assertEqual(res.status_code, 204, res.text)
        body_a2 = self.client.get(f"/catalog/productos/disponibles?q={self.prefix}&limit=500", headers=self.h_a).json()
        self.assertIsNone(self._find(body_a2, libre.id))
        body_b = self.client.get(f"/catalog/productos/disponibles?q={self.prefix}&limit=500", headers=self.h_b).json()
        self.assertIsNotNone(self._find(body_b, libre.id), "el descarte es por cuenta, no global")

        descartados = self.client.get("/catalog/productos/descartados", headers=self.h_a).json()
        self.assertTrue(any(d["catalogo_producto_id"] == str(libre.id) for d in descartados))

        # Deshacer el descarte lo vuelve a ofrecer.
        undo = self.client.request("DELETE", f"/catalog/productos/descartados/{libre.id}", headers=self.h_a)
        self.assertEqual(undo.status_code, 204, undo.text)
        body_a3 = self.client.get(f"/catalog/productos/disponibles?q={self.prefix}&limit=500", headers=self.h_a).json()
        self.assertIsNotNone(self._find(body_a3, libre.id))
        self.summary["disponibles"] = "excluye vinculados; descarte es por cuenta y se puede deshacer"

    def test_19_traer_crea_producto_local_activo_con_presentacion_base(self):
        cat = self._mk_catalogo(nombre=f"{self.prefix} ParaTraer", marca="ACME",
                                creado_por_cuenta_id=self.cuenta_a.id)
        self.db.commit()

        res = self.client.post("/catalog/productos/traer", headers=self.h_a,
                                json={"catalogo_producto_ids": [str(cat.id)]})
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["creados"], 1)
        self.assertEqual(body["omitidos"], 0)

        self.db.expire_all()
        nuevo = self.db.query(inv_models.Producto).filter(
            inv_models.Producto.cuenta_admin_id == self.cuenta_a.id,
            inv_models.Producto.catalogo_producto_id == cat.id,
        ).first()
        self.assertIsNotNone(nuevo, "traer debe crear el producto local")
        self.created["productos"].append(nuevo.id)
        self.assertTrue(nuevo.esta_activo, "debe nacer activo, listo para operar en POS/Operaciones")
        self.assertEqual(nuevo.nombre, cat.nombre)
        self.assertEqual(nuevo.marca, "ACME")
        self.assertEqual(float(nuevo.precio_compra), 0.0)
        self.assertEqual(float(nuevo.precio_venta), 0.0)

        # Sin una presentación base, el producto no aparece operable en POS/Operaciones
        # aunque esta_activo sea true (ver traer_catalogo_productos, que ahora llama a
        # _ensure_producto_comercial_defaults igual que el alta manual).
        base = self.db.query(inv_models.ProductoPresentacion).filter(
            inv_models.ProductoPresentacion.producto_id == nuevo.id,
            inv_models.ProductoPresentacion.es_base == True,
        ).first()
        self.assertIsNotNone(base, "traer debe crear la presentación base (unidad)")
        self.assertTrue(base.esta_activo)
        self.assertEqual(base.nombre, nuevo.unidad or "unidad")

        # Repetir el mismo catálogo no duplica: se cuenta como omitido.
        res2 = self.client.post("/catalog/productos/traer", headers=self.h_a,
                                json={"catalogo_producto_ids": [str(cat.id)]})
        self.assertEqual(res2.status_code, 200, res2.text)
        self.assertEqual(res2.json()["creados"], 0)
        self.assertEqual(res2.json()["omitidos"], 1)
        self.summary["traer"] = "crea producto local activo con presentación base; repetir el mismo catálogo se omite"

    def test_20_traer_preselecciona_proveedor_por_nombre(self):
        proveedor_global = ProveedorGlobal(codigo=f"{self.prefix}-PG", nombre=f"{self.prefix} Distribuidora", esta_activo=True)
        self.db.add(proveedor_global)
        self.db.flush()
        proveedor_local = inv_models.Proveedor(
            cuenta_admin_id=self.cuenta_a.id, nombre=f"{self.prefix} Distribuidora", esta_activo=True,
        )
        self.db.add(proveedor_local)
        self.db.flush()
        cat = self._mk_catalogo(nombre=f"{self.prefix} ConProveedor", creado_por_cuenta_id=self.cuenta_a.id)
        cat.proveedor_global_id = proveedor_global.id
        self.db.commit()

        res = self.client.post("/catalog/productos/traer", headers=self.h_a,
                                json={"catalogo_producto_ids": [str(cat.id)]})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["creados"], 1)

        self.db.expire_all()
        nuevo = self.db.query(inv_models.Producto).filter(
            inv_models.Producto.cuenta_admin_id == self.cuenta_a.id,
            inv_models.Producto.catalogo_producto_id == cat.id,
        ).first()
        self.assertIsNotNone(nuevo)
        self.created["productos"].append(nuevo.id)
        self.assertEqual(nuevo.proveedor_id, proveedor_local.id, "coincide por nombre -> se preselecciona sin click extra")
        relacion = self.db.query(inv_models.ProductoProveedor).filter_by(
            producto_id=nuevo.id, proveedor_id=proveedor_local.id,
        ).first()
        self.assertIsNotNone(relacion)
        self.assertTrue(relacion.es_principal)
        self.summary["traer_proveedor"] = "proveedor local con mismo nombre queda preseleccionado como principal"

    def test_21_traer_crea_proveedor_local_si_no_existe(self):
        proveedor_global = ProveedorGlobal(codigo=f"{self.prefix}-PG2", nombre=f"{self.prefix} Mayorista Nuevo", esta_activo=True)
        self.db.add(proveedor_global)
        self.db.flush()
        cat = self._mk_catalogo(nombre=f"{self.prefix} SinProveedorLocal", creado_por_cuenta_id=self.cuenta_a.id)
        cat.proveedor_global_id = proveedor_global.id
        self.db.commit()

        self.assertIsNone(
            self.db.query(inv_models.Proveedor).filter(
                inv_models.Proveedor.cuenta_admin_id == self.cuenta_a.id,
                inv_models.Proveedor.nombre == proveedor_global.nombre,
            ).first(),
            "precondición: todavía no existe ese proveedor en la cuenta",
        )

        res = self.client.post("/catalog/productos/traer", headers=self.h_a,
                                json={"catalogo_producto_ids": [str(cat.id)]})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["creados"], 1)

        self.db.expire_all()
        proveedor_creado = self.db.query(inv_models.Proveedor).filter(
            inv_models.Proveedor.cuenta_admin_id == self.cuenta_a.id,
            inv_models.Proveedor.nombre == proveedor_global.nombre,
        ).first()
        self.assertIsNotNone(proveedor_creado, "debe autocrearse el proveedor local, igual que la categoría")
        self.assertTrue(proveedor_creado.esta_activo)

        nuevo = self.db.query(inv_models.Producto).filter(
            inv_models.Producto.cuenta_admin_id == self.cuenta_a.id,
            inv_models.Producto.catalogo_producto_id == cat.id,
        ).first()
        self.created["productos"].append(nuevo.id)
        self.assertEqual(nuevo.proveedor_id, proveedor_creado.id)

        # Traer un segundo producto con el mismo proveedor referencial no duplica el proveedor.
        cat2 = self._mk_catalogo(nombre=f"{self.prefix} SinProveedorLocal2", creado_por_cuenta_id=self.cuenta_a.id)
        cat2.proveedor_global_id = proveedor_global.id
        self.db.commit()
        res2 = self.client.post("/catalog/productos/traer", headers=self.h_a,
                                json={"catalogo_producto_ids": [str(cat2.id)]})
        self.assertEqual(res2.status_code, 200, res2.text)
        nuevo2 = self.db.query(inv_models.Producto).filter(
            inv_models.Producto.cuenta_admin_id == self.cuenta_a.id,
            inv_models.Producto.catalogo_producto_id == cat2.id,
        ).first()
        self.created["productos"].append(nuevo2.id)
        self.assertEqual(nuevo2.proveedor_id, proveedor_creado.id, "reutiliza el proveedor recién creado, no duplica")
        total = self.db.query(inv_models.Proveedor).filter(
            inv_models.Proveedor.cuenta_admin_id == self.cuenta_a.id,
            inv_models.Proveedor.nombre == proveedor_global.nombre,
        ).count()
        self.assertEqual(total, 1)
        self.summary["traer_proveedor_autocreado"] = "proveedor local se autocrea y se reutiliza sin duplicar"

    # ---------- cleanup ----------

    def _cleanup(self):
        self.db.rollback()
        prod_ids = self.created["productos"] or ["00000000-0000-0000-0000-000000000000"]
        cat_ids = self.created["catalogos"] or ["00000000-0000-0000-0000-000000000000"]
        cuenta_ids = self.created["cuentas"] or ["00000000-0000-0000-0000-000000000000"]

        self.db.query(inv_models.ProductoPresentacion).filter(
            inv_models.ProductoPresentacion.producto_id.in_(prod_ids)).delete(synchronize_session=False)
        self.db.query(inv_models.Producto).filter(
            inv_models.Producto.id.in_(prod_ids)).delete(synchronize_session=False)
        # también cualquier producto huérfano creado por el import (por prefijo de código)
        self.db.execute(text("DELETE FROM productos WHERE codigo LIKE :p"), {"p": f"{self.prefix}%"})

        # Proveedores locales creados por test_20 (recién ahora que ningún producto los referencia).
        self.db.execute(text("DELETE FROM proveedores WHERE cuenta_admin_id IN :cu"), {"cu": tuple(cuenta_ids)})
        self.db.execute(text("DELETE FROM proveedores_globales WHERE nombre LIKE :p"), {"p": f"{self.prefix}%"})

        # catálogos: primero soltar la auto-referencia de fusión, luego borrar por id + prefijo
        self.db.execute(text(
            "UPDATE catalogo_productos SET fusionado_en_id = NULL "
            "WHERE fusionado_en_id IN :c OR id IN :c"), {"c": tuple(cat_ids)})
        self.db.execute(text(
            "DELETE FROM catalogo_productos WHERE id IN :c OR nombre LIKE :p OR "
            "creado_por_cuenta_id IN :cu"),
            {"c": tuple(cat_ids), "p": f"{self.prefix}%",
             "cu": tuple(self.created["cuentas"] or ["00000000-0000-0000-0000-000000000000"])})

        self.db.execute(text("DELETE FROM notificaciones WHERE usuario_id IN "
                             "(SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"),
                        {"p": f"{self.prefix}%"})
        self.db.query(Usuario).filter(Usuario.id.in_(self.created["usuarios"] or [])).delete(synchronize_session=False)
        self.db.query(inv_models.Sucursal).filter(
            inv_models.Sucursal.id.in_(self.created["sucursales"] or [])).delete(synchronize_session=False)
        for role_id in self.created["roles"]:
            role = self.db.query(Rol).filter_by(id=role_id).first()
            if role:
                role.permisos = []
                self.db.delete(role)
        self.db.query(CuentaAdmin).filter(
            CuentaAdmin.id.in_(self.created["cuentas"] or [])).delete(synchronize_session=False)
        cleanup_unreferenced_images(self.db, self.created["image_urls"])
        self.db.commit()


if __name__ == "__main__":
    unittest.main()
