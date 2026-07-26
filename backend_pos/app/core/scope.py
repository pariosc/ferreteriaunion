from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.modules.auth.models import Usuario


def is_admin(user: Usuario) -> bool:
    return bool(user.rol and (user.rol.nombre or '').lower() == 'admin')


def assert_admin(user: Usuario) -> None:
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Solo administrador puede realizar esta operación")


def require_user_sucursal(user: Usuario) -> UUID:
    if not user.sucursal_id:
        raise HTTPException(status_code=403, detail="El usuario no tiene sucursal asignada")
    return user.sucursal_id


def assert_sucursal_access(user: Usuario, sucursal_id: UUID | None) -> None:
    if is_admin(user):
        return
    user_sucursal_id = require_user_sucursal(user)
    if not sucursal_id or user_sucursal_id != sucursal_id:
        raise HTTPException(status_code=403, detail="Solo puede operar con su sucursal asignada")


def get_allowed_almacen_ids(db: Session, user: Usuario) -> list[UUID]:
    from app.modules.inventory.models import Almacen

    query = db.query(Almacen.id).filter(Almacen.esta_activo == True)
    if not is_admin(user):
        query = query.filter(Almacen.sucursal_id == require_user_sucursal(user))
    return [row[0] for row in query.all()]


def assert_almacen_access(db: Session, user: Usuario, almacen_id: UUID | None) -> None:
    from app.modules.inventory.models import Almacen

    if not almacen_id:
        raise HTTPException(status_code=400, detail="Almacén requerido")
    almacen = db.query(Almacen).filter(Almacen.id == almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_sucursal_access(user, almacen.sucursal_id)


def assert_venta_access(db: Session, user: Usuario, venta_id: UUID):
    from app.modules.sales.models import Venta

    venta = db.query(Venta).filter(Venta.id == venta_id).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    assert_sucursal_access(user, venta.sucursal_id)
    return venta


def assert_sesion_caja_access(db: Session, user: Usuario, sesion_id: UUID):
    from app.modules.sales.models import SesionCaja

    sesion = db.query(SesionCaja).filter(SesionCaja.id == sesion_id).first()
    if not sesion:
        raise HTTPException(status_code=404, detail="Sesión de caja no encontrada")
    assert_sucursal_access(user, sesion.sucursal_id)
    if not is_admin(user) and str(sesion.usuario_id) != str(user.id):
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
    assert_sucursal_access(user, devolucion.sucursal_id)
    return devolucion
