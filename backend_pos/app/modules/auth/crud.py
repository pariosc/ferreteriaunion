from sqlalchemy.orm import Session
from uuid import UUID
import bcrypt

from app.modules.auth import models, schemas

def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))

def get_usuario(db: Session, usuario_id: UUID) -> models.Usuario | None:
    return db.query(models.Usuario).filter(models.Usuario.id == usuario_id).first()

def get_usuario_by_username(db: Session, nombre_usuario: str) -> models.Usuario | None:
    return db.query(models.Usuario).filter(models.Usuario.nombre_usuario == nombre_usuario).first()

def get_usuario_by_correo(db: Session, correo: str) -> models.Usuario | None:
    return db.query(models.Usuario).filter(models.Usuario.correo == correo).first()

def get_usuarios(db: Session, skip: int = 0, limit: int = 100) -> list[models.Usuario]:
    return db.query(models.Usuario).offset(skip).limit(limit).all()

def crear_usuario(db: Session, usuario: schemas.UsuarioCreate) -> models.Usuario:
    db_usuario = models.Usuario(
        nombre_usuario=usuario.nombre_usuario,
        correo=usuario.correo,
        password_hash=get_password_hash(usuario.nombre_usuario),
        rol_id=usuario.rol_id,
        sucursal_id=usuario.sucursal_id,
        debe_cambiar_password=True
    )
    db.add(db_usuario)
    db.commit()
    db.refresh(db_usuario)
    return db_usuario

def actualizar_usuario(db: Session, usuario_id: UUID, usuario: schemas.UsuarioUpdate) -> models.Usuario | None:
    db_usuario = get_usuario(db, usuario_id)
    if not db_usuario:
        return None
    for key, value in usuario.model_dump(exclude_unset=True).items():
        setattr(db_usuario, key, value)
    db.commit()
    db.refresh(db_usuario)
    return db_usuario

def eliminar_usuario(db: Session, usuario_id: UUID) -> bool:
    db_usuario = get_usuario(db, usuario_id)
    if not db_usuario:
        return False
    db.delete(db_usuario)
    db.commit()
    return True

def get_rol(db: Session, rol_id: UUID) -> models.Rol | None:
    return db.query(models.Rol).filter(models.Rol.id == rol_id).first()

def get_rol_by_nombre(db: Session, nombre: str) -> models.Rol | None:
    return db.query(models.Rol).filter(models.Rol.nombre == nombre).first()

def get_roles(db: Session) -> list[models.Rol]:
    return db.query(models.Rol).all()

def crear_rol(db: Session, rol: schemas.RolCreate) -> models.Rol:
    db_rol = models.Rol(nombre=rol.nombre, descripcion=rol.descripcion)
    if rol.permisos:
        db_rol.permisos = db.query(models.Permiso).filter(models.Permiso.id.in_(rol.permisos)).all()
    db.add(db_rol)
    db.commit()
    db.refresh(db_rol)
    return db_rol

def get_permiso(db: Session, permiso_id: UUID) -> models.Permiso | None:
    return db.query(models.Permiso).filter(models.Permiso.id == permiso_id).first()

def get_permiso_by_codigo(db: Session, codigo: str) -> models.Permiso | None:
    return db.query(models.Permiso).filter(models.Permiso.codigo == codigo).first()

def get_permisos(db: Session) -> list[models.Permiso]:
    return db.query(models.Permiso).all()

def crear_permiso(db: Session, permiso: schemas.PermisoCreate) -> models.Permiso:
    db_permiso = models.Permiso(**permiso.model_dump())
    db.add(db_permiso)
    db.commit()
    db.refresh(db_permiso)
    return db_permiso
