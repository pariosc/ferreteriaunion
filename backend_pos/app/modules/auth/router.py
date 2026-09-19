from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from typing import List, Optional
from uuid import UUID
from cachetools import TTLCache
from jose import JWTError, jwt
from jose.exceptions import ExpiredSignatureError

from app.core.database import get_db
from app.core.config import settings
from app.core.security import verify_password, create_access_token, create_refresh_token, generate_temporary_password
from app.core.deps import get_current_user
from app.core.seed import seed_permisos
from app.core.websocket_manager import manager
from app.modules.auth import models, schemas
from app.modules.inventory.models import Sucursal
from app.modules.superadmin.security_devices import register_login_device
from app.core.scope import assert_cuenta_admin_access, assert_superadmin, is_admin, is_superadmin, require_user_cuenta_admin
from app.core.security_policy import get_security_config, ip_permitida, validar_ip_usuario, validar_password

router = APIRouter(prefix="/auth", tags=["Auth"])

# Umbrales suavizados: varios vendedores de un mismo local comparten IP, así
# que un bloqueo largo o un umbral bajo termina dejando afuera a todo el
# local por errores de tipeo normales, no solo a un atacante.
LOGIN_ATTEMPTS = TTLCache(maxsize=1000, ttl=15 * 60)
LOGIN_LOCKS = TTLCache(maxsize=1000, ttl=5 * 60)
MAX_LOGIN_ATTEMPTS = 10

# IP-level rate limit: max intentos por IP independiente del usuario
IP_LOGIN_ATTEMPTS = TTLCache(maxsize=1000, ttl=15 * 60)
IP_LOGIN_LOCKS = TTLCache(maxsize=1000, ttl=5 * 60)
MAX_IP_LOGIN_ATTEMPTS = 50


def _has_any_perm(user: models.Usuario, required: list[str]) -> bool:
    # Admin bypass
    if user.rol and (user.rol.nombre or '').lower() in {'admin', 'superadmin'}:
        return True
    if not user.rol or not getattr(user.rol, 'permisos', None):
        return False
    codes = {p.codigo for p in user.rol.permisos}
    return any(c in codes for c in required)


def _has_perm(user: models.Usuario, required: str) -> bool:
    return _has_any_perm(user, [required])


def _require_any_perm(user: models.Usuario, required: list[str], detail: str = "No autorizado"):
    if not _has_any_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _require_perm(user: models.Usuario, required: str, detail: str = "No autorizado"):
    if not _has_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _require_module_action(user: models.Usuario, modules: list[str], action: str, detail: str = "No autorizado"):
    if not _has_any_perm(user, modules) or not _has_perm(user, action):
        raise HTTPException(status_code=403, detail=detail)


def _assert_puede_asignar_rol(db: Session, current_user: models.Usuario, rol_id) -> None:
    """Evita escalada de privilegios: nadie asigna un rol por encima del suyo."""
    if rol_id is None:
        return
    rol = db.query(models.Rol).filter(models.Rol.id == rol_id).first()
    if not rol:
        raise HTTPException(status_code=400, detail="Rol no encontrado")
    nombre = (rol.nombre or "").lower()
    if nombre == "superadmin" and not is_superadmin(current_user):
        raise HTTPException(status_code=403, detail="Solo el superadministrador puede asignar el rol superadmin")
    if nombre == "admin" and not (is_admin(current_user) or is_superadmin(current_user)):
        raise HTTPException(status_code=403, detail="Solo un administrador puede asignar el rol administrador")

@router.post("/login")
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    totp_codigo: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    client_host = request.client.host if request.client else "unknown"
    throttle_key = f"{client_host}:{form_data.username.strip().lower()}"

    if LOGIN_LOCKS.get(throttle_key):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Demasiados intentos. Espere unos minutos e intente nuevamente.")

    # IP-level rate limit: evita enumeración de usuarios desde una misma IP
    if IP_LOGIN_LOCKS.get(client_host):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Demasiados intentos desde esta dirección IP. Espere unos minutos.")

    # Primero buscar el usuario
    user = db.query(models.Usuario).filter(
        (models.Usuario.correo == form_data.username) | 
        (models.Usuario.nombre_usuario == form_data.username)
    ).first()
    
    if not user:
        attempts = int(LOGIN_ATTEMPTS.get(throttle_key, 0)) + 1
        LOGIN_ATTEMPTS[throttle_key] = attempts
        if attempts >= MAX_LOGIN_ATTEMPTS:
            LOGIN_LOCKS[throttle_key] = True
        ip_attempts = int(IP_LOGIN_ATTEMPTS.get(client_host, 0)) + 1
        IP_LOGIN_ATTEMPTS[client_host] = ip_attempts
        if ip_attempts >= MAX_IP_LOGIN_ATTEMPTS:
            IP_LOGIN_LOCKS[client_host] = True
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales incorrectas")
    
    if not verify_password(form_data.password, str(user.password_hash)):
        attempts = int(LOGIN_ATTEMPTS.get(throttle_key, 0)) + 1
        LOGIN_ATTEMPTS[throttle_key] = attempts
        if attempts >= MAX_LOGIN_ATTEMPTS:
            LOGIN_LOCKS[throttle_key] = True
        ip_attempts = int(IP_LOGIN_ATTEMPTS.get(client_host, 0)) + 1
        IP_LOGIN_ATTEMPTS[client_host] = ip_attempts
        if ip_attempts >= MAX_IP_LOGIN_ATTEMPTS:
            IP_LOGIN_LOCKS[client_host] = True
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales incorrectas")
    
    if not user.esta_activo:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales incorrectas")

    # Cuenta administradora suspendida por el superadmin → nadie de ese tenant entra.
    if user.cuenta_admin_id:
        cuenta = db.query(models.CuentaAdmin).filter(models.CuentaAdmin.id == user.cuenta_admin_id).first()
        if cuenta and cuenta.esta_activo is False:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="La cuenta administradora está suspendida. Contacte al superadministrador.")

    security_cfg = get_security_config(db)

    # Whitelist de IPs (si está configurada). El superadmin queda exento para
    # poder corregir una whitelist mal puesta.
    if not is_superadmin(user) and not ip_permitida(security_cfg, client_host):
        try:
            from app.core.audit import LogAuditoria

            db.add(LogAuditoria(
                usuario_id=user.id,
                accion="BLOCK",
                tabla_afectada="auth",
                registro_id=str(user.id),
                datos_nuevos={"evento": "whitelist_denied", "usuario": user.nombre_usuario},
                ip_origen=client_host,
            ))
            db.commit()
        except Exception:
            # La auditoría no debe convertir un rechazo de seguridad en error 500.
            db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acceso no permitido desde esta dirección IP.")

    from app.modules.config.system_shutdown import assert_system_available
    assert_system_available(db, user)

    if user.totp_habilitado:
        if not totp_codigo:
            return {"requiere_2fa": True}
        from app.core.security import verify_totp_or_backup_code
        if not verify_totp_or_backup_code(db, user, totp_codigo):
            attempts = int(LOGIN_ATTEMPTS.get(throttle_key, 0)) + 1
            LOGIN_ATTEMPTS[throttle_key] = attempts
            if attempts >= MAX_LOGIN_ATTEMPTS:
                LOGIN_LOCKS[throttle_key] = True
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Código de verificación inválido")

    LOGIN_ATTEMPTS.pop(throttle_key, None)
    LOGIN_LOCKS.pop(throttle_key, None)
    IP_LOGIN_ATTEMPTS.pop(client_host, None)
    IP_LOGIN_LOCKS.pop(client_host, None)
    
    # Obtener el nombre del rol y permisos
    rol_nombre = "vendedor"
    rol_id = user.rol_id
    user_permissions = []
    if rol_id:
        from sqlalchemy.orm import selectinload
        rol = db.query(models.Rol).options(
            selectinload(models.Rol.permisos)
        ).filter(models.Rol.id == rol_id).first()
        if rol:
            rol_nombre = rol.nombre
            user_permissions = [p.codigo for p in rol.permisos]
    
    # Obtener sucursal
    sucursal_nombre = None
    sucursal_id = user.sucursal_id
    if sucursal_id:
        suc = db.query(Sucursal).filter(Sucursal.id == sucursal_id).first()
        if suc:
            sucursal_nombre = suc.nombre
    
    token_data = {"sub": str(user.id)}
    access_token = create_access_token(data=token_data, expires_minutes=security_cfg["sesion_max_duracion"])
    refresh_token = create_refresh_token(data=token_data)
    register_login_device(db, user, client_host, request.headers.get("user-agent", ""))
    # 2FA obligatorio (config superadmin): si el usuario aún no lo tiene, entra
    # pero el frontend debe forzar el enrolamiento (igual que debe_cambiar_password).
    debe_configurar_2fa = bool(security_cfg["twofa_requerido"]) and not user.totp_habilitado and not is_superadmin(user)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user": {
            "id": str(user.id),
            "username": user.nombre_usuario,
            "nombre_completo": user.nombre_completo or user.nombre_usuario,
            "rol": rol_nombre,
        },
        "debe_cambiar_password": user.debe_cambiar_password,
        "debe_configurar_2fa": debe_configurar_2fa,
        "userRole": rol_nombre,
        "userPermissions": user_permissions,
        "sucursal_id": str(sucursal_id) if sucursal_id else None,
        "sucursal_nombre": sucursal_nombre
    }


@router.post("/refresh")
def refresh_token(request: Request, body: dict, db: Session = Depends(get_db)):
    token = body.get("refresh_token")
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token requerido")
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token inválido")
        usuario_id = payload.get("sub")
        if not usuario_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token inválido")
    except ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expirado")
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token inválido")

    user = db.query(models.Usuario).filter(models.Usuario.id == UUID(usuario_id)).first()
    if not user or not user.esta_activo:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario inválido")
    if user.cuenta_admin_id:
        cuenta = db.query(models.CuentaAdmin).filter(models.CuentaAdmin.id == user.cuenta_admin_id).first()
        if cuenta and cuenta.esta_activo is False:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="La cuenta administradora está suspendida")

    from app.modules.config.system_shutdown import assert_system_available
    assert_system_available(db, user)

    client_host = request.client.host if request.client else None
    validar_ip_usuario(db, user, client_host)

    from app.core.security_policy import token_esta_invalidado
    if token_esta_invalidado(db, user.id, payload.get("iat")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sesión revocada. Inicie sesión nuevamente.")

    security_cfg = get_security_config(db)
    return {
        "access_token": create_access_token(data={"sub": str(user.id)}, expires_minutes=security_cfg["sesion_max_duracion"]),
        "token_type": "bearer",
    }

@router.get("/me", response_model=schemas.Usuario)
def get_me(current_user: models.Usuario = Depends(get_current_user)):
    return current_user

@router.get("/me/context")
def get_me_context(current_user: models.Usuario = Depends(get_current_user)):
    rol = current_user.rol
    permisos = rol.permisos if rol and getattr(rol, 'permisos', None) else []
    sucursal = current_user.sucursal
    return {
        "id": str(current_user.id),
        "username": current_user.nombre_usuario,
        "nombre_completo": current_user.nombre_completo or current_user.nombre_usuario,
        "email": current_user.correo,
        "rol": rol.nombre if rol else None,
        "permisos": [p.codigo for p in permisos],
        "debe_cambiar_password": current_user.debe_cambiar_password,
        "sucursal_id": str(current_user.sucursal_id) if current_user.sucursal_id else None,
        "sucursal_nombre": sucursal.nombre if sucursal else None,
    }

@router.post("/usuarios", response_model=schemas.UsuarioCreateResponse, status_code=status.HTTP_201_CREATED)
def crear_usuario(usuario: schemas.UsuarioCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas"], "editar", "No autorizado: crear usuarios")
    from app.core.security import get_password_hash
    existente = db.query(models.Usuario).filter(
        (models.Usuario.nombre_usuario == usuario.nombre_usuario) | 
        (models.Usuario.correo == usuario.correo)
    ).first()
    if existente:
        raise HTTPException(status_code=400, detail="Usuario o correo ya existe")
    
    temp_password = generate_temporary_password()

    # El usuario debe cambiarla en su primer ingreso.
    debe_cambiar = True
    
    cuenta_admin_id = usuario.cuenta_admin_id if is_superadmin(current_user) else require_user_cuenta_admin(current_user)
    # Solo el superadmin puede marcar un admin como dueño (inmutable) de una cuenta.
    es_dueno = bool(usuario.es_dueno) and is_superadmin(current_user)
    # Anti-escalada: nadie crea un usuario con un rol por encima del suyo.
    _assert_puede_asignar_rol(db, current_user, usuario.rol_id)
    # Invariante: como máximo un admin dueño por cuenta.
    if es_dueno and db.query(models.Usuario).filter(
        models.Usuario.cuenta_admin_id == cuenta_admin_id,
        models.Usuario.es_dueno == True,
    ).first():
        raise HTTPException(status_code=400, detail="La cuenta administradora ya tiene un admin dueño")
    if usuario.sucursal_id:
        sucursal = db.query(Sucursal).filter(Sucursal.id == usuario.sucursal_id).first()
        if not sucursal:
            raise HTTPException(status_code=400, detail="Sucursal no encontrada")
        if sucursal.cuenta_admin_id != cuenta_admin_id:
            raise HTTPException(status_code=400, detail="La sucursal no pertenece a la cuenta administradora del usuario")

    db_usuario = models.Usuario(
        nombre_usuario=usuario.nombre_usuario,
        nombre_completo=usuario.nombre_completo,
        correo=usuario.correo,
        telefono=usuario.telefono,
        direccion=usuario.direccion,
        password_hash=get_password_hash(temp_password),
        rol_id=usuario.rol_id,
        cuenta_admin_id=cuenta_admin_id,
        sucursal_id=usuario.sucursal_id,
        debe_cambiar_password=debe_cambiar,
        es_dueno=es_dueno,
    )
    db.add(db_usuario)
    db.commit()
    db.refresh(db_usuario)
    background_tasks.add_task(manager.broadcast, "usuario_creado", {"usuario_id": str(db_usuario.id), "usuario_actor_id": str(current_user.id)})
    return {
        "id": db_usuario.id,
        "nombre_usuario": db_usuario.nombre_usuario,
        "nombre_completo": db_usuario.nombre_completo,
        "correo": db_usuario.correo,
        "telefono": db_usuario.telefono,
        "direccion": db_usuario.direccion,
        "rol_id": db_usuario.rol_id,
        "cuenta_admin_id": db_usuario.cuenta_admin_id,
        "sucursal_id": db_usuario.sucursal_id,
        "esta_activo": db_usuario.esta_activo,
        "es_dueno": db_usuario.es_dueno,
        "debe_cambiar_password": db_usuario.debe_cambiar_password,
        "creado_en": db_usuario.creado_en,
        "actualizado_en": db_usuario.actualizado_en,
        "temp_password": temp_password,
    }

@router.get("/usuarios", response_model=List[schemas.Usuario])
def listar_usuarios(db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    _require_perm(current_user, "personas", "No autorizado: usuarios")
    query = db.query(models.Usuario)
    if not is_superadmin(current_user):
        query = query.filter(models.Usuario.cuenta_admin_id == require_user_cuenta_admin(current_user))
    return query.offset(0).limit(100).all()

@router.get("/usuarios/con-rol", response_model=List[schemas.UsuarioConRol])
def listar_usuarios_con_rol(db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    _require_perm(current_user, "personas", "No autorizado: usuarios")
    from sqlalchemy.orm import selectinload
    usuarios = db.query(models.Usuario).options(
        selectinload(models.Usuario.rol).selectinload(models.Rol.permisos),
        selectinload(models.Usuario.sucursal)
    )
    if not is_superadmin(current_user):
        usuarios = usuarios.filter(models.Usuario.cuenta_admin_id == require_user_cuenta_admin(current_user))
    usuarios = usuarios.offset(0).limit(100).all()

    # Convert to schema-compatible format
    result = []
    for u in usuarios:
        user_dict = {
            "id": str(u.id),
            "nombre_usuario": u.nombre_usuario,
            "nombre_completo": u.nombre_completo,
            "correo": u.correo,
            "telefono": u.telefono,
            "direccion": u.direccion,
            "rol_id": str(u.rol_id),
            "cuenta_admin_id": str(u.cuenta_admin_id) if u.cuenta_admin_id else None,
            "sucursal_id": str(u.sucursal_id) if u.sucursal_id else None,
            "esta_activo": u.esta_activo,
            "es_dueno": u.es_dueno,
            "debe_cambiar_password": u.debe_cambiar_password,
            "creado_en": u.creado_en,
            "actualizado_en": u.actualizado_en,
            "rol": None,
            "sucursal": None
        }
        if u.rol:
            user_dict["rol"] = {
                "id": str(u.rol.id),
                "nombre": u.rol.nombre,
                "descripcion": u.rol.descripcion,
                "creado_en": u.rol.creado_en,
                "permisos": [{"id": str(p.id), "codigo": p.codigo, "nombre": p.nombre, "descripcion": p.descripcion} for p in u.rol.permisos]
            }
        if u.sucursal:
            user_dict["sucursal"] = {
                "id": str(u.sucursal.id),
                "nombre": u.sucursal.nombre,
                "direccion": u.sucursal.direccion
            }
        result.append(user_dict)

    return result

@router.get("/sucursales", response_model=List[dict])
def listar_sucursales(incluir_inactivos: bool = False, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["personas", "sucursales"], "No autorizado: sucursales")
    query = db.query(Sucursal)
    if not is_superadmin(current_user):
        query = query.filter(Sucursal.cuenta_admin_id == require_user_cuenta_admin(current_user))
    if not incluir_inactivos:
        query = query.filter(Sucursal.esta_activo == True)
    sucursales = query.all()
    return [{"id": str(s.id), "nombre": s.nombre, "direccion": s.direccion} for s in sucursales]

@router.get("/usuarios/{usuario_id}", response_model=schemas.Usuario)
def obtener_usuario(usuario_id: UUID, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    _require_perm(current_user, "personas", "No autorizado: usuarios")
    usuario = db.query(models.Usuario).filter(models.Usuario.id == usuario_id).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    assert_cuenta_admin_access(current_user, usuario.cuenta_admin_id)
    return usuario

@router.put("/usuarios/{usuario_id}", response_model=schemas.Usuario)
def actualizar_usuario(usuario_id: UUID, usuario: schemas.UsuarioUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas"], "editar", "No autorizado: editar")
    from sqlalchemy.orm import selectinload
    db_usuario = db.query(models.Usuario).options(selectinload(models.Usuario.rol)).filter(models.Usuario.id == usuario_id).first()
    if not db_usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    assert_cuenta_admin_access(current_user, db_usuario.cuenta_admin_id)

    # Verificar si el usuario objetivo es admin (proteger edición)
    if db_usuario.rol and db_usuario.rol.nombre == "admin":
        # Solo permitir si el usuario actual también es admin
        if not (is_admin(current_user) or is_superadmin(current_user)):
            raise HTTPException(status_code=403, detail="Solo un administrador puede modificar a otro administrador")

    # El admin dueño es inmutable para todos, sin excepción, en rol/cuenta/estado
    # (ni siquiera superadmin ni el propio dueño pueden cambiarlos por esta vía).
    # Los campos de perfil (nombre/telefono/correo) solo los puede tocar el propio dueño.
    if db_usuario.es_dueno:
        data_solicitada = usuario.model_dump(exclude_unset=True)
        campos_protegidos = {'rol_id', 'cuenta_admin_id', 'esta_activo'}
        if campos_protegidos & data_solicitada.keys():
            raise HTTPException(status_code=403, detail="El admin dueño no puede modificarse")
        if db_usuario.id != current_user.id:
            raise HTTPException(status_code=403, detail="El admin dueño no puede modificarse")

    # Anti-escalada: no se puede promover a un usuario a un rol superior al propio.
    _assert_puede_asignar_rol(db, current_user, usuario.model_dump(exclude_unset=True).get('rol_id'))

    data = usuario.model_dump(exclude_unset=True)
    if not is_superadmin(current_user):
        data.pop('cuenta_admin_id', None)
    for key, value in data.items():
        setattr(db_usuario, key, value)
    
    db.commit()
    db.refresh(db_usuario)
    background_tasks.add_task(manager.broadcast, "usuario_actualizado", {"usuario_id": str(db_usuario.id), "usuario_actor_id": str(current_user.id)})
    return db_usuario

@router.delete("/usuarios/{usuario_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_usuario(usuario_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas"], "eliminar", "No autorizado: eliminar")
    db_usuario = db.query(models.Usuario).filter(models.Usuario.id == usuario_id).first()
    if not db_usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    assert_cuenta_admin_access(current_user, db_usuario.cuenta_admin_id)

    if db_usuario.es_dueno:
        raise HTTPException(status_code=403, detail="El admin dueño no puede eliminarse")

    # Verificar si el usuario objetivo es admin
    usuario_es_admin = db_usuario.rol and db_usuario.rol.nombre == "admin"
    current_es_admin = is_admin(current_user) or is_superadmin(current_user)

    if usuario_es_admin and not current_es_admin:
        raise HTTPException(status_code=403, detail="Solo un administrador puede eliminar a otro administrador")

    # No permitir auto-eliminación
    if db_usuario.id == current_user.id:
        raise HTTPException(status_code=400, detail="No puedes eliminar tu propia cuenta")

    db.delete(db_usuario)
    db.commit()
    background_tasks.add_task(manager.broadcast, "usuario_eliminado", {"usuario_id": str(usuario_id), "usuario_actor_id": str(current_user.id)})
    return None

@router.patch("/usuarios/{usuario_id}/toggle-activo", response_model=schemas.Usuario)
def toggle_activo(usuario_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas"], "editar", "No autorizado: editar")
    usuario = db.query(models.Usuario).filter(models.Usuario.id == usuario_id).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    assert_cuenta_admin_access(current_user, usuario.cuenta_admin_id)

    if usuario.es_dueno:
        raise HTTPException(status_code=403, detail="El admin dueño no puede desactivarse")

    if usuario.id == current_user.id:
        raise HTTPException(status_code=400, detail="No puedes desactivar tu propia cuenta")

    # Verificar si el usuario objetivo es admin
    usuario_es_admin = usuario.rol and usuario.rol.nombre == "admin"
    current_es_admin = is_admin(current_user) or is_superadmin(current_user)
    
    if usuario_es_admin and not current_es_admin:
        raise HTTPException(status_code=403, detail="Solo un administrador puede cambiar el estado de otro administrador")
    
    usuario.esta_activo = not usuario.esta_activo
    db.commit()
    db.refresh(usuario)
    background_tasks.add_task(manager.broadcast, "usuario_actualizado", {"usuario_id": str(usuario.id), "esta_activo": usuario.esta_activo, "usuario_actor_id": str(current_user.id)})
    return usuario

@router.get("/roles", response_model=List[schemas.Rol])
def listar_roles(db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    _require_perm(current_user, "personas", "No autorizado: roles")
    from sqlalchemy.orm import selectinload
    query = db.query(models.Rol).options(selectinload(models.Rol.permisos)).filter(models.Rol.nombre != "almacenista")
    if not is_superadmin(current_user):
        # El rol superadmin no se ofrece a nadie más (defensa en profundidad de la anti-escalada).
        query = query.filter(models.Rol.nombre != "superadmin")
    return query.all()

@router.post("/roles", response_model=schemas.Rol, status_code=status.HTTP_201_CREATED)
def crear_rol(rol: schemas.RolCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    existente = db.query(models.Rol).filter(models.Rol.nombre == rol.nombre).first()
    if existente:
        raise HTTPException(status_code=400, detail="Rol ya existe")
    
    db_rol = models.Rol(nombre=rol.nombre, descripcion=rol.descripcion)
    if rol.permisos:
        db_rol.permisos = db.query(models.Permiso).filter(models.Permiso.id.in_(rol.permisos)).all()
    
    db.add(db_rol)
    db.commit()
    background_tasks.add_task(manager.broadcast, "rol_creado", {"rol_id": str(db_rol.id), "usuario_actor_id": str(current_user.id)})
    # Ensure permisos relationship is loaded for response
    from sqlalchemy.orm import selectinload
    return db.query(models.Rol).options(selectinload(models.Rol.permisos)).filter(models.Rol.id == db_rol.id).first()

@router.delete("/roles/{rol_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_rol(rol_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    db_rol = db.query(models.Rol).filter(models.Rol.id == rol_id).first()
    if not db_rol:
        raise HTTPException(status_code=404, detail="Rol no encontrado")
    if db_rol.nombre == "admin":
        raise HTTPException(status_code=400, detail="No se puede eliminar el rol de administrador")
    # Check if any user uses this role
    usuarios_con_rol = db.query(models.Usuario).filter(models.Usuario.rol_id == rol_id).first()
    if usuarios_con_rol:
        raise HTTPException(status_code=400, detail="No se puede eliminar un rol que tiene usuarios asignados")
    db.delete(db_rol)
    db.commit()
    background_tasks.add_task(manager.broadcast, "rol_eliminado", {"rol_id": str(rol_id), "usuario_actor_id": str(current_user.id)})
    return None

@router.put("/roles/{rol_id}", response_model=schemas.Rol)
def actualizar_rol(rol_id: UUID, rol: schemas.RolUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    db_rol = db.query(models.Rol).filter(models.Rol.id == rol_id).first()
    if not db_rol:
        raise HTTPException(status_code=404, detail="Rol no encontrado")
    if db_rol.nombre == "admin" and rol.nombre and rol.nombre != "admin":
        raise HTTPException(status_code=400, detail="No se puede cambiar el nombre del rol admin")
    if db_rol.nombre == "admin" and rol.permisos is not None:
        raise HTTPException(status_code=400, detail="No se pueden modificar los permisos del rol admin")
    if rol.nombre:
        db_rol.nombre = rol.nombre
    if rol.descripcion is not None:
        db_rol.descripcion = rol.descripcion
    if rol.permisos is not None:
        db_rol.permisos = db.query(models.Permiso).filter(models.Permiso.id.in_(rol.permisos)).all()
    db.commit()
    background_tasks.add_task(manager.broadcast, "rol_actualizado", {"rol_id": str(rol_id), "usuario_actor_id": str(current_user.id)})
    # Ensure permisos relationship is loaded for response
    from sqlalchemy.orm import selectinload
    return db.query(models.Rol).options(selectinload(models.Rol.permisos)).filter(models.Rol.id == rol_id).first()

@router.get("/permisos", response_model=List[schemas.Permiso])
def listar_permisos(db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    _require_perm(current_user, "personas", "No autorizado: roles")
    seed_permisos(db)
    return db.query(models.Permiso).all()

@router.post("/permisos", response_model=schemas.Permiso, status_code=status.HTTP_201_CREATED)
def crear_permiso(permiso: schemas.PermisoCreate, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    
    # Verificar si ya existe
    existe = db.query(models.Permiso).filter(models.Permiso.codigo == permiso.codigo).first()
    if existe:
        raise HTTPException(status_code=400, detail="El código de permiso ya existe")
    
    db_permiso = models.Permiso(**permiso.model_dump())
    db.add(db_permiso)
    db.commit()
    db.refresh(db_permiso)
    return db_permiso

@router.post("/usuarios/{usuario_id}/reset-password", response_model=schemas.PasswordResetResponse)
def reset_password(usuario_id: UUID, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    from app.core.security import reset_password_temporarily
    from sqlalchemy.orm import selectinload
    if not (is_admin(current_user) or is_superadmin(current_user)):
        raise HTTPException(status_code=403, detail="Solo el administrador puede resetear contraseñas")

    usuario = db.query(models.Usuario).options(selectinload(models.Usuario.rol)).filter(models.Usuario.id == usuario_id).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    assert_cuenta_admin_access(current_user, usuario.cuenta_admin_id)

    if usuario.id == current_user.id:
        raise HTTPException(status_code=400, detail="Usa 'cambiar contraseña' para tu propia cuenta")
    # El admin dueño solo lo recupera el superadmin (vía /superadmin/seguridad/recovery).
    if usuario.es_dueno and not is_superadmin(current_user):
        raise HTTPException(status_code=403, detail="Solo el superadministrador puede resetear la contraseña del admin dueño")

    temp_password = reset_password_temporarily(db, usuario)

    return {"temp_password": temp_password, "mensaje": "Contraseña reseteada correctamente"}

@router.post("/usuarios/{usuario_id}/cambiar-password")
def cambiar_password(usuario_id: UUID, body: schemas.CambiarPasswordRequest, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    from app.core.security import get_password_hash
    
    usuario = db.query(models.Usuario).filter(models.Usuario.id == usuario_id).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    
    if usuario.id != current_user.id:
        raise HTTPException(status_code=403, detail="No puedes cambiar la contraseña de otro usuario")

    validar_password(get_security_config(db), body.new_password)

    usuario.password_hash = get_password_hash(body.new_password)
    usuario.debe_cambiar_password = False
    db.commit()
    
    return {"mensaje": "Contraseña cambiada correctamente"}


@router.get("/usuarios-activos")
def usuarios_activos(current_user: models.Usuario = Depends(get_current_user)):
    return {"usuarios": manager.get_active_users()}


# ─── 2FA self-service (cualquier usuario autenticado gestiona SU propio 2FA) ───
# Necesario para que `2fa_requerido` (config superadmin) sea aplicable a los admins,
# que antes no tenían ninguna vía de enrolamiento.

from pydantic import BaseModel as _BaseModel


class TwoFACodigo(_BaseModel):
    codigo: str


_TWOFA_BACKUP_CODES = 8


@router.get("/2fa/estado")
def mi_2fa_estado(current_user: models.Usuario = Depends(get_current_user)):
    return {"habilitado": bool(current_user.totp_habilitado)}


@router.post("/2fa/iniciar")
def mi_2fa_iniciar(db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    import io
    import pyotp
    import qrcode
    import qrcode.image.svg

    if current_user.totp_habilitado:
        raise HTTPException(status_code=400, detail="El 2FA ya está activo en esta cuenta")
    secret = pyotp.random_base32()
    current_user.totp_secret = secret
    db.commit()
    otpauth_uri = pyotp.totp.TOTP(secret).provisioning_uri(name=current_user.nombre_usuario, issuer_name="Ferretería Unión")
    buf = io.BytesIO()
    qrcode.make(otpauth_uri, image_factory=qrcode.image.svg.SvgPathImage).save(buf)
    return {"secret": secret, "otpauth_uri": otpauth_uri, "qr_svg": buf.getvalue().decode("utf-8")}


@router.post("/2fa/activar")
def mi_2fa_activar(body: TwoFACodigo, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    import json as _json
    import secrets as _secrets
    import pyotp
    from app.core.security import get_password_hash

    if not current_user.totp_secret:
        raise HTTPException(status_code=400, detail="Primero debe iniciar la configuración del 2FA")
    if not pyotp.TOTP(current_user.totp_secret).verify(body.codigo.strip(), valid_window=1):
        raise HTTPException(status_code=400, detail="Código de verificación inválido")
    backup_codes = [_secrets.token_hex(4).upper() for _ in range(_TWOFA_BACKUP_CODES)]
    current_user.totp_habilitado = True
    current_user.totp_backup_codes = _json.dumps([get_password_hash(c) for c in backup_codes])
    db.commit()
    return {"mensaje": "2FA activado exitosamente", "codigos_respaldo": backup_codes}


@router.post("/2fa/desactivar")
def mi_2fa_desactivar(body: TwoFACodigo, db: Session = Depends(get_db), current_user: models.Usuario = Depends(get_current_user)):
    from app.core.security import verify_totp_or_backup_code

    if not current_user.totp_habilitado:
        raise HTTPException(status_code=400, detail="El 2FA no está activo en esta cuenta")
    if not verify_totp_or_backup_code(db, current_user, body.codigo):
        raise HTTPException(status_code=400, detail="Código de verificación inválido")
    current_user.totp_secret = None
    current_user.totp_habilitado = False
    current_user.totp_backup_codes = None
    db.commit()
    return {"mensaje": "2FA desactivado exitosamente"}
