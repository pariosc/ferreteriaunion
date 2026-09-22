from datetime import date, datetime, timedelta
import io
import json
import secrets
from collections import defaultdict
from typing import Optional, List, Dict, Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pyotp
import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import LogAuditoria, get_current_ip
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.licencia import estado_licencia, exigir_autorizacion_nueva_cuenta
from app.core.scope import assert_superadmin, is_superadmin
from app.core.security import generate_temporary_password, get_password_hash, reset_password_temporarily, verify_totp_or_backup_code
from app.core.security_policy import invalidar_sesiones_usuario, normalizar_whitelist
from app.core.timezone import local_day_to_utc_range, utc_to_local_iso
from app.modules.auth.models import CuentaAdmin, Rol, Usuario
from app.modules.config.models import ConfiguracionSistema
from app.modules.interadmin.models import TransferenciaInteradmin
from app.modules.inventory.models import Almacen, Sucursal
from app.modules.superadmin.security_devices import list_devices, unlink_device


class RecoveryRequest(BaseModel):
    username: str
    confirmar_dueno: bool = False


class RecoveryResponse(BaseModel):
    username: str
    temp_password: str
    mensaje: str


class PoliticaPassword(BaseModel):
    min_longitud: int = 8
    requerir_mayusculas: bool = True
    requerir_numeros: bool = True
    requerir_especiales: bool = False


class ConfiguracionSeguridad(BaseModel):
    whitelist_habilitada: bool = False
    whitelist_ips: list[str] = Field(default_factory=list)
    twofa_requerido: bool = False
    politica_password: PoliticaPassword = Field(default_factory=PoliticaPassword)
    sesion_max_duracion: int = 60

    @field_validator("whitelist_ips")
    @classmethod
    def validar_whitelist(cls, value: list[str]) -> list[str]:
        return normalizar_whitelist(value)

    @model_validator(mode="after")
    def validar_whitelist_activa(self):
        if self.whitelist_habilitada and not self.whitelist_ips:
            raise ValueError("Agregue al menos una IP o red CIDR antes de activar la whitelist")
        return self


class TwoFACodeRequest(BaseModel):
    codigo: str


TWOFA_BACKUP_CODES_COUNT = 8


router = APIRouter(prefix="/superadmin", tags=["Superadmin"])
SECURITY_CONFIG_KEY = "SUPERADMIN_SECURITY_CONFIG"


class CuentaAdminRequest(BaseModel):
    nombre: str
    codigo: str
    esta_activo: bool = True
    clave_propietario: Optional[str] = Field(default=None, max_length=200)


class CuentaAdminUpdate(BaseModel):
    nombre: Optional[str] = None
    codigo: Optional[str] = None
    esta_activo: Optional[bool] = None


class DuenoCuentaRequest(BaseModel):
    nombre_usuario: str = Field(min_length=3, max_length=50)
    nombre_completo: str = Field(min_length=2, max_length=150)
    correo: str = Field(min_length=5, max_length=120)
    telefono: Optional[str] = Field(default=None, max_length=20)

    @field_validator("nombre_usuario", "nombre_completo", "correo", "telefono")
    @classmethod
    def limpiar_texto(cls, value: Optional[str]):
        return value.strip() if isinstance(value, str) else value

    @field_validator("nombre_usuario", "nombre_completo")
    @classmethod
    def validar_obligatorio(cls, value: str) -> str:
        if not value:
            raise ValueError("Campo obligatorio")
        return value

    @field_validator("correo")
    @classmethod
    def validar_correo(cls, value: str) -> str:
        value = value.lower()
        if "@" not in value or value.startswith("@") or value.endswith("@"):
            raise ValueError("Correo inválido")
        return value


class DuenoCuentaUpdate(BaseModel):
    nombre_usuario: Optional[str] = Field(default=None, min_length=3, max_length=50)
    nombre_completo: Optional[str] = Field(default=None, min_length=2, max_length=150)
    correo: Optional[str] = Field(default=None, min_length=5, max_length=120)
    telefono: Optional[str] = Field(default=None, max_length=20)

    @field_validator("nombre_usuario", "nombre_completo", "correo", "telefono")
    @classmethod
    def limpiar_texto(cls, value: Optional[str]):
        return value.strip() if isinstance(value, str) else value

    @field_validator("correo")
    @classmethod
    def validar_correo(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        value = value.lower()
        if "@" not in value or value.startswith("@") or value.endswith("@"):
            raise ValueError("Correo inválido")
        return value


class CuentaAdminConDuenoRequest(CuentaAdminRequest):
    dueno: DuenoCuentaRequest


def _backup_config(db: Session) -> dict[str, str]:
    keys = [
        "BACKUP_AUTOMATICO_ENABLED",
        "BACKUP_AUTOMATICO_DIRECTORY",
        "BACKUP_AUTOMATICO_LAST_RUN_AT",
        "BACKUP_AUTOMATICO_LAST_STATUS",
        "BACKUP_AUTOMATICO_LAST_ERROR",
    ]
    rows = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave.in_(keys)).all()
    return {row.clave: row.valor or "" for row in rows}


def _security_config_dict(db: Session) -> dict:
    defaults = ConfiguracionSeguridad().model_dump()
    row = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave == SECURITY_CONFIG_KEY).first()
    if not row or not row.valor:
        return defaults
    try:
        data = json.loads(row.valor)
    except json.JSONDecodeError:
        return defaults
    merged = {**defaults, **data}
    if "whitelist_habilitada" not in data:
        merged["whitelist_habilitada"] = bool(data.get("whitelist_ips"))
    try:
        return ConfiguracionSeguridad(**merged).model_dump()
    except ValidationError:
        # Una configuración legacy dañada debe seguir visible para que el
        # superadmin pueda corregirla, pero no se considera una lista válida.
        defaults["whitelist_habilitada"] = bool(merged.get("whitelist_habilitada"))
        defaults["whitelist_ips"] = [
            str(ip).strip() for ip in (merged.get("whitelist_ips") or []) if str(ip).strip()
        ]
        return defaults


def _security_config_response(data: dict, client_host: str | None = None) -> dict:
    response = {
        "whitelist_habilitada": bool(data.get("whitelist_habilitada", bool(data.get("whitelist_ips")))),
        "whitelist_ips": data.get("whitelist_ips", []),
        "2fa_requerido": bool(data.get("twofa_requerido", False)),
        "politica_password": data.get("politica_password", PoliticaPassword().model_dump()),
        "sesion_max_duracion": data.get("sesion_max_duracion", 60),
    }
    if client_host:
        response["ip_detectada"] = client_host
    return response


def _dueno_response(usuario: Usuario | None) -> dict | None:
    if not usuario:
        return None
    return {
        "id": str(usuario.id),
        "nombre_usuario": usuario.nombre_usuario,
        "nombre_completo": usuario.nombre_completo,
        "correo": usuario.correo,
        "telefono": usuario.telefono,
        "esta_activo": usuario.esta_activo,
        "debe_cambiar_password": usuario.debe_cambiar_password,
    }


def _cuenta_response(cuenta: CuentaAdmin, counts: dict[str, Any] | None = None) -> dict:
    counts = counts or {}
    usuarios = counts.get("usuarios", {}).get(cuenta.id, 0)
    sucursales = counts.get("sucursales", {}).get(cuenta.id, 0)
    almacenes = counts.get("almacenes", {}).get(cuenta.id, 0)
    return {
        "id": str(cuenta.id),
        "nombre": cuenta.nombre,
        "codigo": cuenta.codigo,
        "esta_activo": cuenta.esta_activo,
        "creado_en": utc_to_local_iso(cuenta.creado_en),
        "usuarios": usuarios,
        "sucursales": sucursales,
        "almacenes": almacenes,
        "dueno": _dueno_response(counts.get("duenos", {}).get(cuenta.id)),
    }


def _cuenta_counts(db: Session, cuenta_ids: list[UUID]) -> dict[str, Any]:
    if not cuenta_ids:
        return {"usuarios": {}, "sucursales": {}, "almacenes": {}, "duenos": {}}
    usuarios = dict(
        db.query(Usuario.cuenta_admin_id, func.count(Usuario.id))
        .filter(Usuario.cuenta_admin_id.in_(cuenta_ids))
        .group_by(Usuario.cuenta_admin_id)
        .all()
    )
    sucursales = dict(
        db.query(Sucursal.cuenta_admin_id, func.count(Sucursal.id))
        .filter(Sucursal.cuenta_admin_id.in_(cuenta_ids))
        .group_by(Sucursal.cuenta_admin_id)
        .all()
    )
    almacenes = dict(
        db.query(Almacen.cuenta_admin_id, func.count(Almacen.id))
        .filter(Almacen.cuenta_admin_id.in_(cuenta_ids))
        .group_by(Almacen.cuenta_admin_id)
        .all()
    )
    duenos = {
        usuario.cuenta_admin_id: usuario
        for usuario in db.query(Usuario).filter(
            Usuario.cuenta_admin_id.in_(cuenta_ids),
            Usuario.es_dueno == True,
        ).all()
    }
    return {"usuarios": usuarios, "sucursales": sucursales, "almacenes": almacenes, "duenos": duenos}


def _crear_dueno_cuenta(db: Session, cuenta: CuentaAdmin, data: DuenoCuentaRequest) -> tuple[Usuario, str]:
    dueno_existente = db.query(Usuario).filter(
        Usuario.cuenta_admin_id == cuenta.id,
        Usuario.es_dueno == True,
    ).first()
    if dueno_existente:
        raise HTTPException(status_code=400, detail="La cuenta administradora ya tiene un admin dueño")

    nombre_usuario = data.nombre_usuario.strip()
    correo = data.correo.strip().lower()
    duplicado = db.query(Usuario).filter(or_(
        func.lower(Usuario.nombre_usuario) == nombre_usuario.lower(),
        func.lower(Usuario.correo) == correo,
    )).first()
    if duplicado:
        raise HTTPException(status_code=400, detail="El usuario o correo del dueño ya existe")

    rol_admin = db.query(Rol).filter(func.lower(Rol.nombre) == "admin").first()
    if not rol_admin:
        raise HTTPException(status_code=500, detail="No existe el rol administrador")

    temp_password = generate_temporary_password()
    usuario = Usuario(
        nombre_usuario=nombre_usuario,
        nombre_completo=data.nombre_completo.strip(),
        correo=correo,
        telefono=data.telefono or None,
        password_hash=get_password_hash(temp_password),
        rol_id=rol_admin.id,
        cuenta_admin_id=cuenta.id,
        sucursal_id=None,
        esta_activo=True,
        es_dueno=True,
        debe_cambiar_password=True,
    )
    db.add(usuario)
    db.flush()
    return usuario, temp_password


@router.get("/inicio")
def inicio_superadmin(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    admins_activos = db.query(func.count(CuentaAdmin.id)).filter(CuentaAdmin.esta_activo == True).scalar() or 0
    admins_suspendidos = db.query(func.count(CuentaAdmin.id)).filter(CuentaAdmin.esta_activo == False).scalar() or 0
    transferencias_pendientes = db.query(func.count(TransferenciaInteradmin.id)).filter(
        TransferenciaInteradmin.estado.in_(["borrador", "enviada"])
    ).scalar() or 0
    backup = _backup_config(db)
    last_status = backup.get("BACKUP_AUTOMATICO_LAST_STATUS") or None
    backup_enabled = backup.get("BACKUP_AUTOMATICO_ENABLED", "false").lower() == "true"
    last_run_at = backup.get("BACKUP_AUTOMATICO_LAST_RUN_AT") or None
    backup_stale = backup_enabled and not last_run_at
    if backup_enabled and last_run_at:
        try:
            parsed = datetime.fromisoformat(last_run_at)
            bolivia_tz = ZoneInfo("America/La_Paz")
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=bolivia_tz)
            backup_stale = datetime.now(bolivia_tz) - parsed.astimezone(bolivia_tz) > timedelta(hours=26)
        except ValueError:
            backup_stale = True
    alertas = []
    if transferencias_pendientes:
        alertas.append({"tipo": "transferencias", "nivel": "warning", "mensaje": f"{transferencias_pendientes} transferencias requieren revisión"})
    if last_status == "error":
        alertas.append({"tipo": "backup", "nivel": "critical", "mensaje": backup.get("BACKUP_AUTOMATICO_LAST_ERROR") or "Último backup con error"})
    elif last_status == "partial":
        alertas.append({"tipo": "backup", "nivel": "warning", "mensaje": backup.get("BACKUP_AUTOMATICO_LAST_ERROR") or "Backup local correcto; falló la copia externa"})
    if backup_stale:
        alertas.append({"tipo": "backup", "nivel": "critical", "mensaje": "No existe un backup reciente dentro de las últimas 26 horas"})
    if not backup_enabled:
        alertas.append({"tipo": "backup", "nivel": "warning", "mensaje": "Backup automático desactivado"})
    return {
        "admins_activos": admins_activos,
        "admins_suspendidos": admins_suspendidos,
        "transferencias_pendientes": transferencias_pendientes,
        "alertas_criticas": len([a for a in alertas if a["nivel"] == "critical"]),
        "alertas": alertas,
        "ultimo_backup": {
            "enabled": backup_enabled,
            "directory": backup.get("BACKUP_AUTOMATICO_DIRECTORY") or None,
            "last_run_at": last_run_at,
            "last_status": last_status,
            "last_error": backup.get("BACKUP_AUTOMATICO_LAST_ERROR") or None,
        },
    }


@router.get("/licencia")
def obtener_estado_licencia(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    """Cupo de cuentas admin y si crear otra exige la clave del propietario."""
    assert_superadmin(current_user)
    return estado_licencia(db)


@router.get("/cuentas-admin")
def listar_cuentas_admin(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    cuentas = db.query(CuentaAdmin).order_by(CuentaAdmin.creado_en.desc()).all()
    counts = _cuenta_counts(db, [cuenta.id for cuenta in cuentas])
    return [_cuenta_response(cuenta, counts) for cuenta in cuentas]


@router.post("/cuentas-admin", status_code=status.HTTP_201_CREATED)
def crear_cuenta_admin(data: CuentaAdminRequest, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    nombre = data.nombre.strip()
    codigo = data.codigo.strip().lower()
    if not nombre or not codigo:
        raise HTTPException(status_code=400, detail="Nombre y código son obligatorios")
    existe = db.query(CuentaAdmin).filter(CuentaAdmin.codigo == codigo).first()
    if existe:
        raise HTTPException(status_code=400, detail="El código ya existe")
    exigir_autorizacion_nueva_cuenta(db, current_user.id, data.clave_propietario)
    cuenta = CuentaAdmin(nombre=nombre, codigo=codigo, esta_activo=data.esta_activo)
    db.add(cuenta)
    db.commit()
    db.refresh(cuenta)
    counts = _cuenta_counts(db, [cuenta.id])
    return _cuenta_response(cuenta, counts)


@router.post("/cuentas-admin/con-dueno", status_code=status.HTTP_201_CREATED)
def crear_cuenta_admin_con_dueno(
    data: CuentaAdminConDuenoRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Crea la cuenta y su primer administrador en una sola transacción."""
    assert_superadmin(current_user)
    nombre = data.nombre.strip()
    codigo = data.codigo.strip().lower()
    if not nombre or not codigo:
        raise HTTPException(status_code=400, detail="Nombre y código son obligatorios")
    if db.query(CuentaAdmin).filter(func.lower(CuentaAdmin.codigo) == codigo).first():
        raise HTTPException(status_code=400, detail="El código ya existe")
    exigir_autorizacion_nueva_cuenta(db, current_user.id, data.clave_propietario)

    try:
        cuenta = CuentaAdmin(nombre=nombre, codigo=codigo, esta_activo=data.esta_activo)
        db.add(cuenta)
        db.flush()
        dueno, temp_password = _crear_dueno_cuenta(db, cuenta, data.dueno)
        db.add(LogAuditoria(
            usuario_id=str(current_user.id),
            accion="CREATE",
            tabla_afectada="cuentas_admin",
            registro_id=str(cuenta.id),
            datos_nuevos={
                "evento": "cuenta_admin_con_dueno_creada",
                "codigo": cuenta.codigo,
                "dueno_id": str(dueno.id),
                "dueno_usuario": dueno.nombre_usuario,
            },
            ip_origen=(request.client.host if request.client else None) or get_current_ip(),
        ))
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="El código, usuario o correo ya existe")

    db.refresh(cuenta)
    db.refresh(dueno)
    counts = _cuenta_counts(db, [cuenta.id])
    return {
        "cuenta": _cuenta_response(cuenta, counts),
        "dueno": _dueno_response(dueno),
        "temp_password": temp_password,
    }


@router.post("/cuentas-admin/{cuenta_id}/dueno", status_code=status.HTTP_201_CREATED)
def crear_dueno_cuenta_existente(
    cuenta_id: UUID,
    data: DuenoCuentaRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Repara una cuenta existente que todavía no tiene administrador dueño."""
    assert_superadmin(current_user)
    cuenta = db.query(CuentaAdmin).filter(CuentaAdmin.id == cuenta_id).first()
    if not cuenta:
        raise HTTPException(status_code=404, detail="Cuenta admin no encontrada")

    try:
        dueno, temp_password = _crear_dueno_cuenta(db, cuenta, data)
        db.add(LogAuditoria(
            usuario_id=str(current_user.id),
            accion="CREATE",
            tabla_afectada="usuarios",
            registro_id=str(dueno.id),
            datos_nuevos={
                "evento": "admin_dueno_creado",
                "cuenta_admin_id": str(cuenta.id),
                "dueno_usuario": dueno.nombre_usuario,
            },
            ip_origen=(request.client.host if request.client else None) or get_current_ip(),
        ))
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="El usuario o correo del dueño ya existe")

    db.refresh(dueno)
    return {
        "cuenta_id": str(cuenta.id),
        "dueno": _dueno_response(dueno),
        "temp_password": temp_password,
    }


@router.put("/cuentas-admin/{cuenta_id}/dueno")
def actualizar_dueno_cuenta(
    cuenta_id: UUID,
    data: DuenoCuentaUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Edita usuario/correo/nombre/teléfono del admin dueño; no toca contraseña ni estado."""
    assert_superadmin(current_user)
    cuenta = db.query(CuentaAdmin).filter(CuentaAdmin.id == cuenta_id).first()
    if not cuenta:
        raise HTTPException(status_code=404, detail="Cuenta admin no encontrada")
    dueno = db.query(Usuario).filter(
        Usuario.cuenta_admin_id == cuenta_id,
        Usuario.es_dueno == True,
    ).first()
    if not dueno:
        raise HTTPException(status_code=404, detail="La cuenta todavía no tiene un administrador dueño")

    values = data.model_dump(exclude_unset=True)
    for key in ("nombre_usuario", "nombre_completo", "correo"):
        if key in values and not values[key]:
            raise HTTPException(status_code=400, detail="Campo obligatorio")

    nombre_usuario = values.get("nombre_usuario", dueno.nombre_usuario)
    correo = values.get("correo", dueno.correo)
    duplicado = db.query(Usuario.id).filter(
        Usuario.id != dueno.id,
        or_(
            func.lower(Usuario.nombre_usuario) == nombre_usuario.lower(),
            func.lower(Usuario.correo) == correo.lower(),
        ),
    ).first()
    if duplicado:
        raise HTTPException(status_code=400, detail="El usuario o correo ya está en uso por otra cuenta")

    if "nombre_usuario" in values:
        dueno.nombre_usuario = nombre_usuario
    if "correo" in values:
        dueno.correo = correo
    if "nombre_completo" in values:
        dueno.nombre_completo = values["nombre_completo"]
    if "telefono" in values:
        dueno.telefono = values["telefono"] or None

    db.add(LogAuditoria(
        usuario_id=str(current_user.id),
        accion="UPDATE",
        tabla_afectada="usuarios",
        registro_id=str(dueno.id),
        datos_nuevos={
            "evento": "admin_dueno_actualizado",
            "cuenta_admin_id": str(cuenta.id),
            "campos": list(values.keys()),
        },
        ip_origen=(request.client.host if request.client else None) or get_current_ip(),
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="El usuario o correo ya está en uso por otra cuenta")
    db.refresh(dueno)
    return _dueno_response(dueno)


@router.put("/cuentas-admin/{cuenta_id}")
def actualizar_cuenta_admin(cuenta_id: UUID, data: CuentaAdminUpdate, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    cuenta = db.query(CuentaAdmin).filter(CuentaAdmin.id == cuenta_id).first()
    if not cuenta:
        raise HTTPException(status_code=404, detail="Cuenta admin no encontrada")
    if data.codigo is not None:
        codigo = data.codigo.strip().lower()
        if not codigo:
            raise HTTPException(status_code=400, detail="Código inválido")
        existe = db.query(CuentaAdmin).filter(CuentaAdmin.codigo == codigo, CuentaAdmin.id != cuenta_id).first()
        if existe:
            raise HTTPException(status_code=400, detail="El código ya existe")
        cuenta.codigo = codigo
    if data.nombre is not None:
        nombre = data.nombre.strip()
        if not nombre:
            raise HTTPException(status_code=400, detail="Nombre inválido")
        cuenta.nombre = nombre
    if data.esta_activo is not None:
        cuenta.esta_activo = data.esta_activo
    db.commit()
    db.refresh(cuenta)
    counts = _cuenta_counts(db, [cuenta.id])
    return _cuenta_response(cuenta, counts)


@router.get("/asignaciones")
def asignaciones_superadmin(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    cuentas = db.query(CuentaAdmin).order_by(CuentaAdmin.nombre.asc()).all()
    cuenta_ids = [cuenta.id for cuenta in cuentas]
    if not cuenta_ids:
        return []

    sucursales = db.query(Sucursal).filter(Sucursal.cuenta_admin_id.in_(cuenta_ids)).order_by(Sucursal.cuenta_admin_id.asc(), Sucursal.nombre.asc()).all()
    usuarios = db.query(Usuario).filter(Usuario.cuenta_admin_id.in_(cuenta_ids)).order_by(Usuario.cuenta_admin_id.asc(), Usuario.nombre_usuario.asc()).all()
    almacenes = db.query(Almacen).filter(Almacen.cuenta_admin_id.in_(cuenta_ids)).order_by(Almacen.cuenta_admin_id.asc(), Almacen.nombre.asc()).all()

    sucursales_por_cuenta: dict[UUID, list[Sucursal]] = defaultdict(list)
    sucursal_ids_por_cuenta: dict[UUID, set[UUID]] = defaultdict(set)
    for sucursal in sucursales:
        sucursales_por_cuenta[sucursal.cuenta_admin_id].append(sucursal)
        sucursal_ids_por_cuenta[sucursal.cuenta_admin_id].add(sucursal.id)

    almacenes_por_sucursal: dict[UUID, list[dict]] = defaultdict(list)
    for almacen in almacenes:
        almacenes_por_sucursal[almacen.sucursal_id].append({
            "id": str(almacen.id),
            "nombre": almacen.nombre,
            "esta_activo": almacen.esta_activo,
        })

    usuarios_por_sucursal: dict[UUID, list[dict]] = defaultdict(list)
    usuarios_sin_sucursal_por_cuenta: dict[UUID, list[dict]] = defaultdict(list)
    for usuario in usuarios:
        item = {
            "id": str(usuario.id),
            "nombre_usuario": usuario.nombre_usuario,
            "nombre_completo": usuario.nombre_completo,
            "esta_activo": usuario.esta_activo,
        }
        if usuario.sucursal_id and usuario.sucursal_id in sucursal_ids_por_cuenta[usuario.cuenta_admin_id]:
            usuarios_por_sucursal[usuario.sucursal_id].append(item)
        else:
            usuarios_sin_sucursal_por_cuenta[usuario.cuenta_admin_id].append(item)

    result = []
    for cuenta in cuentas:
        result.append({
            "id": str(cuenta.id),
            "nombre": cuenta.nombre,
            "codigo": cuenta.codigo,
            "esta_activo": cuenta.esta_activo,
            "usuarios_sin_sucursal": usuarios_sin_sucursal_por_cuenta.get(cuenta.id, []),
            "sucursales": [
                {
                    "id": str(s.id),
                    "nombre": s.nombre,
                    "esta_activo": s.esta_activo,
                    "almacenes": almacenes_por_sucursal.get(s.id, []),
                    "usuarios": usuarios_por_sucursal.get(s.id, []),
                }
                for s in sucursales_por_cuenta.get(cuenta.id, [])
            ],
        })
    return result


@router.get("/auditoria")
def listar_auditoria(
    fecha_inicio: Optional[date] = Query(default=None),
    fecha_fin: Optional[date] = Query(default=None),
    usuario_id: Optional[UUID] = None,
    tabla: Optional[str] = None,
    accion: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
    skip: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    query = db.query(LogAuditoria)
    if fecha_inicio:
        start, _ = local_day_to_utc_range(fecha_inicio)
        query = query.filter(LogAuditoria.fecha >= start)
    if fecha_fin:
        _, end = local_day_to_utc_range(fecha_fin)
        query = query.filter(LogAuditoria.fecha < end)
    if usuario_id:
        query = query.filter(LogAuditoria.usuario_id == usuario_id)
    if tabla:
        query = query.filter(LogAuditoria.tabla_afectada == tabla)
    if accion:
        query = query.filter(LogAuditoria.accion == accion.upper())
    total = query.count()
    rows = query.order_by(LogAuditoria.fecha.desc()).offset(skip).limit(limit).all()
    usuarios = {str(u.id): u for u in db.query(Usuario).filter(Usuario.id.in_([r.usuario_id for r in rows if r.usuario_id])).all()}
    return {
        "total": total,
        "items": [
            {
                "id": row.id,
                "usuario_id": str(row.usuario_id) if row.usuario_id else None,
                "usuario_nombre": (usuarios.get(str(row.usuario_id)).nombre_usuario if row.usuario_id and usuarios.get(str(row.usuario_id)) else None),
                "accion": row.accion,
                "tabla_afectada": row.tabla_afectada,
                "registro_id": row.registro_id,
                "datos_anteriores": row.datos_anteriores,
                "datos_nuevos": row.datos_nuevos,
                "fecha": utc_to_local_iso(row.fecha),
                "ip_origen": row.ip_origen,
            }
            for row in rows
        ],
    }


@router.get("/seguridad/sesiones")
def obtener_sesiones_activas(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    # Cada dispositivo vinculado a un login ES una sesión: se reutiliza el mismo
    # registro que ya usa /seguridad/dispositivos (y que ya se revoca en cada
    # request vía is_device_revoked), en vez de mantener dos sistemas paralelos.
    dispositivos = list_devices(db)
    sesiones = [
        {
            "id": d.get("id"),
            "usuario_id": d.get("usuario_id"),
            "nombre_usuario": d.get("usuario"),
            "ip_origen": d.get("ip"),
            "agente_usuario": d.get("agente_usuario"),
            "ultima_actividad": d.get("ultima_actividad"),
            "is_active": True,
        }
        for d in dispositivos
    ]
    return {"sesiones": sesiones, "total": len(sesiones)}


@router.delete("/seguridad/sesiones/{session_id}")
def cerrar_sesion(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    if not unlink_device(db, session_id):
        raise HTTPException(status_code=404, detail="Sesión no encontrada")
    return {"mensaje": "Sesión cerrada"}


@router.get("/seguridad/dispositivos")
def obtener_dispositivos_conectados(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    # El dispositivo ya se registra en /auth/login; este endpoint es de solo lectura
    # (antes hacía un write innecesario en cada carga de la lista).
    dispositivos = list_devices(db)
    return {"dispositivos": dispositivos, "total": len(dispositivos)}


@router.delete("/seguridad/dispositivos/{device_id}")
def desvincular_dispositivo(
    device_id: str,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    if not unlink_device(db, device_id):
        raise HTTPException(status_code=404, detail="Dispositivo no encontrado")
    return {"mensaje": "Dispositivo desvinculado"}


@router.get("/seguridad/config")
def obtener_configuracion_seguridad(
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    client_host = request.client.host if request.client else None
    return _security_config_response(_security_config_dict(db), client_host)


@router.put("/seguridad/config")
def actualizar_configuracion_seguridad(
    request: Request,
    data: Dict[str, Any],
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    try:
        config = ConfiguracionSeguridad(
            whitelist_habilitada=bool(
                data.get("whitelist_habilitada", bool(data.get("whitelist_ips")))
            ),
            whitelist_ips=data.get("whitelist_ips") or [],
            twofa_requerido=bool(data.get("2fa_requerido", data.get("twofa_requerido", False))),
            politica_password=data.get("politica_password") or PoliticaPassword().model_dump(),
            sesion_max_duracion=int(data.get("sesion_max_duracion") or 60),
        )
    except (TypeError, ValueError, ValidationError) as exc:
        if isinstance(exc, ValidationError):
            detail = "; ".join(error["msg"] for error in exc.errors(include_url=False))
        else:
            detail = str(exc)
        raise HTTPException(status_code=422, detail=detail) from exc
    normalized = config.model_dump()
    row = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave == SECURITY_CONFIG_KEY).first()
    if not row:
        row = ConfiguracionSistema(
            clave=SECURITY_CONFIG_KEY,
            descripcion="Configuracion de seguridad global superadmin",
        )
        db.add(row)
    row.valor = json.dumps(normalized, ensure_ascii=True)
    db.commit()
    client_host = request.client.host if request.client else None
    return _security_config_response(normalized, client_host)


@router.get("/seguridad/2fa/estado")
def estado_2fa(current_user: Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    return {"habilitado": bool(current_user.totp_habilitado)}


@router.post("/seguridad/2fa/iniciar")
def iniciar_2fa(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    if current_user.totp_habilitado:
        raise HTTPException(status_code=400, detail="El 2FA ya está activo en esta cuenta")

    secret = pyotp.random_base32()
    current_user.totp_secret = secret
    db.commit()

    otpauth_uri = pyotp.totp.TOTP(secret).provisioning_uri(
        name=current_user.nombre_usuario, issuer_name="Ferretería Unión"
    )
    factory = qrcode.image.svg.SvgPathImage
    img = qrcode.make(otpauth_uri, image_factory=factory)
    buf = io.BytesIO()
    img.save(buf)
    qr_svg = buf.getvalue().decode("utf-8")

    return {"secret": secret, "otpauth_uri": otpauth_uri, "qr_svg": qr_svg}


@router.post("/seguridad/2fa/activar")
def activar_2fa(
    body: TwoFACodeRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    if not current_user.totp_secret:
        raise HTTPException(status_code=400, detail="Primero debe iniciar la configuración del 2FA")
    if not pyotp.TOTP(current_user.totp_secret).verify(body.codigo.strip(), valid_window=1):
        raise HTTPException(status_code=400, detail="Código de verificación inválido")

    backup_codes = [secrets.token_hex(4).upper() for _ in range(TWOFA_BACKUP_CODES_COUNT)]
    current_user.totp_habilitado = True
    current_user.totp_backup_codes = json.dumps([get_password_hash(c) for c in backup_codes])
    db.commit()

    return {"mensaje": "2FA activado exitosamente", "codigos_respaldo": backup_codes}


@router.post("/seguridad/2fa/desactivar")
def desactivar_2fa(
    body: TwoFACodeRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    if not current_user.totp_habilitado:
        raise HTTPException(status_code=400, detail="El 2FA no está activo en esta cuenta")
    if not verify_totp_or_backup_code(db, current_user, body.codigo):
        raise HTTPException(status_code=400, detail="Código de verificación inválido")

    current_user.totp_secret = None
    current_user.totp_habilitado = False
    current_user.totp_backup_codes = None
    db.commit()

    return {"mensaje": "2FA desactivado exitosamente"}


@router.post("/seguridad/recovery", response_model=RecoveryResponse)
def recuperar_acceso(data: RecoveryRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    usuario = db.query(Usuario).filter(
        (Usuario.nombre_usuario == data.username) | (Usuario.correo == data.username)
    ).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if usuario.id == current_user.id:
        raise HTTPException(status_code=400, detail="No puede recuperarse a sí mismo; use su cambio de contraseña o un código de respaldo 2FA")
    if is_superadmin(usuario):
        raise HTTPException(status_code=403, detail="No se puede recuperar una cuenta superadmin por esta vía; use los códigos de respaldo 2FA")
    if usuario.es_dueno and not data.confirmar_dueno:
        raise HTTPException(status_code=400, detail="El objetivo es el admin dueño de una cuenta. Reenvíe la solicitud con confirmar_dueno=true.")

    temp_password = reset_password_temporarily(db, usuario)
    db.add(LogAuditoria(
        usuario_id=str(current_user.id),
        accion="UPDATE",
        tabla_afectada="usuarios",
        registro_id=str(usuario.id),
        datos_nuevos={"evento": "superadmin_recovery", "objetivo": usuario.nombre_usuario, "es_dueno": bool(usuario.es_dueno)},
        ip_origen=(request.client.host if request.client else None) or get_current_ip(),
    ))
    db.commit()
    return RecoveryResponse(
        username=usuario.nombre_usuario,
        temp_password=temp_password,
        mensaje="Contraseña temporal generada. El usuario deberá cambiarla en su próximo inicio de sesión.",
    )


@router.post("/seguridad/usuarios/{usuario_id}/revocar-sesiones")
def revocar_sesiones_usuario(
    usuario_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Kill switch real: invalida TODOS los tokens (access y refresh) del usuario
    emitidos antes de ahora. A diferencia de 'desvincular dispositivo', no depende
    de IP/User-Agent y no se deshace con un simple re-login del propio usuario:
    el usuario debe volver a autenticarse para obtener un token nuevo."""
    assert_superadmin(current_user)
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if usuario.id == current_user.id:
        raise HTTPException(status_code=400, detail="No puede revocar sus propias sesiones desde aquí")
    corte = invalidar_sesiones_usuario(db, usuario.id)
    db.add(LogAuditoria(
        usuario_id=str(current_user.id),
        accion="UPDATE",
        tabla_afectada="usuarios",
        registro_id=str(usuario.id),
        datos_nuevos={"evento": "revocar_sesiones", "objetivo": usuario.nombre_usuario, "corte_epoch": corte},
        ip_origen=(request.client.host if request.client else None) or get_current_ip(),
    ))
    db.commit()
    return {"mensaje": "Sesiones revocadas. El usuario deberá iniciar sesión nuevamente.", "corte_epoch": corte}
