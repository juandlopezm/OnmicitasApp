"""
EventPublisher — transactional outbox for appointment events.

1. registrar(): the service adds the event to the outbox table in the SAME
   transaction as the cita change (no commit here). If the change is rolled
   back, the event disappears with it; if it is committed, the event is kept.
2. publicar_pendientes(): a background task (app lifespan) publishes pending
   events every few seconds and marks them as published. RabbitMQ is no longer
   in the request path, and an outage only delays events, it does not lose them.

Delivery is at-least-once: each message carries message_id so consumers can
discard duplicates. With several replicas, FOR UPDATE SKIP LOCKED keeps two
replicas from publishing the same row at the same time.
"""

import json
import logging
from datetime import datetime, timezone

import pika
from pika.exceptions import UnroutableError
from sqlalchemy.orm import Session

from src.config.settings import settings
from src.models.evento_pendiente import EventoPendiente

logger = logging.getLogger(__name__)
_EXCHANGE = "omnicitas.events"
LOTE = 50


# ── 1. Registro (dentro de la transacción del servicio) ───────────────────────

def registrar(db: Session, routing_key: str, cita: dict) -> EventoPendiente:
    """Adds the event to the outbox. The caller commits it together with the cita."""
    evento = EventoPendiente(routing_key=routing_key, payload=json.dumps(cita, default=str))
    db.add(evento)
    return evento


def cita_created(db: Session, cita: dict) -> EventoPendiente:
    return registrar(db, "cita.created", cita)


def cita_cancelled(db: Session, cita: dict) -> EventoPendiente:
    return registrar(db, "cita.cancelled", cita)


def cita_rescheduled(db: Session, cita: dict) -> EventoPendiente:
    return registrar(db, "cita.rescheduled", cita)


def cita_reminder(db: Session, cita: dict) -> EventoPendiente:
    return registrar(db, "cita.reminder", cita)


def cita_cupo_ofrecido(db: Session, oferta: dict) -> EventoPendiente:
    """Lista de espera (ADR-0002): el mensaje lleva el enlace de un solo uso."""
    return registrar(db, "cita.cupo_ofrecido", oferta)


# Campos con secretos de un solo uso: se borran de la copia guardada al publicar
CAMPOS_SECRETOS = ("oferta_url",)


def _sin_secretos(payload: str) -> str:
    """
    El outbox necesita el enlace de la oferta (con su token) hasta enviarlo; una
    vez publicado, la copia guardada no debe conservarlo: en la base solo queda
    el hash del token (ADR-0002).
    """
    datos = json.loads(payload)
    if not any(campo in datos for campo in CAMPOS_SECRETOS):
        return payload
    for campo in CAMPOS_SECRETOS:
        if campo in datos:
            datos[campo] = "[enviado]"
    return json.dumps(datos, default=str)


# ── 2. Publicación (tarea en segundo plano) ───────────────────────────────────

def _abrir_canal():
    """Connection + channel with publisher confirms. Returns (connection, channel)."""
    params = pika.URLParameters(settings.RABBITMQ_URL)
    params.socket_timeout = 5
    params.connection_attempts = 1
    conexion = pika.BlockingConnection(params)
    canal = conexion.channel()
    canal.exchange_declare(exchange=_EXCHANGE, exchange_type="topic", durable=True)
    canal.confirm_delivery()  # basic_publish raises if the broker does not accept it
    return conexion, canal


def _mensaje(evento: EventoPendiente) -> bytes:
    return json.dumps({
        "id": evento.message_id,
        "tipo": evento.routing_key,
        "ocurrido_en": evento.creado_en.isoformat() if evento.creado_en else None,
        "cita": json.loads(evento.payload),
    }).encode()


def publicar_pendientes(db: Session) -> int:
    """
    Publishes up to LOTE pending events, oldest first. Returns how many were published.
    On a broker error the batch stops (the rest stay pending for the next cycle).
    """
    if not settings.RABBITMQ_URL:
        return 0
    pendientes = (
        db.query(EventoPendiente)
        .filter(EventoPendiente.publicado_en.is_(None))
        .order_by(EventoPendiente.id)
        .limit(LOTE)
        .with_for_update(skip_locked=True)
        .all()
    )
    if not pendientes:
        db.rollback()
        return 0

    publicados = 0
    conexion = None
    try:
        conexion, canal = _abrir_canal()
        for evento in pendientes:
            canal.basic_publish(
                exchange=_EXCHANGE,
                routing_key=evento.routing_key,
                body=_mensaje(evento),
                properties=pika.BasicProperties(
                    message_id=evento.message_id,
                    type=evento.routing_key,
                    delivery_mode=2,  # persistent
                    content_type="application/json",
                ),
                # mandatory: if no queue is bound yet (consumer never started) the
                # broker returns the message → UnroutableError → it stays pending
                mandatory=True,
            )
            evento.intentos = (evento.intentos or 0) + 1
            evento.publicado_en = datetime.now(timezone.utc)
            evento.ultimo_error = None
            evento.payload = _sin_secretos(evento.payload)
            publicados += 1
    except UnroutableError:
        _marcar_error(pendientes, publicados, "Sin cola enlazada para el evento (¿notification-service activo?)")
    except Exception as exc:  # broker down, auth error, network…
        _marcar_error(pendientes, publicados, f"{type(exc).__name__}: {exc}")
    finally:
        if conexion is not None:
            try:
                conexion.close()
            except Exception:
                pass
    db.commit()
    if publicados:
        logger.info("[Outbox] %d evento(s) publicados", publicados)
    return publicados


def _marcar_error(pendientes: list[EventoPendiente], publicados: int, mensaje: str) -> None:
    evento = pendientes[publicados]  # the one that failed; the rest were not attempted
    evento.intentos = (evento.intentos or 0) + 1
    evento.ultimo_error = mensaje[:300]
    logger.warning("[Outbox] No se pudo publicar el evento %s: %s", evento.id, mensaje)
