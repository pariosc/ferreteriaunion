import json
import unittest
from decimal import Decimal
from uuid import uuid4
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pyotp
from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.modules.auth.models import Rol, Usuario


class HttpResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text

    def json(self):
        return json.loads(self.text) if self.text else None


class RealHttpClient:
    def __init__(self, base_url="http://127.0.0.1:8000"):
        self.base_url = base_url.rstrip("/")

    def request(self, method, path, headers=None, json_body=None, form_body=None):
        data = None
        req_headers = dict(headers or {})
        if json_body is not None:
            req_headers["Content-Type"] = "application/json"
            data = json.dumps(json_body).encode("utf-8")
        elif form_body is not None:
            req_headers["Content-Type"] = "application/x-www-form-urlencoded"
            from urllib.parse import urlencode
            data = urlencode(form_body).encode("utf-8")
        req = Request(f"{self.base_url}{path}", data=data, headers=req_headers, method=method)
        try:
            with urlopen(req, timeout=30) as resp:
                return HttpResponse(resp.status, resp.read().decode("utf-8"))
        except HTTPError as exc:
            return HttpResponse(exc.code, exc.read().decode("utf-8"))

    def post(self, path, headers=None, json=None, form=None):
        return self.request("POST", path, headers=headers, json_body=json, form_body=form)

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)

    def delete(self, path, headers=None):
        return self.request("DELETE", path, headers=headers)


class SuperadminSeguridadDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QASEC_{uuid4().hex[:10]}"
        self.client = RealHttpClient()
        self.summary = {}

        self.superadmin_rol = self.db.query(Rol).filter(Rol.nombre == "superadmin").first()
        self.assertIsNotNone(self.superadmin_rol, "rol superadmin no seedeado")

        self.password = "Sup3rSecret!"
        self.usuario = Usuario(
            nombre_usuario=f"{self.prefix}_sa",
            correo=f"{self.prefix}_sa@example.test",
            password_hash=get_password_hash(self.password),
            rol_id=self.superadmin_rol.id,
            cuenta_admin_id=None,
            esta_activo=True,
        )
        self.db.add(self.usuario)
        self.db.commit()
        self.headers = {"Authorization": f"Bearer {create_access_token({'sub': str(self.usuario.id)})}"}

        # Segundo superadmin, usado como "operador" en el test de sesiones: evita que
        # cerrar la sesion de self.usuario tambien invalide el propio token del que la cierra
        # (el fingerprint de dispositivo es por usuario_id+ip+user-agent, y en estos tests
        # todas las requests comparten IP/user-agent).
        self.operador = Usuario(
            nombre_usuario=f"{self.prefix}_op",
            correo=f"{self.prefix}_op@example.test",
            password_hash=get_password_hash("OperadorSecret1"),
            rol_id=self.superadmin_rol.id,
            cuenta_admin_id=None,
            esta_activo=True,
        )
        self.db.add(self.operador)
        self.db.commit()
        self.headers_operador = {"Authorization": f"Bearer {create_access_token({'sub': str(self.operador.id)})}"}

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()
            print("SUPERADMIN_SEGURIDAD_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

    def _cleanup(self):
        self.db.rollback()
        self.db.execute(text("DELETE FROM notificaciones WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": f"{self.prefix}%"})
        self.db.query(Usuario).filter(Usuario.nombre_usuario.like(f"{self.prefix}%")).delete(synchronize_session=False)
        self.db.execute(text("""
            UPDATE configuracion_sistema SET valor = '[]'
            WHERE clave IN ('SUPERADMIN_SECURITY_DEVICES', 'SUPERADMIN_REVOKED_SECURITY_DEVICES')
              AND valor LIKE :p
        """), {"p": f"%{self.prefix}%"})
        self.db.commit()

    def _login(self, username, password, totp_codigo=None):
        form = {"username": username, "password": password}
        if totp_codigo:
            form["totp_codigo"] = totp_codigo
        return self.client.post("/auth/login", form=form)

    # ---------- 2FA ----------

    def test_01_2fa_enrollment_login_enforcement_and_backup_codes(self):
        estado = self.client.get("/superadmin/seguridad/2fa/estado", headers=self.headers)
        self.assertEqual(estado.status_code, 200, estado.text)
        self.assertFalse(estado.json()["habilitado"])

        iniciar = self.client.post("/superadmin/seguridad/2fa/iniciar", headers=self.headers)
        self.assertEqual(iniciar.status_code, 200, iniciar.text)
        data = iniciar.json()
        secret = data["secret"]
        self.assertIn("otpauth://", data["otpauth_uri"])
        self.assertIn("<svg", data["qr_svg"])

        codigo_valido = pyotp.TOTP(secret).now()
        activar = self.client.post("/superadmin/seguridad/2fa/activar", headers=self.headers, json={"codigo": codigo_valido})
        self.assertEqual(activar.status_code, 200, activar.text)
        backup_codes = activar.json()["codigos_respaldo"]
        self.assertEqual(len(backup_codes), 8)

        estado2 = self.client.get("/superadmin/seguridad/2fa/estado", headers=self.headers)
        self.assertTrue(estado2.json()["habilitado"])

        # Login sin código -> debe pedir 2FA, sin emitir tokens
        sin_codigo = self._login(self.usuario.nombre_usuario, self.password)
        self.assertEqual(sin_codigo.status_code, 200, sin_codigo.text)
        self.assertTrue(sin_codigo.json().get("requiere_2fa"))
        self.assertNotIn("access_token", sin_codigo.json())

        # Login con código incorrecto -> 401
        malo = self._login(self.usuario.nombre_usuario, self.password, totp_codigo="000000")
        self.assertEqual(malo.status_code, 401, malo.text)

        # Login con código TOTP correcto -> tokens
        self.db.expire_all()
        codigo_actual = pyotp.TOTP(secret).now()
        ok = self._login(self.usuario.nombre_usuario, self.password, totp_codigo=codigo_actual)
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertIn("access_token", ok.json())

        # Login con un código de respaldo -> también funciona, y se consume
        backup = backup_codes[0]
        ok_backup = self._login(self.usuario.nombre_usuario, self.password, totp_codigo=backup)
        self.assertEqual(ok_backup.status_code, 200, ok_backup.text)
        self.assertIn("access_token", ok_backup.json())

        reuse_backup = self._login(self.usuario.nombre_usuario, self.password, totp_codigo=backup)
        self.assertEqual(reuse_backup.status_code, 401, "un codigo de respaldo ya usado no debe volver a servir")

        # Desactivar exige código válido
        sin_codigo_desactivar = self.client.post("/superadmin/seguridad/2fa/desactivar", headers=self.headers, json={"codigo": "000000"})
        self.assertEqual(sin_codigo_desactivar.status_code, 400, sin_codigo_desactivar.text)

        codigo_actual2 = pyotp.TOTP(secret).now()
        desactivar = self.client.post("/superadmin/seguridad/2fa/desactivar", headers=self.headers, json={"codigo": codigo_actual2})
        self.assertEqual(desactivar.status_code, 200, desactivar.text)

        estado3 = self.client.get("/superadmin/seguridad/2fa/estado", headers=self.headers)
        self.assertFalse(estado3.json()["habilitado"])

        login_normal = self._login(self.usuario.nombre_usuario, self.password)
        self.assertEqual(login_normal.status_code, 200, login_normal.text)
        self.assertIn("access_token", login_normal.json())

        self.summary["2fa"] = "enrolamiento, login con TOTP, codigo de respaldo de un solo uso y desactivacion, todo OK"

    # ---------- Recuperación de acceso ----------

    def test_02_recuperacion_genera_password_temporal_y_fuerza_cambio(self):
        admin_rol = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        self.assertIsNotNone(admin_rol)
        target = Usuario(
            nombre_usuario=f"{self.prefix}_target",
            correo=f"{self.prefix}_target@example.test",
            password_hash=get_password_hash("PasswordOriginal1"),
            rol_id=admin_rol.id,
            cuenta_admin_id=None,
            esta_activo=True,
        )
        self.db.add(target)
        self.db.commit()

        # Un superadmin NO puede recuperarse por esta vía.
        propio = self.client.post("/superadmin/seguridad/recovery", headers=self.headers, json={"username": self.operador.nombre_usuario})
        self.assertEqual(propio.status_code, 403, propio.text)

        recovery = self.client.post("/superadmin/seguridad/recovery", headers=self.headers, json={"username": target.nombre_usuario})
        self.assertEqual(recovery.status_code, 200, recovery.text)
        data = recovery.json()
        self.assertEqual(data["username"], target.nombre_usuario)
        temp_password = data["temp_password"]
        self.assertTrue(len(temp_password) >= 8)

        vieja = self._login(target.nombre_usuario, "PasswordOriginal1")
        self.assertEqual(vieja.status_code, 401, "la password vieja no debe seguir sirviendo")

        nueva = self._login(target.nombre_usuario, temp_password)
        self.assertEqual(nueva.status_code, 200, nueva.text)
        self.assertTrue(nueva.json()["debe_cambiar_password"])

        no_existe = self.client.post("/superadmin/seguridad/recovery", headers=self.headers, json={"username": f"{self.prefix}_no_existe"})
        self.assertEqual(no_existe.status_code, 404)

        self.summary["recuperacion"] = "password vieja invalidada, temporal funciona con debe_cambiar_password=True"

    # ---------- Sesiones (reusa dispositivos) ----------

    def test_03_sesiones_activas_y_cierre_revoca_dispositivo(self):
        login = self._login(self.usuario.nombre_usuario, self.password)
        self.assertEqual(login.status_code, 200, login.text)
        token = login.json()["access_token"]
        headers_sesion = {"Authorization": f"Bearer {token}"}

        sesiones = self.client.get("/superadmin/seguridad/sesiones", headers=self.headers_operador)
        self.assertEqual(sesiones.status_code, 200, sesiones.text)
        filas = [s for s in sesiones.json()["sesiones"] if s["usuario_id"] == str(self.usuario.id)]
        self.assertTrue(filas, "debe aparecer al menos una sesion para el usuario de prueba")
        session_id = filas[0]["id"]
        self.assertTrue(filas[0]["ip_origen"])
        self.assertTrue(filas[0]["ultima_actividad"])

        antes = self.client.get("/superadmin/seguridad/2fa/estado", headers=headers_sesion)
        self.assertEqual(antes.status_code, 200, antes.text)

        cerrar = self.client.delete(f"/superadmin/seguridad/sesiones/{session_id}", headers=self.headers_operador)
        self.assertEqual(cerrar.status_code, 200, cerrar.text)

        despues = self.client.get("/superadmin/seguridad/2fa/estado", headers=headers_sesion)
        self.assertEqual(despues.status_code, 401, "el dispositivo/sesion revocado debe invalidar el token ya emitido")

        cerrar_de_nuevo = self.client.delete(f"/superadmin/seguridad/sesiones/{session_id}", headers=self.headers_operador)
        self.assertEqual(cerrar_de_nuevo.status_code, 404)

        self.summary["sesiones"] = "sesion listada, cerrada, y el token de ese dispositivo queda revocado"


if __name__ == "__main__":
    unittest.main()
