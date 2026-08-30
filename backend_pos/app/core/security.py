import bcrypt
import json
import secrets
from datetime import timedelta

import pyotp
from jose import jwt

from app.core.config import settings
from app.core.timezone import utc_now

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))

def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def generate_temporary_password(length: int = 12) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def reset_password_temporarily(db, usuario) -> str:
    """Genera una contraseña temporal, la asigna al usuario y exige cambio en el próximo login."""
    temp_password = generate_temporary_password()
    usuario.password_hash = get_password_hash(temp_password)
    usuario.debe_cambiar_password = True
    db.commit()
    return temp_password


def verify_totp_or_backup_code(db, usuario, codigo: str) -> bool:
    """Verifica un código TOTP vigente o, si falla, un código de respaldo (que se consume al usarlo)."""
    if not usuario.totp_secret or not codigo:
        return False
    codigo = codigo.strip()
    if pyotp.TOTP(usuario.totp_secret).verify(codigo, valid_window=1):
        return True
    if usuario.totp_backup_codes:
        try:
            hashed_codes = json.loads(usuario.totp_backup_codes)
        except json.JSONDecodeError:
            hashed_codes = []
        for hashed in hashed_codes:
            if verify_password(codigo, hashed):
                hashed_codes.remove(hashed)
                usuario.totp_backup_codes = json.dumps(hashed_codes)
                db.commit()
                return True
    return False

def create_access_token(data: dict, expires_minutes: int | None = None) -> str:
    to_encode = data.copy()
    issued_at = utc_now()
    minutes = expires_minutes if expires_minutes and expires_minutes > 0 else settings.ACCESS_TOKEN_EXPIRE_MINUTES
    expire = issued_at + timedelta(minutes=minutes)
    to_encode.update({"iat": issued_at, "nbf": issued_at, "exp": expire, "type": "access"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(data: dict) -> str:
    to_encode = data.copy()
    issued_at = utc_now()
    expire = issued_at + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({"iat": issued_at, "nbf": issued_at, "exp": expire, "type": "refresh"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
