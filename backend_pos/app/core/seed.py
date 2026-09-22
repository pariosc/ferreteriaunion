import os
from sqlalchemy.orm import Session
import bcrypt
from app.core.database import Base, engine
from app.modules.auth.models import CuentaAdmin, Permiso, Rol, Usuario
from app.modules.inventory.models import Sucursal, Almacen, SucursalAlmacen
from app.modules.auth.crud import get_rol_by_nombre, get_usuario_by_username

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))

# Simplified permission model: page access + actions
PERMISOS_BASE = [
    # Páginas
    {"codigo": "dashboard", "nombre": "Dashboard", "descripcion": "Acceso al Dashboard"},
    {"codigo": "ventas", "nombre": "Ventas", "descripcion": "Acceso a Ventas y POS"},
    {"codigo": "clientes", "nombre": "Clientes", "descripcion": "Acceso a Clientes"},
    {"codigo": "ventas_historial", "nombre": "Historial de Ventas", "descripcion": "Acceso al historial y consulta de ventas"},
    {"codigo": "inventario", "nombre": "Inventario", "descripcion": "Acceso a Inventario y Productos"},
    {"codigo": "personas", "nombre": "Personas", "descripcion": "Acceso a Usuarios, Roles y Clientes"},
    {"codigo": "sucursales", "nombre": "Sucursales", "descripcion": "Acceso a Sucursales"},
    {"codigo": "caja", "nombre": "Caja", "descripcion": "Acceso a Caja"},
    {"codigo": "cajero", "nombre": "Cobros", "descripcion": "Acceso a la página de cobros"},
    {"codigo": "operaciones", "nombre": "Operaciones", "descripcion": "Acceso a Operaciones"},
    {"codigo": "configuracion", "nombre": "Configuración", "descripcion": "Acceso a Configuración"},
    {"codigo": "reportes", "nombre": "Reportes", "descripcion": "Acceso a Reportes"},
    {"codigo": "solicitudes", "nombre": "Solicitudes", "descripcion": "Acceso al buzón de solicitudes"},
    {"codigo": "notas", "nombre": "Notas", "descripcion": "Acceso a notas y tareas operativas"},
    # Acciones
    {"codigo": "editar", "nombre": "Editar", "descripcion": "Permite editar productos, usuarios, roles, clientes, sucursales"},
    {"codigo": "eliminar", "nombre": "Eliminar", "descripcion": "Permite eliminar productos, usuarios, roles, clientes, sucursales"},
    {"codigo": "stock_ajustar", "nombre": "Ajustar Stock", "descripcion": "Permite ajustar inventario"},
    {"codigo": "caja_abrir", "nombre": "Abrir Caja", "descripcion": "Permite abrir sesión de caja"},
    {"codigo": "caja_cerrar", "nombre": "Cerrar Caja", "descripcion": "Permite cerrar sesión de caja"},
    {"codigo": "ventas_enviar_caja", "nombre": "Enviar Ventas a Caja", "descripcion": "Permite congelar y enviar una nota a caja"},
    {"codigo": "caja_cobrar", "nombre": "Cobrar Notas", "descripcion": "Permite tomar y cobrar notas pendientes"},
    {"codigo": "ventas_anular", "nombre": "Anular Ventas", "descripcion": "Permite anular ventas"},
    {"codigo": "ventas_devolucion", "nombre": "Devoluciones", "descripcion": "Permite procesar devoluciones"},
]

ROLES_BASE = [
    {"nombre": "admin", "descripcion": "Administrador del sistema", "permisos": [
        "dashboard", "ventas", "clientes", "ventas_historial", "inventario", "personas", "sucursales",
        "caja", "cajero", "operaciones", "configuracion", "reportes", "solicitudes", "notas",
        "editar", "eliminar", "stock_ajustar", "caja_abrir", "caja_cerrar", "ventas_enviar_caja", "caja_cobrar", "ventas_anular", "ventas_devolucion",
    ]},
    {"nombre": "vendedor", "descripcion": "Vendedor de piso", "permisos": [
        "dashboard", "ventas", "clientes", "ventas_historial", "inventario",
        "operaciones", "solicitudes", "notas", "ventas_enviar_caja",
    ]},
    {"nombre": "vendedor_cajero", "descripcion": "Vendedor autorizado para operar caja y cobrar notas", "permisos": [
        "dashboard", "ventas", "clientes", "ventas_historial", "inventario", "caja", "cajero", "caja_abrir", "caja_cerrar",
        "operaciones", "solicitudes", "notas", "ventas_enviar_caja", "caja_cobrar",
    ]},
    {"nombre": "superadmin", "descripcion": "Superadministrador global", "permisos": [
        "dashboard", "ventas", "clientes", "ventas_historial", "inventario", "personas", "sucursales",
        "caja", "cajero", "operaciones", "configuracion", "reportes", "solicitudes", "notas",
        "editar", "eliminar", "stock_ajustar", "caja_abrir", "caja_cerrar", "ventas_enviar_caja", "caja_cobrar", "ventas_anular", "ventas_devolucion",
    ]},
]

CUENTA_ADMIN_DEFAULT = {"nombre": "Ferretería Unión", "codigo": "ferreteria-union"}

SUCURSAL_DEFAULT = {
    "nombre": "Tienda Principal",
    "direccion": "Central San José",
    "telefono": "2222-1111"
}

ALMACEN_DEFAULT = {
    "nombre": "Bodega Principal"
}


def get_or_create_cuenta_admin_default(db: Session) -> CuentaAdmin:
    cuenta = db.query(CuentaAdmin).filter(CuentaAdmin.codigo == CUENTA_ADMIN_DEFAULT["codigo"]).first()
    if cuenta:
        return cuenta
    cuenta = CuentaAdmin(**CUENTA_ADMIN_DEFAULT)
    db.add(cuenta)
    db.commit()
    db.refresh(cuenta)
    return cuenta

def seed_permisos(db: Session):
    for p in PERMISOS_BASE:
        existe = db.query(Permiso).filter(Permiso.codigo == p["codigo"]).first()
        if not existe:
            db_permiso = Permiso(**p)
            db.add(db_permiso)
    db.commit()

def seed_roles(db: Session):
    seed_permisos(db)

    legacy_almacenista = get_rol_by_nombre(db, "almacenista")
    if legacy_almacenista:
        usuarios_asignados = db.query(Usuario).filter(Usuario.rol_id == legacy_almacenista.id).first()
        if not usuarios_asignados:
            db.delete(legacy_almacenista)
            db.flush()

    for r in ROLES_BASE:
        existe = get_rol_by_nombre(db, r["nombre"])
        permisos = db.query(Permiso).filter(Permiso.codigo.in_(r["permisos"])).all()
        if not existe:
            db_rol = Rol(nombre=r["nombre"], descripcion=r["descripcion"])
            db_rol.permisos = permisos
            db.add(db_rol)
        elif r["nombre"] != "admin":
            existe.permisos = permisos
    db.commit()

def seed_usuarios(db: Session):
    seed_roles(db)
    superadmin_username = os.getenv("SUPERADMIN_USERNAME") or "superadmin"
    superadmin_email = os.getenv("SUPERADMIN_EMAIL") or "superadmin@ferreteriaunion.local"
    superadmin_password = os.getenv("SUPERADMIN_PASSWORD") or "superadmin"
    # Incluso cuando el instalador inyecta una clave aleatoria, esa clave es de
    # bootstrap: el superadmin debe reemplazarla en su primer acceso.
    debe_cambiar_password = True

    superadmin_rol = get_rol_by_nombre(db, "superadmin")
    usuario_existente = get_usuario_by_username(db, superadmin_username)
    correo_existente = db.query(Usuario).filter(Usuario.correo == superadmin_email).first()
    if superadmin_rol and not usuario_existente and not correo_existente:
        db.add(Usuario(
            nombre_usuario=superadmin_username,
            correo=superadmin_email,
            password_hash=hash_password(superadmin_password),
            rol_id=superadmin_rol.id,
            cuenta_admin_id=None,
            sucursal_id=None,
            esta_activo=True,
            debe_cambiar_password=debe_cambiar_password,
        ))
    db.commit()

def seed_sucursales(db: Session):
    cuenta = get_or_create_cuenta_admin_default(db)
    existe = db.query(Sucursal).filter(Sucursal.nombre == SUCURSAL_DEFAULT["nombre"]).first()
    if not existe:
        db_sucursal = Sucursal(**SUCURSAL_DEFAULT, cuenta_admin_id=cuenta.id)
        db.add(db_sucursal)
        db.commit()
        db.refresh(db_sucursal)

        db_almacen = Almacen(sucursal_id=db_sucursal.id, cuenta_admin_id=cuenta.id, nombre=ALMACEN_DEFAULT["nombre"])
        db.add(db_almacen)
        db.flush()
        db.add(SucursalAlmacen(
            sucursal_id=db_sucursal.id,
            almacen_id=db_almacen.id,
            cuenta_admin_id=cuenta.id,
            es_principal=True,
        ))
        db_sucursal.almacen_principal_id = db_almacen.id
        db.commit()
    else:
        if not existe.cuenta_admin_id:
            existe.cuenta_admin_id = cuenta.id
        existe_almacen = db.query(Almacen).filter(Almacen.sucursal_id == existe.id).first()
        if not existe_almacen:
            db_almacen = Almacen(sucursal_id=existe.id, cuenta_admin_id=cuenta.id, nombre=ALMACEN_DEFAULT["nombre"])
            db.add(db_almacen)
            db.flush()
            db.add(SucursalAlmacen(
                sucursal_id=existe.id,
                almacen_id=db_almacen.id,
                cuenta_admin_id=cuenta.id,
                es_principal=True,
            ))
            existe.almacen_principal_id = db_almacen.id
        elif not existe_almacen.cuenta_admin_id:
            existe_almacen.cuenta_admin_id = cuenta.id
        if existe_almacen:
            relacion = db.query(SucursalAlmacen).filter(
                SucursalAlmacen.sucursal_id == existe.id,
                SucursalAlmacen.almacen_id == existe_almacen.id,
            ).first()
            if not relacion:
                db.add(SucursalAlmacen(
                    sucursal_id=existe.id,
                    almacen_id=existe_almacen.id,
                    cuenta_admin_id=cuenta.id,
                    es_principal=existe.almacen_principal_id == existe_almacen.id,
                ))
        db.commit()

def run_seed():
    from app.core.database import SessionLocal
    from sqlalchemy.exc import IntegrityError
    db = SessionLocal()
    try:
        seed_permisos(db)
        seed_roles(db)
        seed_sucursales(db)
        try:
            seed_usuarios(db)
        except IntegrityError:
            db.rollback()
            print("Admin ya existe, continuando...")
        print("Seed completado exitosamente")
    except Exception as e:
        print(f"Error en seed: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    run_seed()
