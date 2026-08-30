"""
Sistema de Auditoría Global usando SQLAlchemy Events y threading.local
"""
from threading import local as threading_local
from typing import Any, Dict, Optional

from sqlalchemy import event, inspect as sqlalchemy_inspect
from sqlalchemy import Column, Integer, String, DateTime
from sqlalchemy.dialects.postgresql import UUID as PGUUID, JSONB
from sqlalchemy.sql import func
from sqlalchemy.orm import attributes

from app.core.database import Base


# Thread-local storage para almacenar el usuario actual durante el request
_thread_local = threading_local()


def set_current_user(user_id: str) -> None:
    """Establecer el usuario actual en el thread-local."""
    _thread_local.user_id = user_id


def get_current_user() -> Optional[str]:
    """Obtener el usuario actual del thread-local."""
    return getattr(_thread_local, 'user_id', None)


def set_current_ip(ip: Optional[str]) -> None:
    """Establecer la IP de origen del request actual en el thread-local."""
    _thread_local.ip_origen = ip


def get_current_ip() -> Optional[str]:
    return getattr(_thread_local, 'ip_origen', None)


def reset_current_user() -> None:
    """Limpiar el contexto de auditoría (usuario + IP) al finalizar el request."""
    for attr in ('user_id', 'ip_origen'):
        if hasattr(_thread_local, attr):
            delattr(_thread_local, attr)


class LogAuditoria(Base):
    __tablename__ = "log_auditoria"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    usuario_id = Column(PGUUID(as_uuid=True), nullable=True)
    accion = Column(String(10), nullable=False)  # INSERT, UPDATE, DELETE
    tabla_afectada = Column(String(50), nullable=False)
    registro_id = Column(String(50), nullable=False)
    datos_anteriores = Column(JSONB, nullable=True)
    datos_nuevos = Column(JSONB, nullable=True)
    fecha = Column(DateTime(timezone=True), server_default=func.now())
    ip_origen = Column(String(45), nullable=True)
    
    def __repr__(self):
        return f"<LogAuditoria {self.accion} on {self.tabla_afectada}>"


def _serialize_value(value):
    """Convertir un valor a un tipo JSON-serializable."""
    if value is None:
        return None
    if hasattr(value, 'isoformat'):  # datetime
        return value.isoformat()
    if isinstance(value, dict) or isinstance(value, list):
        return value
    return str(value)


def serialize_object(obj) -> Dict[str, Any]:
    """Convertir un objeto SQLAlchemy a diccionario JSON-serializable."""
    inspector = sqlalchemy_inspect(obj)
    result = {}
    for attr in inspector.mapper.column_attrs:
        value = getattr(obj, attr.key)
        result[attr.key] = _serialize_value(value)
    return result


def _should_audit(model_class) -> bool:
    """Determinar si un modelo debe ser auditado."""
    excluded = {
        'log_auditoria',
        'movimientos_stock',
        'detalle_transferencias',
        'historial_precios',
    }
    return hasattr(model_class, '__tablename__') and model_class.__tablename__ not in excluded


def setup_audit():
    """Configurar event listeners para auditoría en todos los modelos."""
    
    def create_audit_entry(connection, obj, action, old_values=None):
        """Crear un registro de auditoría usando connection."""
        try:
            user_id = get_current_user()
            table_name = obj.__tablename__
            obj_id = str(obj.id)
            new_values = serialize_object(obj)

            connection.execute(
                LogAuditoria.__table__.insert().values(
                    usuario_id=user_id,
                    accion=action,
                    tabla_afectada=table_name,
                    registro_id=obj_id,
                    datos_anteriores=old_values,
                    datos_nuevos=new_values if action != "DELETE" else None,
                    ip_origen=get_current_ip(),
                )
            )
        except Exception as e:
            # No fallar la transacción principal si falla la auditoría
            import logging
            logging.getLogger("audit").warning("Error en auditoría: %s", e)
    
    # Registrar listeners para cada modelo mapeado
    for mapper_instance in Base.registry.mappers:
        model_class = mapper_instance.class_
        
        if not _should_audit(model_class):
            continue
        
        # Usar default argument para evitar closure issues
        @event.listens_for(model_class, "after_insert")
        def after_insert(mapper, connection, target, _cls=model_class):
            create_audit_entry(connection, target, "INSERT")
        
        @event.listens_for(model_class, "after_update")
        def after_update(mapper, connection, target, _cls=model_class):
            old_values = {}
            for attr in sqlalchemy_inspect(target).mapper.column_attrs:
                history = attributes.get_history(target, attr.key)
                if history.deleted:
                    old_values[attr.key] = _serialize_value(history.deleted[0])
            if old_values:
                create_audit_entry(connection, target, "UPDATE", old_values)
        
        @event.listens_for(model_class, "after_delete")
        def after_delete(mapper, connection, target, _cls=model_class):
            old_values = serialize_object(target)
            create_audit_entry(connection, target, "DELETE", old_values)
    
    print("Audit listeners registered.")
