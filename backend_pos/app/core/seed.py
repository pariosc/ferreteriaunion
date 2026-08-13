from sqlalchemy.orm import Session
import bcrypt
from app.core.database import Base, engine
from app.modules.auth.models import Permiso, Rol, Usuario
from app.modules.inventory.models import Sucursal, Almacen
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
    {"codigo": "operaciones", "nombre": "Operaciones", "descripcion": "Acceso a Operaciones"},
    {"codigo": "configuracion", "nombre": "Configuración", "descripcion": "Acceso a Configuración"},
    {"codigo": "reportes", "nombre": "Reportes", "descripcion": "Acceso a Reportes"},
    {"codigo": "preparados", "nombre": "Preparados", "descripcion": "Acceso a órdenes de preparados"},
    {"codigo": "calculadora", "nombre": "Calculadora", "descripcion": "Acceso al control de bases"},
    {"codigo": "solicitudes", "nombre": "Solicitudes", "descripcion": "Acceso al buzón de solicitudes"},
    {"codigo": "delivery", "nombre": "Delivery", "descripcion": "Acceso al módulo delivery"},
    {"codigo": "delivery_proformas", "nombre": "Proformas Delivery", "descripcion": "Crear y sincronizar proformas delivery"},
    # Acciones
    {"codigo": "editar", "nombre": "Editar", "descripcion": "Permite editar productos, usuarios, roles, clientes, sucursales"},
    {"codigo": "eliminar", "nombre": "Eliminar", "descripcion": "Permite eliminar productos, usuarios, roles, clientes, sucursales"},
    {"codigo": "stock_ajustar", "nombre": "Ajustar Stock", "descripcion": "Permite ajustar inventario"},
    {"codigo": "caja_abrir", "nombre": "Abrir Caja", "descripcion": "Permite abrir sesión de caja"},
    {"codigo": "caja_cerrar", "nombre": "Cerrar Caja", "descripcion": "Permite cerrar sesión de caja"},
    {"codigo": "ventas_anular", "nombre": "Anular Ventas", "descripcion": "Permite anular ventas"},
    {"codigo": "ventas_devolucion", "nombre": "Devoluciones", "descripcion": "Permite procesar devoluciones"},
]

ROLES_BASE = [
    {"nombre": "admin", "descripcion": "Administrador del sistema", "permisos": [
        "dashboard", "ventas", "clientes", "ventas_historial", "inventario", "personas", "sucursales",
        "caja", "operaciones", "configuracion", "reportes", "preparados",
        "calculadora", "solicitudes",
        "editar", "eliminar", "stock_ajustar", "caja_abrir", "caja_cerrar", "ventas_anular", "ventas_devolucion",
    ]},
    {"nombre": "vendedor", "descripcion": "Vendedor de piso", "permisos": [
        "dashboard", "ventas", "clientes", "ventas_historial", "inventario", "caja", "caja_abrir", "caja_cerrar",
        "operaciones", "stock_ajustar", "preparados", "calculadora", "solicitudes",
    ]},
    {"nombre": "delivery", "descripcion": "Delivery de proformas", "permisos": [
        "delivery", "delivery_proformas",
    ]},
]

USUARIO_ADMIN = {
    "nombre_usuario": "admin",
    "correo": "admin@ferreteriaunion.example.com",
    "password": "admin",
    "rol": "admin"
}

SUCURSAL_DEFAULT = {
    "nombre": "Tienda Principal",
    "direccion": "Central San José",
    "telefono": "2222-1111"
}

ALMACEN_DEFAULT = {
    "nombre": "Bodega Principal"
}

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
        elif r["nombre"] == "delivery":
            existe.permisos = permisos
        elif r["nombre"] != "admin":
            actuales = {p.codigo for p in existe.permisos}
            faltantes = [p for p in permisos if p.codigo not in actuales]
            if faltantes:
                existe.permisos.extend(faltantes)
    db.commit()

def seed_usuarios(db: Session):
    seed_roles(db)

    admin_rol = get_rol_by_nombre(db, USUARIO_ADMIN["rol"])
    default_sucursal = db.query(Sucursal).filter(Sucursal.nombre == SUCURSAL_DEFAULT["nombre"]).first()
    admin_existente = get_usuario_by_username(db, USUARIO_ADMIN["nombre_usuario"])
    if admin_rol and not admin_existente:
        db_admin = Usuario(
            nombre_usuario=USUARIO_ADMIN["nombre_usuario"],
            correo=USUARIO_ADMIN["correo"],
            password_hash=hash_password(USUARIO_ADMIN["password"]),
            rol_id=admin_rol.id,
            sucursal_id=default_sucursal.id if default_sucursal else None,
            esta_activo=True
        )
        db.add(db_admin)
    elif admin_existente and default_sucursal and not getattr(admin_existente, 'sucursal_id', None):
        admin_existente.sucursal_id = default_sucursal.id
    db.commit()

def seed_sucursales(db: Session):
    existe = db.query(Sucursal).filter(Sucursal.nombre == SUCURSAL_DEFAULT["nombre"]).first()
    if not existe:
        db_sucursal = Sucursal(**SUCURSAL_DEFAULT)
        db.add(db_sucursal)
        db.commit()
        db.refresh(db_sucursal)

        db_almacen = Almacen(sucursal_id=db_sucursal.id, nombre=ALMACEN_DEFAULT["nombre"])
        db.add(db_almacen)
        db.commit()
    else:
        existe_almacen = db.query(Almacen).filter(Almacen.sucursal_id == existe.id).first()
        if not existe_almacen:
            db_almacen = Almacen(sucursal_id=existe.id, nombre=ALMACEN_DEFAULT["nombre"])
            db.add(db_almacen)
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
