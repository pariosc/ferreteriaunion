from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from jose import JWTError, jwt
from jose.exceptions import ExpiredSignatureError
from uuid import UUID

from app.core.database import get_db
from app.core.config import settings
from app.modules.auth.models import Usuario, Rol, CuentaAdmin
from app.core.audit import set_current_user
from app.core.security_policy import token_esta_invalidado, validar_ip_usuario


security = HTTPBearer()


def _decode_user_from_token(
    token: str,
    db: Session,
    request: Request | None = None,
    client_host: str | None = None,
) -> Usuario:
    from sqlalchemy.orm import selectinload

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No se pudo validar las credenciales",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type", "access") != "access":
            raise credentials_exception
        usuario_id = payload.get("sub")
        if usuario_id is None:
            raise credentials_exception
        token_iat = payload.get("iat")
    except ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión expirada. Inicie sesión nuevamente.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except JWTError:
        raise credentials_exception

    usuario = db.query(Usuario).options(
        selectinload(Usuario.rol).selectinload(Rol.permisos),
        selectinload(Usuario.sucursal),
        selectinload(Usuario.cuenta_admin),
    ).filter(Usuario.id == UUID(usuario_id)).first()

    if usuario is None:
        raise credentials_exception
    if usuario.esta_activo is False:
        raise HTTPException(status_code=403, detail="Usuario inactivo")

    # Cuenta administradora suspendida: ningún usuario de ese tenant puede operar.
    if usuario.cuenta_admin_id and usuario.cuenta_admin and usuario.cuenta_admin.esta_activo is False:
        raise HTTPException(status_code=403, detail="La cuenta administradora está suspendida")

    request_host = request.client.host if request and request.client else client_host
    if request_host is not None:
        validar_ip_usuario(db, usuario, request_host)

    # Kill switch server-side: el superadmin pudo invalidar las sesiones del usuario.
    if token_esta_invalidado(db, usuario.id, token_iat):
        raise HTTPException(
            status_code=401,
            detail="Sesión revocada por el administrador. Inicie sesión nuevamente.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if request is not None:
        from app.modules.superadmin.security_devices import is_device_revoked

        client_host = request.client.host if request.client else "unknown"
        if is_device_revoked(db, usuario.id, client_host, request.headers.get("user-agent", "")):
            raise HTTPException(status_code=401, detail="Dispositivo desvinculado. Inicie sesion nuevamente.")

    # Cierre operativo por cuenta: los administradores conservan acceso para
    # reabrir el sistema, mientras los vendedores quedan bloqueados en backend.
    from app.modules.config.system_shutdown import assert_system_available
    assert_system_available(db, usuario)

    set_current_user(str(usuario.id))
    return usuario


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> Usuario:
    return _decode_user_from_token(credentials.credentials, db, request)


def get_current_user_from_token(token: str, db: Session, client_host: str | None = None) -> Usuario:
    return _decode_user_from_token(token, db, client_host=client_host)


def get_current_active_user(current_user: Usuario = Depends(get_current_user)) -> Usuario:
    return current_user
