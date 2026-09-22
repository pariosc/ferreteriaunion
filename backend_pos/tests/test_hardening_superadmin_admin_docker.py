"""QA de las correcciones de la auditoría 'superadmin sobre admin'.

Cubre:
  A  anti-escalada de privilegios por rol_id (crear/editar usuario, GET /roles)
  B  aplicación real de SUPERADMIN_SECURITY_CONFIG: whitelist de IPs,
     duración de sesión, 2FA obligatorio (flag), política de contraseña
  C  cuenta administradora suspendida bloquea login y tokens vivos
  D  reset-password respeta al admin dueño
  E  /superadmin/seguridad/recovery: no superadmin, no self, confirmar_dueno, audit
  F  /superadmin/seguridad/usuarios/{id}/revocar-sesiones = kill switch real
  H  auditoría con ip_origen
  I  un solo admin dueño por cuenta
  +  2FA self-service en /auth/2fa/*
Self-cleaning por prefijo QAHARD_. Restaura la config global en tearDown.
"""
import json
import os
import time
import unittest
from uuid import uuid4
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pyotp
from jose import jwt
from sqlalchemy import text

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.modules.auth.models import CuentaAdmin, Rol, Usuario
from app.modules.config.models import ConfiguracionSistema
from app.modules.inventory.models import Sucursal


class HttpResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text

    def json(self):
        return json.loads(self.text) if self.text else None


class RealHttpClient:
    def __init__(self, base_url=None):
        base_url = base_url or os.getenv("TEST_API_BASE_URL", "http://127.0.0.1:8000")
        self.base_url = base_url.rstrip("/")

    def request(self, method, path, headers=None, json_body=None, form_body=None):
        data = None
        req_headers = dict(headers or {})
        if json_body is not None:
            req_headers["Content-Type"] = "application/json"
            data = json.dumps(json_body).encode("utf-8")
        elif form_body is not None:
            req_headers["Content-Type"] = "application/x-www-form-urlencoded"
            data = urlencode(form_body).encode("utf-8")
        req = Request(f"{self.base_url}{path}", data=data, headers=req_headers, method=method)
        try:
            with urlopen(req, timeout=30) as resp:
                return HttpResponse(resp.status, resp.read().decode("utf-8"))
        except HTTPError as exc:
            return HttpResponse(exc.code, exc.read().decode("utf-8"))

    def post(self, path, headers=None, json=None, form=None):
        return self.request("POST", path, headers=headers, json_body=json, form_body=form)

    def put(self, path, headers=None, json=None):
        return self.request("PUT", path, headers=headers, json_body=json)

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)


DEFAULT_SEC_CONFIG = {
    "whitelist_habilitada": False,
    "whitelist_ips": [],
    "2fa_requerido": False,
    "politica_password": {
        "min_longitud": 8, "requerir_mayusculas": True,
        "requerir_numeros": True, "requerir_especiales": False,
    },
    "sesion_max_duracion": 60,
}


class HardeningSuperadminAdminTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        security_row = self.db.query(ConfiguracionSistema).filter(
            ConfiguracionSistema.clave == "SUPERADMIN_SECURITY_CONFIG"
        ).first()
        self.security_config_original = (
            None if security_row is None else (security_row.valor, security_row.descripcion)
        )
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QAHARD_{uuid4().hex[:8]}"
        self.client = RealHttpClient()
        self.summary = {}

        self.rol_super = self.db.query(Rol).filter(Rol.nombre == "superadmin").first()
        self.rol_admin = self.db.query(Rol).filter(Rol.nombre == "admin").first()
        self.rol_vend = self.db.query(Rol).filter(Rol.nombre == "vendedor").first()
        self.assertTrue(all([self.rol_super, self.rol_admin, self.rol_vend]))

        self.superadmin = self._user("sa", self.rol_super.id, cuenta=None)
        self.cuenta = CuentaAdmin(nombre=f"{self.prefix} C", codigo=f"{self.prefix}_c", esta_activo=True)
        self.db.add(self.cuenta)
        self.db.flush()
        self.suc = Sucursal(nombre=f"{self.prefix} S", cuenta_admin_id=self.cuenta.id)
        self.db.add(self.suc)
        self.db.flush()

        self.admin_pw = "AdminSecret1!"
        self.admin = self._user("admin", self.rol_admin.id, cuenta=self.cuenta.id, pw=self.admin_pw)
        self.dueno = self._user("dueno", self.rol_admin.id, cuenta=self.cuenta.id, es_dueno=True)
        self.user_pw = "UserSecret1!"
        self.plain = self._user("plain", self.rol_vend.id, cuenta=self.cuenta.id, pw=self.user_pw)
        self.db.commit()

        self.h_super = {"Authorization": f"Bearer {create_access_token({'sub': str(self.superadmin.id)})}"}
        self.h_admin = {"Authorization": f"Bearer {create_access_token({'sub': str(self.admin.id)})}"}

    def tearDown(self):
        try:
            self._reset_config()
            self._cleanup()
        finally:
            self.db.close()
            print("HARDENING_SA_ADMIN_SUMMARY=" + json.dumps(self.summary, sort_keys=True, default=str))

    # ---------- helpers ----------

    def _user(self, tag, rol_id, cuenta=None, pw="Whatever1!", es_dueno=False, activo=True):
        u = Usuario(
            nombre_usuario=f"{self.prefix}_{tag}",
            correo=f"{self.prefix}_{tag}@example.test",
            password_hash=get_password_hash(pw),
            rol_id=rol_id, cuenta_admin_id=cuenta, sucursal_id=None,
            esta_activo=activo, es_dueno=es_dueno,
        )
        self.db.add(u)
        self.db.flush()
        return u

    def _login(self, username, password, totp=None):
        form = {"username": username, "password": password}
        if totp:
            form["totp_codigo"] = totp
        return self.client.post("/auth/login", form=form)

    def _set_config(self, **overrides):
        body = {**DEFAULT_SEC_CONFIG, **overrides}
        r = self.client.put("/superadmin/seguridad/config", headers=self.h_super, json=body)
        self.assertEqual(r.status_code, 200, r.text)

    def _reset_config(self):
        self.db.rollback()
        row = self.db.query(ConfiguracionSistema).filter(
            ConfiguracionSistema.clave == "SUPERADMIN_SECURITY_CONFIG"
        ).first()
        if self.security_config_original is None:
            if row:
                self.db.delete(row)
        else:
            valor, descripcion = self.security_config_original
            if not row:
                row = ConfiguracionSistema(clave="SUPERADMIN_SECURITY_CONFIG")
                self.db.add(row)
            row.valor = valor
            row.descripcion = descripcion

        usuarios_prueba = [self.superadmin, self.admin, self.dueno, self.plain]
        claves_corte = [f"SESSION_INVALID_BEFORE:{usuario.id}" for usuario in usuarios_prueba]
        self.db.query(ConfiguracionSistema).filter(
            ConfiguracionSistema.clave.in_(claves_corte)
        ).delete(synchronize_session=False)
        self.db.commit()

    def _cleanup(self):
        self.db.rollback()
        p = f"{self.prefix}%"
        self.db.execute(text("DELETE FROM log_auditoria WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p) OR registro_id IN (SELECT id::text FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM notificaciones WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": p})
        self.db.query(Usuario).filter(Usuario.nombre_usuario.like(p)).delete(synchronize_session=False)
        self.db.query(Sucursal).filter(Sucursal.nombre.like(p)).delete(synchronize_session=False)
        self.db.query(CuentaAdmin).filter(CuentaAdmin.codigo.ilike(f"{self.prefix}_c%")).delete(synchronize_session=False)
        self.db.commit()

    # ---------- A: anti-escalada por rol_id ----------

    def test_a_admin_no_puede_asignar_rol_superadmin(self):
        # crear usuario con rol superadmin -> 403
        r = self.client.post("/auth/usuarios", headers=self.h_admin, json={
            "nombre_usuario": f"{self.prefix}_evil", "correo": f"{self.prefix}_evil@x.test",
            "rol_id": str(self.rol_super.id),
        })
        self.assertEqual(r.status_code, 403, r.text)
        # promover un usuario existente a superadmin -> 403
        r2 = self.client.put(f"/auth/usuarios/{self.plain.id}", headers=self.h_admin, json={"rol_id": str(self.rol_super.id)})
        self.assertEqual(r2.status_code, 403, r2.text)
        # GET /auth/roles como admin NO lista superadmin
        roles = self.client.get("/auth/roles", headers=self.h_admin)
        self.assertEqual(roles.status_code, 200, roles.text)
        nombres = {x["nombre"] for x in roles.json()}
        self.assertNotIn("superadmin", nombres)
        # el superadmin sí lo ve
        roles_s = self.client.get("/auth/roles", headers=self.h_super)
        self.assertIn("superadmin", {x["nombre"] for x in roles_s.json()})
        self.summary["A"] = "admin no crea/promueve a superadmin (403); /roles oculta superadmin salvo a superadmin"

    # ---------- B: config de seguridad efectiva ----------

    def test_b_whitelist_ips_bloquea_no_superadmin(self):
        login_previo = self._login(self.admin.nombre_usuario, self.admin_pw)
        self.assertEqual(login_previo.status_code, 200, login_previo.text)
        self._set_config(whitelist_habilitada=True, whitelist_ips=["127.0.0.1/32"])
        login_permitido = self._login(self.admin.nombre_usuario, self.admin_pw)
        self.assertEqual(login_permitido.status_code, 200, login_permitido.text)
        self._set_config(whitelist_habilitada=True, whitelist_ips=["10.0.0.250"])  # no es la IP del contenedor
        r_admin = self._login(self.admin.nombre_usuario, self.admin_pw)
        self.assertEqual(r_admin.status_code, 403, r_admin.text)
        audit = self.db.execute(text(
            "SELECT ip_origen FROM log_auditoria "
            "WHERE registro_id = :rid AND datos_nuevos->>'evento' = 'whitelist_denied' "
            "ORDER BY fecha DESC LIMIT 1"
        ), {"rid": str(self.admin.id)}).first()
        self.assertIsNotNone(audit, "el bloqueo por whitelist debe quedar auditado")
        self.assertTrue(audit[0], "la auditoría debe conservar la IP bloqueada")
        # También bloquea tokens ya emitidos y su renovación.
        self.assertEqual(self.client.get("/auth/me", headers=self.h_admin).status_code, 403)
        refresh = self.client.post("/auth/refresh", json={"refresh_token": login_previo.json()["refresh_token"]})
        self.assertEqual(refresh.status_code, 403, refresh.text)
        # el superadmin queda exento para poder corregir la whitelist
        r_super = self.client.post("/auth/login", form={"username": self.superadmin.nombre_usuario, "password": "Whatever1!"})
        self.assertEqual(r_super.status_code, 200, r_super.text)
        self.summary["B_whitelist"] = "CIDR permitido 200; IP fuera -> login/token/refresh admin 403; superadmin 200"

    def test_b_duracion_sesion_aplica_al_token(self):
        self._set_config(sesion_max_duracion=5)
        r = self._login(self.admin.nombre_usuario, self.admin_pw)
        self.assertEqual(r.status_code, 200, r.text)
        tok = r.json()["access_token"]
        payload = jwt.decode(tok, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        self.assertAlmostEqual(payload["exp"] - payload["iat"], 5 * 60, delta=5)
        self.summary["B_duracion"] = "sesion_max_duracion=5 -> exp-iat ~= 300s"

    def test_b_2fa_requerido_marca_flag(self):
        self._set_config(**{"2fa_requerido": True})
        r = self._login(self.admin.nombre_usuario, self.admin_pw)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json().get("debe_configurar_2fa"), r.text)
        r_super = self.client.post("/auth/login", form={"username": self.superadmin.nombre_usuario, "password": "Whatever1!"})
        self.assertFalse(r_super.json().get("debe_configurar_2fa"))
        self.summary["B_2fa"] = "2fa_requerido -> admin recibe debe_configurar_2fa=true; superadmin exento"

    def test_b_politica_password_en_cambiar_password(self):
        self._set_config(politica_password={
            "min_longitud": 12, "requerir_mayusculas": True,
            "requerir_numeros": True, "requerir_especiales": True,
        })
        login = self._login(self.plain.nombre_usuario, self.user_pw)
        h = {"Authorization": f"Bearer {login.json()['access_token']}"}
        debil = self.client.post(f"/auth/usuarios/{self.plain.id}/cambiar-password", headers=h, json={"new_password": "corta1"})
        self.assertEqual(debil.status_code, 400, debil.text)
        fuerte = self.client.post(f"/auth/usuarios/{self.plain.id}/cambiar-password", headers=h, json={"new_password": "MuyFuerte123!!"})
        self.assertEqual(fuerte.status_code, 200, fuerte.text)
        self.summary["B_password"] = "politica min12+especial -> 'corta1' 400, 'MuyFuerte123!!' 200"

    # ---------- C: cuenta suspendida ----------

    def test_c_cuenta_suspendida_bloquea_login_y_token(self):
        r = self.client.put(f"/superadmin/cuentas-admin/{self.cuenta.id}", headers=self.h_super, json={"esta_activo": False})
        self.assertEqual(r.status_code, 200, r.text)
        # login del admin de esa cuenta -> 403
        login = self._login(self.admin.nombre_usuario, self.admin_pw)
        self.assertEqual(login.status_code, 403, login.text)
        # token ya emitido -> 403 en cualquier endpoint
        me = self.client.get("/auth/me", headers=self.h_admin)
        self.assertEqual(me.status_code, 403, me.text)
        # el superadmin sigue operando
        self.assertEqual(self.client.get("/superadmin/inicio", headers=self.h_super).status_code, 200)
        # reactivar para no dejar la cuenta colgada durante el resto del cleanup
        self.client.put(f"/superadmin/cuentas-admin/{self.cuenta.id}", headers=self.h_super, json={"esta_activo": True})
        self.summary["C"] = "cuenta suspendida -> login 403 y token vivo 403; superadmin no afectado"

    # ---------- D: reset-password y el admin dueño ----------

    def test_d_admin_no_resetea_password_del_dueno(self):
        r = self.client.post(f"/auth/usuarios/{self.dueno.id}/reset-password", headers=self.h_admin)
        self.assertEqual(r.status_code, 403, r.text)
        # a un usuario normal sí puede
        ok = self.client.post(f"/auth/usuarios/{self.plain.id}/reset-password", headers=self.h_admin)
        self.assertEqual(ok.status_code, 200, ok.text)
        self.summary["D"] = "admin no resetea al dueño (403); a un vendedor sí (200)"

    # ---------- E: recovery del superadmin ----------

    def test_e_recovery_guardas_y_auditoria(self):
        # self -> 400
        r_self = self.client.post("/superadmin/seguridad/recovery", headers=self.h_super, json={"username": self.superadmin.nombre_usuario})
        self.assertEqual(r_self.status_code, 400, r_self.text)
        # dueño sin confirmar -> 400 ; con confirmar -> 200
        r_d1 = self.client.post("/superadmin/seguridad/recovery", headers=self.h_super, json={"username": self.dueno.nombre_usuario})
        self.assertEqual(r_d1.status_code, 400, r_d1.text)
        r_d2 = self.client.post("/superadmin/seguridad/recovery", headers=self.h_super, json={"username": self.dueno.nombre_usuario, "confirmar_dueno": True})
        self.assertEqual(r_d2.status_code, 200, r_d2.text)
        # auditoría con evento explícito e ip_origen no nula (H)
        row = self.db.execute(text(
            "SELECT datos_nuevos, ip_origen FROM log_auditoria "
            "WHERE registro_id = :rid AND datos_nuevos->>'evento' = 'superadmin_recovery' "
            "ORDER BY fecha DESC LIMIT 1"
        ), {"rid": str(self.dueno.id)}).first()
        self.assertIsNotNone(row, "debe existir un evento de auditoría superadmin_recovery")
        self.assertIsNotNone(row[1], "ip_origen no debe ser nula")
        self.summary["E"] = "recovery: self 400, dueño exige confirmar_dueno, audit 'superadmin_recovery' con ip_origen"

    # ---------- F: kill switch de sesiones ----------

    def test_f_revocar_sesiones_mata_token_vivo(self):
        login = self._login(self.admin.nombre_usuario, self.admin_pw)
        self.assertEqual(login.status_code, 200, login.text)
        h = {"Authorization": f"Bearer {login.json()['access_token']}"}
        self.assertEqual(self.client.get("/auth/me", headers=h).status_code, 200)
        time.sleep(1.2)  # asegurar iat < corte
        rev = self.client.post(f"/superadmin/seguridad/usuarios/{self.admin.id}/revocar-sesiones", headers=self.h_super)
        self.assertEqual(rev.status_code, 200, rev.text)
        self.assertEqual(self.client.get("/auth/me", headers=h).status_code, 401, "el token viejo debe morir")
        # nuevo login funciona
        relogin = self._login(self.admin.nombre_usuario, self.admin_pw)
        self.assertEqual(relogin.status_code, 200, relogin.text)
        h2 = {"Authorization": f"Bearer {relogin.json()['access_token']}"}
        self.assertEqual(self.client.get("/auth/me", headers=h2).status_code, 200)
        # no puede revocarse a sí mismo
        self.assertEqual(self.client.post(f"/superadmin/seguridad/usuarios/{self.superadmin.id}/revocar-sesiones", headers=self.h_super).status_code, 400)
        self.summary["F"] = "revocar-sesiones mata tokens previos; re-login OK; no self"

    # ---------- I: un solo dueño por cuenta ----------

    def test_i_un_solo_dueno_por_cuenta(self):
        r = self.client.post("/auth/usuarios", headers=self.h_super, json={
            "nombre_usuario": f"{self.prefix}_dueno2", "correo": f"{self.prefix}_dueno2@x.test",
            "rol_id": str(self.rol_admin.id), "cuenta_admin_id": str(self.cuenta.id), "es_dueno": True,
        })
        self.assertEqual(r.status_code, 400, r.text)
        self.summary["I"] = "segundo es_dueno en la misma cuenta -> 400"

    # ---------- J/K: alta transaccional de cuenta y dueño ----------

    def test_j_crear_cuenta_con_dueno_es_atomico_y_exige_cambio_password(self):
        codigo = f"{self.prefix}_cnueva".lower()
        username = f"{self.prefix}_nuevo_dueno"
        payload = {
            "nombre": f"{self.prefix} Cuenta nueva",
            "codigo": codigo,
            "esta_activo": True,
            "dueno": {
                "nombre_usuario": username,
                "nombre_completo": "Dueño QA",
                "correo": f"{username}@example.test",
                "telefono": "70000000",
            },
        }
        licencia = self.client.get("/superadmin/licencia", headers=self.h_super).json()
        if licencia["requiere_clave"]:
            clave = os.getenv("TEST_CLAVE_PROPIETARIO")
            if not clave:
                self.skipTest("El servidor de QA ya está en el tope de cuentas: definir TEST_CLAVE_PROPIETARIO o subir MAX_CUENTAS_ADMIN")
            payload["clave_propietario"] = clave
        creado = self.client.post("/superadmin/cuentas-admin/con-dueno", headers=self.h_super, json=payload)
        self.assertEqual(creado.status_code, 201, creado.text)
        data = creado.json()
        self.assertEqual(data["cuenta"]["codigo"], codigo)
        self.assertEqual(data["cuenta"]["dueno"]["nombre_usuario"], username)
        self.assertTrue(data["dueno"]["debe_cambiar_password"])
        self.assertTrue(data["temp_password"])

        login = self._login(username, data["temp_password"])
        self.assertEqual(login.status_code, 200, login.text)
        self.assertTrue(login.json()["debe_cambiar_password"])

        listado = self.client.get("/superadmin/cuentas-admin", headers=self.h_super)
        cuenta = next(item for item in listado.json() if item["codigo"] == codigo)
        self.assertEqual(cuenta["dueno"]["correo"], f"{username.lower()}@example.test")

        # Si el usuario/correo colisiona, tampoco debe quedar una cuenta huérfana.
        payload_duplicado = {**payload, "codigo": f"{self.prefix}_crollback".lower()}
        rechazado = self.client.post("/superadmin/cuentas-admin/con-dueno", headers=self.h_super, json=payload_duplicado)
        self.assertEqual(rechazado.status_code, 400, rechazado.text)
        self.db.expire_all()
        self.assertIsNone(self.db.query(CuentaAdmin).filter(CuentaAdmin.codigo == payload_duplicado["codigo"]).first())
        self.summary["J"] = "cuenta+dueño 201, clave temporal obliga cambio; colisión revierte cuenta completa"

    def test_j2_tope_de_cuentas_exige_clave_del_propietario(self):
        licencia = self.client.get("/superadmin/licencia", headers=self.h_super)
        self.assertEqual(licencia.status_code, 200, licencia.text)
        estado = licencia.json()
        self.assertEqual(set(estado), {"max_cuentas", "cuentas_registradas", "requiere_clave", "clave_configurada"})
        # Un admin de cuenta no puede consultar la licencia ni crear cuentas.
        self.assertEqual(self.client.get("/superadmin/licencia", headers=self.h_admin).status_code, 403)
        if not estado["requiere_clave"]:
            self.skipTest("El servidor de QA todavía tiene cupo: no se puede probar el bloqueo")
        codigo = f"{self.prefix}_ctope".lower()
        base = {"nombre": f"{self.prefix} Cuenta tope", "codigo": codigo, "esta_activo": True}
        # Sin clave y con clave incorrecta: 403 y no queda ninguna cuenta creada.
        for extra in ({}, {"clave_propietario": "clave-incorrecta-qa"}):
            r = self.client.post("/superadmin/cuentas-admin", headers=self.h_super, json={**base, **extra})
            self.assertIn(r.status_code, (403, 429), r.text)
        self.db.expire_all()
        self.assertIsNone(self.db.query(CuentaAdmin).filter(CuentaAdmin.codigo == codigo).first())
        con_dueno = {**base, "dueno": {
            "nombre_usuario": f"{self.prefix}_tope",
            "nombre_completo": "Dueño Tope",
            "correo": f"{self.prefix}_tope@example.test",
        }}
        r = self.client.post("/superadmin/cuentas-admin/con-dueno", headers=self.h_super, json=con_dueno)
        self.assertIn(r.status_code, (403, 429), r.text)
        self.db.expire_all()
        self.assertIsNone(self.db.query(CuentaAdmin).filter(CuentaAdmin.codigo == codigo).first())
        self.summary["J2"] = "en el tope, crear cuenta sin clave o con clave mala -> 403 y no se crea nada"

    def test_k_crear_dueno_para_cuenta_existente_sin_dueno(self):
        cuenta = CuentaAdmin(
            nombre=f"{self.prefix} Cuenta vacía",
            codigo=f"{self.prefix}_cvacia".lower(),
            esta_activo=True,
        )
        self.db.add(cuenta)
        self.db.commit()
        payload = {
            "nombre_usuario": f"{self.prefix}_reparado",
            "nombre_completo": "Dueño Reparado",
            "correo": f"{self.prefix}_reparado@example.test",
        }
        creado = self.client.post(f"/superadmin/cuentas-admin/{cuenta.id}/dueno", headers=self.h_super, json=payload)
        self.assertEqual(creado.status_code, 201, creado.text)
        self.assertEqual(creado.json()["dueno"]["nombre_usuario"], payload["nombre_usuario"])
        segundo = self.client.post(f"/superadmin/cuentas-admin/{cuenta.id}/dueno", headers=self.h_super, json={
            **payload,
            "nombre_usuario": f"{self.prefix}_reparado2",
            "correo": f"{self.prefix}_reparado2@example.test",
        })
        self.assertEqual(segundo.status_code, 400, segundo.text)
        self.summary["K"] = "cuenta existente sin dueño se repara; segundo dueño -> 400"

    def test_l_actualizar_dueno_cuenta_edita_perfil(self):
        nuevo_correo = f"{self.prefix}_dueno_nuevo@example.test".lower()
        r = self.client.put(f"/superadmin/cuentas-admin/{self.cuenta.id}/dueno", headers=self.h_super, json={
            "correo": nuevo_correo,
            "nombre_completo": "Dueño Actualizado",
            "telefono": "70000000",
        })
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["correo"], nuevo_correo)
        self.assertEqual(body["nombre_completo"], "Dueño Actualizado")
        self.assertEqual(body["telefono"], "70000000")
        self.assertEqual(body["nombre_usuario"], self.dueno.nombre_usuario, "no se tocó porque no vino en el payload")

        # correo ya usado por otro usuario de la misma cuenta -> 400
        dup = self.client.put(f"/superadmin/cuentas-admin/{self.cuenta.id}/dueno", headers=self.h_super, json={
            "correo": self.admin.correo,
        })
        self.assertEqual(dup.status_code, 400, dup.text)

        # admin (no superadmin) no puede editar al dueño
        forb = self.client.put(f"/superadmin/cuentas-admin/{self.cuenta.id}/dueno", headers=self.h_admin, json={"telefono": "1"})
        self.assertEqual(forb.status_code, 403, forb.text)

        # cuenta sin dueño -> 404
        cuenta_sin_dueno = CuentaAdmin(nombre=f"{self.prefix} Sin dueño L", codigo=f"{self.prefix}_csindueno".lower(), esta_activo=True)
        self.db.add(cuenta_sin_dueno)
        self.db.commit()
        sin_dueno = self.client.put(f"/superadmin/cuentas-admin/{cuenta_sin_dueno.id}/dueno", headers=self.h_super, json={"telefono": "1"})
        self.assertEqual(sin_dueno.status_code, 404, sin_dueno.text)
        self.summary["L"] = "superadmin edita usuario/correo/nombre/telefono del dueño (parcial); duplicado 400; admin 403; sin dueño 404"

    # ---------- 2FA self-service ----------

    def test_g_2fa_self_service(self):
        login = self._login(self.admin.nombre_usuario, self.admin_pw)
        h = {"Authorization": f"Bearer {login.json()['access_token']}"}
        self.assertFalse(self.client.get("/auth/2fa/estado", headers=h).json()["habilitado"])
        ini = self.client.post("/auth/2fa/iniciar", headers=h)
        self.assertEqual(ini.status_code, 200, ini.text)
        secret = ini.json()["secret"]
        act = self.client.post("/auth/2fa/activar", headers=h, json={"codigo": pyotp.TOTP(secret).now()})
        self.assertEqual(act.status_code, 200, act.text)
        self.assertEqual(len(act.json()["codigos_respaldo"]), 8)
        self.assertTrue(self.client.get("/auth/2fa/estado", headers=h).json()["habilitado"])
        # ahora el login exige TOTP
        sin_totp = self._login(self.admin.nombre_usuario, self.admin_pw)
        self.assertTrue(sin_totp.json().get("requiere_2fa"), sin_totp.text)
        con_totp = self._login(self.admin.nombre_usuario, self.admin_pw, totp=pyotp.TOTP(secret).now())
        self.assertEqual(con_totp.status_code, 200, con_totp.text)
        self.summary["2fa_self"] = "/auth/2fa/iniciar+activar habilita 2FA; login exige TOTP"


if __name__ == "__main__":
    unittest.main()
