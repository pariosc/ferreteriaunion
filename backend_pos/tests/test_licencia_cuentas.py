import unittest
import uuid
from unittest.mock import patch

from fastapi import HTTPException

from app.core import licencia


class LicenciaCuentasTests(unittest.TestCase):
    def setUp(self):
        licencia._intentos.clear()
        self.usuario = uuid.uuid4()
        self.hash = licencia.hash_clave_propietario("clave-del-propietario")

    def _exigir(self, registradas, clave=None, hash_guardado=None, maximo=2):
        with patch.object(licencia, "cuentas_registradas", return_value=registradas), \
             patch.object(licencia, "_registrar_intento_fallido") as auditoria, \
             patch.object(licencia.settings, "MAX_CUENTAS_ADMIN", maximo), \
             patch.object(licencia.settings, "CLAVE_PROPIETARIO_HASH", self.hash if hash_guardado is None else hash_guardado):
            try:
                licencia.exigir_autorizacion_nueva_cuenta(None, self.usuario, clave)
                return None, auditoria
            except HTTPException as exc:
                return exc, auditoria

    def test_hash_no_contiene_dolar_y_verifica(self):
        self.assertNotIn("$", self.hash)
        self.assertTrue(licencia.verificar_clave_propietario("clave-del-propietario", self.hash))
        self.assertFalse(licencia.verificar_clave_propietario("otra", self.hash))
        self.assertFalse(licencia.verificar_clave_propietario("x", "basura"))
        self.assertFalse(licencia.verificar_clave_propietario("x", ""))

    def test_con_cupo_no_pide_clave(self):
        for registradas in (0, 1):
            exc, _ = self._exigir(registradas)
            self.assertIsNone(exc)

    def test_en_el_tope_exige_clave(self):
        exc, auditoria = self._exigir(2)
        self.assertEqual(exc.status_code, 403)
        auditoria.assert_called_once()

    def test_clave_incorrecta_se_rechaza_y_se_audita(self):
        exc, auditoria = self._exigir(2, clave="incorrecta")
        self.assertEqual(exc.status_code, 403)
        auditoria.assert_called_once()

    def test_clave_correcta_permite_crear(self):
        exc, auditoria = self._exigir(2, clave="clave-del-propietario")
        self.assertIsNone(exc)
        auditoria.assert_not_called()

    def test_sin_hash_configurado_el_tope_es_infranqueable(self):
        exc, _ = self._exigir(2, clave="clave-del-propietario", hash_guardado=" ")
        self.assertEqual(exc.status_code, 403)

    def test_bloquea_tras_intentos_fallidos_aun_con_clave_correcta(self):
        for _ in range(licencia._MAX_INTENTOS):
            exc, _ = self._exigir(2, clave="mala")
            self.assertEqual(exc.status_code, 403)
        exc, _ = self._exigir(2, clave="clave-del-propietario")
        self.assertEqual(exc.status_code, 429)

    def test_el_tope_es_configurable(self):
        exc, _ = self._exigir(2, maximo=3)
        self.assertIsNone(exc)
        exc, _ = self._exigir(3, maximo=3)
        self.assertEqual(exc.status_code, 403)


if __name__ == "__main__":
    unittest.main()
