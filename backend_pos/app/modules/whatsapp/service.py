from datetime import datetime
from decimal import Decimal
import json
import re
from typing import Optional
from urllib import request, error

from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.config.models import ConfiguracionSistema
from app.modules.prepared_orders.models import OrdenPreparado
from app.modules.whatsapp.models import MensajeWhatsApp

TIPO_PREPARADO_LISTO = "preparado_listo"


def _cfg(db: Session) -> dict[str, str]:
    keys = [
        "WHATSAPP_ENABLED",
        "WHATSAPP_MODE",
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_API_VERSION",
        "WHATSAPP_TEMPLATE_PREPARADO_LISTO",
        "WHATSAPP_TEMPLATE_LANGUAGE",
        "WHATSAPP_DEFAULT_COUNTRY_CODE",
    ]
    rows = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave.in_(keys)).all()
    values = {r.clave: r.valor or "" for r in rows}
    return {
        "enabled": values.get("WHATSAPP_ENABLED", str(settings.WHATSAPP_ENABLED)).lower() == "true",
        "mode": values.get("WHATSAPP_MODE", settings.WHATSAPP_MODE),
        "access_token": values.get("WHATSAPP_ACCESS_TOKEN", settings.WHATSAPP_ACCESS_TOKEN),
        "phone_number_id": values.get("WHATSAPP_PHONE_NUMBER_ID", settings.WHATSAPP_PHONE_NUMBER_ID),
        "api_version": values.get("WHATSAPP_API_VERSION", settings.WHATSAPP_API_VERSION),
        "template": values.get("WHATSAPP_TEMPLATE_PREPARADO_LISTO", settings.WHATSAPP_TEMPLATE_PREPARADO_LISTO),
        "language": values.get("WHATSAPP_TEMPLATE_LANGUAGE", settings.WHATSAPP_TEMPLATE_LANGUAGE),
        "country": values.get("WHATSAPP_DEFAULT_COUNTRY_CODE", settings.WHATSAPP_DEFAULT_COUNTRY_CODE),
    }


def normalizar_telefono(telefono: Optional[str], country_code: Optional[str] = None) -> Optional[str]:
    if not telefono:
        return None
    digits = re.sub(r"\D+", "", telefono)
    if not digits:
        return None
    country = country_code or settings.WHATSAPP_DEFAULT_COUNTRY_CODE or "591"
    if not digits.startswith(country):
        digits = f"{country}{digits}"
    if len(digits) < 10:
        return None
    return digits


def _saldo_texto(orden: OrdenPreparado) -> str:
    saldo = Decimal(str(orden.saldo or 0))
    if saldo > 0:
        return f"Saldo pendiente: Bs {saldo:.2f}"
    return "Preparado pagado"


def preview_preparado_listo(orden: OrdenPreparado) -> str:
    return (
        f"Hola {orden.cliente_nombre}, tu preparado #{orden.numero_preparado} está listo para recoger. "
        f"Detalle: {orden.descripcion_preparado}. Cantidad: {float(orden.cantidad or 0):.3f} L. "
        f"{_saldo_texto(orden)}. Saavedra Colors"
    )


def ultimo_estado_preparado_listo(db: Session, orden_id) -> Optional[MensajeWhatsApp]:
    return db.query(MensajeWhatsApp).filter(
        MensajeWhatsApp.orden_preparado_id == orden_id,
        MensajeWhatsApp.tipo == TIPO_PREPARADO_LISTO,
    ).order_by(MensajeWhatsApp.creado_en.desc()).first()


def enviar_preparado_listo(db: Session, orden: OrdenPreparado, force: bool = False) -> MensajeWhatsApp:
    if not force:
        previo = db.query(MensajeWhatsApp).filter(
            MensajeWhatsApp.orden_preparado_id == orden.id,
            MensajeWhatsApp.tipo == TIPO_PREPARADO_LISTO,
            MensajeWhatsApp.estado == "enviado",
        ).first()
        if previo:
            return previo

    cfg = _cfg(db)
    telefono = normalizar_telefono(orden.cliente_telefono or (orden.cliente.telefono if orden.cliente else None), cfg["country"])
    msg = MensajeWhatsApp(
        cliente_id=orden.cliente_id,
        orden_preparado_id=orden.id,
        telefono=telefono,
        tipo=TIPO_PREPARADO_LISTO,
        mensaje_preview=preview_preparado_listo(orden),
        estado="pendiente",
    )
    db.add(msg)
    db.flush()

    if not telefono:
        msg.estado = "fallido"
        msg.error = "Cliente sin teléfono válido"
        db.commit()
        db.refresh(msg)
        return msg

    if cfg["mode"] == "manual":
        msg.estado = "manual_pendiente"
        msg.error = "Modo manual: abrir WhatsApp Web desde la pantalla de preparados"
        db.commit()
        db.refresh(msg)
        return msg

    if cfg["mode"] == "disabled" or not cfg["enabled"]:
        msg.estado = "deshabilitado"
        msg.error = "WHATSAPP_ENABLED=false"
        db.commit()
        db.refresh(msg)
        return msg

    if not cfg["access_token"] or not cfg["phone_number_id"]:
        msg.estado = "fallido"
        msg.error = "Faltan WHATSAPP_ACCESS_TOKEN o WHATSAPP_PHONE_NUMBER_ID"
        db.commit()
        db.refresh(msg)
        return msg

    payload = {
        "messaging_product": "whatsapp",
        "to": telefono,
        "type": "template",
        "template": {
            "name": cfg["template"],
            "language": {"code": cfg["language"]},
            "components": [{
                "type": "body",
                "parameters": [
                    {"type": "text", "text": orden.cliente_nombre[:60]},
                    {"type": "text", "text": str(orden.numero_preparado)},
                    {"type": "text", "text": orden.descripcion_preparado[:120]},
                    {"type": "text", "text": f"{float(orden.cantidad or 0):.3f}"},
                    {"type": "text", "text": _saldo_texto(orden)},
                ],
            }],
        },
    }

    url = f"https://graph.facebook.com/{cfg['api_version']}/{cfg['phone_number_id']}/messages"
    req = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {cfg['access_token']}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=15) as response:
            body = json.loads(response.read().decode("utf-8"))
        msg.estado = "enviado"
        msg.provider_message_id = (body.get("messages") or [{}])[0].get("id")
        msg.enviado_en = datetime.utcnow()
    except error.HTTPError as exc:
        msg.estado = "fallido"
        msg.error = exc.read().decode("utf-8")[:1000]
    except Exception as exc:
        msg.estado = "fallido"
        msg.error = str(exc)[:1000]

    db.commit()
    db.refresh(msg)
    return msg


def registrar_manual_abierto(db: Session, orden: OrdenPreparado) -> MensajeWhatsApp:
    telefono = normalizar_telefono(orden.cliente_telefono or (orden.cliente.telefono if orden.cliente else None), _cfg(db)["country"])
    msg = MensajeWhatsApp(
        cliente_id=orden.cliente_id,
        orden_preparado_id=orden.id,
        telefono=telefono,
        tipo=TIPO_PREPARADO_LISTO,
        mensaje_preview=preview_preparado_listo(orden),
        estado="manual_abierto" if telefono else "fallido",
        error=None if telefono else "Cliente sin teléfono válido",
        enviado_en=datetime.utcnow() if telefono else None,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg
