from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.modules.auth.models import Usuario


def _role_name(user: Usuario) -> str:
    return (user.rol.nombre if user.rol and user.rol.nombre else '').lower()


def is_superadmin(user: Usuario) -> bool:
    return _role_name(user) == 'superadmin'


def is_admin(user: Usuario) -> bool:
    return _role_name(user) == 'admin'


def assert_admin(user: Usuario) -> None:
    if not (is_admin(user) or is_superadmin(user)):
        raise HTTPException(status_code=403, detail="Solo administrador puede realizar esta operación")


def assert_superadmin(user: Usuario) -> None:
    if not is_superadmin(user):
        raise HTTPException(status_code=403, detail="Solo superadmin puede realizar esta operación")


def require_user_cuenta_admin(user: Usuario) -> UUID:
    if is_superadmin(user):
        raise HTTPException(status_code=403, detail="La operación requiere una cuenta administradora explícita")
    if not user.cuenta_admin_id:
        raise HTTPException(status_code=403, detail="El usuario no tiene cuenta administradora asignada")
    return user.cuenta_admin_id


def assert_cuenta_admin_access(user: Usuario, cuenta_admin_id: UUID | None) -> None:
    if is_superadmin(user):
        return
    user_cuenta_admin_id = require_user_cuenta_admin(user)
    if not cuenta_admin_id or user_cuenta_admin_id != cuenta_admin_id:
        raise HTTPException(status_code=403, detail="No autorizado para esta cuenta administradora")


def require_user_sucursal(user: Usuario) -> UUID:
    if not user.sucursal_id:
        raise HTTPException(status_code=403, detail="El usuario no tiene sucursal asignada")
    return user.sucursal_id


def assert_sucursal_access(user: Usuario, sucursal_id: UUID | None) -> None:
    if is_superadmin(user) or is_admin(user):
        return
    user_sucursal_id = require_user_sucursal(user)
    if not sucursal_id or user_sucursal_id != sucursal_id:
        raise HTTPException(status_code=403, detail="Solo puede operar con su sucursal asignada")


def assert_sucursal_record_access(user: Usuario, sucursal) -> None:
    assert_cuenta_admin_access(user, getattr(sucursal, 'cuenta_admin_id', None))
    if not (is_superadmin(user) or is_admin(user)):
        assert_sucursal_access(user, getattr(sucursal, 'id', None))


def get_allowed_almacen_ids(db: Session, user: Usuario) -> list[UUID]:
    from sqlalchemy import or_
    from app.modules.inventory.models import Almacen, SucursalAlmacen

    query = db.query(Almacen.id).filter(Almacen.esta_activo == True)
    if is_superadmin(user):
        return [row[0] for row in query.all()]
    query = query.filter(Almacen.cuenta_admin_id == require_user_cuenta_admin(user))
    if not is_admin(user):
        user_sucursal_id = require_user_sucursal(user)
        query = query.outerjoin(
            SucursalAlmacen,
            SucursalAlmacen.almacen_id == Almacen.id,
        ).filter(or_(Almacen.sucursal_id == user_sucursal_id, SucursalAlmacen.sucursal_id == user_sucursal_id))
    return [row[0] for row in query.all()]


def assert_almacen_access(db: Session, user: Usuario, almacen_id: UUID | None) -> None:
    from app.modules.inventory.models import Almacen, SucursalAlmacen

    if not almacen_id:
        raise HTTPException(status_code=400, detail="Almacén requerido")
    almacen = db.query(Almacen).filter(Almacen.id == almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_cuenta_admin_access(user, almacen.cuenta_admin_id)
    if is_superadmin(user) or is_admin(user):
        return
    user_sucursal_id = require_user_sucursal(user)
    if almacen.sucursal_id == user_sucursal_id:
        return
    relacion = db.query(SucursalAlmacen.id).filter(
        SucursalAlmacen.almacen_id == almacen.id,
        SucursalAlmacen.sucursal_id == user_sucursal_id,
        SucursalAlmacen.esta_activo == True,
    ).first()
    if not relacion:
        raise HTTPException(status_code=403, detail="Solo puede operar con almacenes permitidos para su sucursal")


def assert_catalog_entity_access(user: Usuario, entity, label: str = "recurso") -> None:
    assert_cuenta_admin_access(user, getattr(entity, 'cuenta_admin_id', None))


def get_target_cuenta_admin_id(user: Usuario, requested_cuenta_admin_id: UUID | None = None) -> UUID:
    if is_superadmin(user):
        if not requested_cuenta_admin_id:
            raise HTTPException(status_code=400, detail="cuenta_admin_id requerido para superadmin")
        return requested_cuenta_admin_id
    return require_user_cuenta_admin(user)


def filter_query_by_cuenta(query, model, user: Usuario):
    if is_superadmin(user):
        return query
    return query.filter(model.cuenta_admin_id == require_user_cuenta_admin(user))


def assert_venta_access(db: Session, user: Usuario, venta_id: UUID):
    from app.modules.sales.models import Venta

    venta = db.query(Venta).filter(Venta.id == venta_id).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    assert_sucursal_record_access(user, venta.sucursal)
    return venta


def assert_sesion_caja_access(db: Session, user: Usuario, sesion_id: UUID):
    from app.modules.sales.models import SesionCaja

    sesion = db.query(SesionCaja).filter(SesionCaja.id == sesion_id).first()
    if not sesion:
        raise HTTPException(status_code=404, detail="Sesión de caja no encontrada")
    assert_sucursal_record_access(user, sesion.sucursal)
    if not (is_admin(user) or is_superadmin(user)) and str(sesion.usuario_id) != str(user.id):
        raise HTTPException(status_code=403, detail="Solo puede acceder a sus propias sesiones de caja")
    return sesion


def assert_transferencia_origin_access(db: Session, user: Usuario, transferencia_id: UUID):
    from app.modules.inventory.models import Transferencia

    transferencia = db.query(Transferencia).filter(Transferencia.id == transferencia_id).first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    assert_almacen_access(db, user, transferencia.almacen_origen_id)
    return transferencia


def assert_devolucion_access(db: Session, user: Usuario, devolucion_id: UUID):
    from app.modules.sales.models import Devolucion

    devolucion = db.query(Devolucion).filter(Devolucion.id == devolucion_id).first()
    if not devolucion:
        raise HTTPException(status_code=404, detail="Devolución no encontrada")
    assert_sucursal_record_access(user, devolucion.sucursal)
    return devolucion
