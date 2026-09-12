import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.core.security_policy import ip_permitida, normalizar_whitelist, validar_ip_usuario


class SecurityWhitelistUnitTests(unittest.TestCase):
    def test_whitelist_desactivada_permite_cualquier_ip(self):
        cfg = {"whitelist_habilitada": False, "whitelist_ips": ["10.0.0.1"]}
        self.assertTrue(ip_permitida(cfg, "203.0.113.10"))

    def test_ip_exacta_y_cidr(self):
        cfg = {
            "whitelist_habilitada": True,
            "whitelist_ips": ["192.168.10.25", "10.20.0.0/16", "2001:db8::/32"],
        }
        self.assertTrue(ip_permitida(cfg, "192.168.10.25"))
        self.assertTrue(ip_permitida(cfg, "10.20.8.9"))
        self.assertTrue(ip_permitida(cfg, "2001:db8::123"))
        self.assertFalse(ip_permitida(cfg, "10.21.8.9"))

    def test_ipv4_mapeada_compara_como_ipv4(self):
        cfg = {"whitelist_habilitada": True, "whitelist_ips": ["192.168.1.10"]}
        self.assertTrue(ip_permitida(cfg, "::ffff:192.168.1.10"))

    def test_whitelist_activa_vacia_o_ip_invalida_falla_cerrado(self):
        self.assertFalse(ip_permitida({"whitelist_habilitada": True, "whitelist_ips": []}, "127.0.0.1"))
        self.assertFalse(ip_permitida({"whitelist_habilitada": True, "whitelist_ips": ["invalida"]}, "127.0.0.1"))
        self.assertFalse(ip_permitida({"whitelist_habilitada": True, "whitelist_ips": ["127.0.0.1"]}, "host-invalido"))

    def test_normaliza_redes_y_elimina_duplicados(self):
        self.assertEqual(
            normalizar_whitelist([" 192.168.1.25 ", "192.168.1.25", "10.20.3.4/16"]),
            ["192.168.1.25", "10.20.0.0/16"],
        )
        with self.assertRaisesRegex(ValueError, "línea 2"):
            normalizar_whitelist(["127.0.0.1", "no-es-ip"])

    def test_superadmin_siempre_conserva_acceso_de_emergencia(self):
        superadmin = SimpleNamespace(rol=SimpleNamespace(nombre="superadmin"))
        validar_ip_usuario(None, superadmin, "203.0.113.99")

    def test_usuario_normal_fuera_de_lista_recibe_403(self):
        admin = SimpleNamespace(rol=SimpleNamespace(nombre="admin"))
        cfg = {"whitelist_habilitada": True, "whitelist_ips": ["10.0.0.1"]}
        with patch("app.core.security_policy.get_security_config", return_value=cfg):
            with self.assertRaises(HTTPException) as ctx:
                validar_ip_usuario(object(), admin, "10.0.0.2")
        self.assertEqual(ctx.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
