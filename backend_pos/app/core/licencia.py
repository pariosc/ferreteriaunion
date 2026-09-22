"""Tope de cuentas administradoras y clave del propietario del sistema.

El sistema se licencia para un número fijo de cuentas admin (`MAX_CUENTAS_ADMIN`).
Crear una cuenta por encima de ese tope exige la clave del propietario, cuyo hash
vive solo en el `.env` del servidor (`CLAVE_PROPIETARIO_HASH`), nunca en la base de
datos: nadie con acceso al panel superadmin puede cambiarla ni saltarse el tope.

Formato del hash (sin `$`, para que Docker Compose no lo interprete como variable):
    pbkdf2:sha256:<iteraciones>:<salt_hex>:<hash_hex>
Se genera con `python3 -m app.core.licencia`.
"""
from __future__ import annotations

import getpass
import hashlib
import hmac
import secrets
import time
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.audit import LogAuditoria, get_current_ip
from app.core.config import settings
from app.modules.auth.models import CuentaAdmin

_ITERACIONES = 200_000
_MAX_INTENTOS = 5
_BLOQUEO_SEGUNDOS = 15 * 60
# Contador en memoria por usuario: frena la fuerza bruta dentro de un proceso.
# Los intentos fallidos también quedan en la bitácora de auditoría.
_intentos: dict[str, tuple[int, float]] = {}


def hash_clave_propietario(clave: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), bytes.fromhex(salt), _ITERACIONES)
    return f"pbkdf2:sha256:{_ITERACIONES}:{salt}:{digest.hex()}"


def verificar_clave_propietario(clave: str, hash_guardado: str) -> bool:
    try:
        algoritmo, funcion, iteraciones, salt, esperado = hash_guardado.strip().split(":")
        if algoritmo != "pbkdf2":
            return False
        digest = hashlib.pbkdf2_hmac(funcion, clave.encode("utf-8"), bytes.fromhex(salt), int(iteraciones))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), esperado)


def cuentas_registradas(db: Session) -> int:
    """Cuenta todas las cuentas admin, también las suspendidas: suspender no libera cupo."""
    return db.query(func.count(CuentaAdmin.id)).scalar() or 0


def estado_licencia(db: Session) -> dict:
    registradas = cuentas_registradas(db)
    maximo = settings.MAX_CUENTAS_ADMIN
    return {
        "max_cuentas": maximo,
        "cuentas_registradas": registradas,
        "requiere_clave": registradas >= maximo,
        "clave_configurada": bool(settings.CLAVE_PROPIETARIO_HASH.strip()),
    }


def _registrar_intento_fallido(db: Session, usuario_id: UUID, motivo: str) -> None:
    db.add(LogAuditoria(
        usuario_id=str(usuario_id),
        accion="DENEGADO",
        tabla_afectada="cuentas_admin",
        registro_id="-",
        datos_nuevos={"evento": "clave_propietario_rechazada", "motivo": motivo},
        ip_origen=get_current_ip(),
    ))
    db.commit()


def exigir_autorizacion_nueva_cuenta(db: Session, usuario_id: UUID, clave: str | None) -> None:
    """Deja pasar mientras haya cupo; al llegar al tope exige la clave del propietario."""
    if cuentas_registradas(db) < settings.MAX_CUENTAS_ADMIN:
        return

    hash_guardado = settings.CLAVE_PROPIETARIO_HASH.strip()
    if not hash_guardado:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Límite de {settings.MAX_CUENTAS_ADMIN} cuentas administradoras alcanzado. "
                "Solo el propietario del sistema puede ampliarlo."
            ),
        )

    llave = str(usuario_id)
    ahora = time.monotonic()
    fallos, hasta = _intentos.get(llave, (0, 0.0))
    if fallos and ahora >= hasta:
        fallos = 0  # el bloqueo anterior ya venció
    if fallos >= _MAX_INTENTOS:
        raise HTTPException(status_code=429, detail="Demasiados intentos. Espere unos minutos.")

    if not clave or not verificar_clave_propietario(clave, hash_guardado):
        _intentos[llave] = (fallos + 1, ahora + _BLOQUEO_SEGUNDOS)
        _registrar_intento_fallido(db, usuario_id, "clave ausente" if not clave else "clave incorrecta")
        raise HTTPException(
            status_code=403,
            detail=(
                f"Ya existen {settings.MAX_CUENTAS_ADMIN} cuentas administradoras. "
                "Para crear otra se requiere la clave del propietario del sistema."
            ),
        )

    _intentos.pop(llave, None)


if __name__ == "__main__":
    primera = getpass.getpass("Nueva clave del propietario: ")
    if len(primera) < 12:
        raise SystemExit("Use al menos 12 caracteres.")
    if primera != getpass.getpass("Repita la clave: "):
        raise SystemExit("Las claves no coinciden.")
    print("\nAgregue esta línea al .env del servidor:\n")
    print(f"CLAVE_PROPIETARIO_HASH={hash_clave_propietario(primera)}")
