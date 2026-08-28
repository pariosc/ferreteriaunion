from pydantic import BaseModel
from typing import Optional
from uuid import UUID
from datetime import datetime

class PermisoBase(BaseModel):
    codigo: str
    nombre: str
    descripcion: Optional[str] = None

class PermisoCreate(PermisoBase):
    pass

class Permiso(PermisoBase):
    id: UUID

class RolBase(BaseModel):
    nombre: str
    descripcion: Optional[str] = None

class RolCreate(RolBase):
    permisos: Optional[list[UUID]] = []

class RolUpdate(RolBase):
    nombre: Optional[str] = None
    permisos: Optional[list[UUID]] = None

class Rol(RolBase):
    id: UUID
    creado_en: datetime
    permisos: list[Permiso] = []

class UsuarioBase(BaseModel):
    nombre_usuario: str
    nombre_completo: Optional[str] = None
    correo: str
    telefono: Optional[str] = None
    direccion: Optional[str] = None
    rol_id: UUID
    cuenta_admin_id: Optional[UUID] = None
    sucursal_id: Optional[UUID] = None

class UsuarioCreate(UsuarioBase):
    es_dueno: Optional[bool] = False

class UsuarioUpdate(BaseModel):
    nombre_usuario: Optional[str] = None
    nombre_completo: Optional[str] = None
    correo: Optional[str] = None
    telefono: Optional[str] = None
    direccion: Optional[str] = None
    rol_id: Optional[UUID] = None
    sucursal_id: Optional[UUID] = None
    esta_activo: Optional[bool] = None

class Usuario(UsuarioBase):
    id: UUID
    esta_activo: bool
    es_dueno: bool = False
    debe_cambiar_password: bool = False
    creado_en: datetime
    actualizado_en: datetime

class UsuarioConRol(Usuario):
    rol: Optional[Rol] = None
    sucursal: Optional[dict] = None


class UsuarioCreateResponse(Usuario):
    temp_password: str

class LoginRequest(BaseModel):
    nombre_usuario: str
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"

class TokenData(BaseModel):
    usuario_id: Optional[UUID] = None

class LoginUser(BaseModel):
    id: UUID
    username: str
    nombre_completo: Optional[str] = None
    rol: Optional[str] = None

class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: LoginUser
    debe_cambiar_password: bool = False
    userRole: Optional[str] = None
    userPermissions: Optional[list[str]] = []
    sucursal_id: Optional[str] = None
    sucursal_nombre: Optional[str] = None

class PasswordResetResponse(BaseModel):
    temp_password: str
    mensaje: str

class CambiarPasswordRequest(BaseModel):
    new_password: str
