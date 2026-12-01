"""
Recordatorios de citas: una tarea periódica (app lifespan) registra el evento
cita.reminder para cada cita activa que empieza dentro de la ventana
(RECORDATORIO_HORAS_ANTES, 24 h por defecto) y aún no fue recordada.

- El evento va al outbox en la MISMA transacción que la marca
  recordatorio_enviado_en: o quedan las dos cosas o ninguna. Luego el
  publicador del outbox lo lleva a RabbitMQ y notification-service avisa.
- Con varias réplicas, FOR UPDATE SKIP LOCKED evita que dos tomen la misma cita.
- Las fechas y horas de las citas son hora local (America/Bogota).
"""

import logging
from datetime import datetime, timezone

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from src.models.cita import ESTADOS_ACTIVOS, Cita
from src.services import event_publisher
from src.services import scheduling_service as agenda

logger = logging.getLogger(__name__)
LOTE = 200


def registrar_recordatorios(db: Session, momento: datetime | None = None) -> int:
    """Registra los recordatorios pendientes. Devuelve cuántos registró."""
    momento = momento or agenda.ahora()
    limite = momento + agenda.ventana_recordatorio()
    hoy, hora_actual = momento.date(), momento.time()
    ultimo_dia, hora_limite = limite.date(), limite.time()

    empieza_despues_de_ahora = or_(
        Cita.fecha > hoy, and_(Cita.fecha == hoy, Cita.hora_inicio > hora_actual)
    )
    empieza_dentro_de_la_ventana = or_(
        Cita.fecha < ultimo_dia, and_(Cita.fecha == ultimo_dia, Cita.hora_inicio <= hora_limite)
    )
    citas = (
        db.query(Cita)
        .filter(
            Cita.estado.in_(ESTADOS_ACTIVOS),
            Cita.recordatorio_enviado_en.is_(None),
            empieza_despues_de_ahora,
            empieza_dentro_de_la_ventana,
        )
        .order_by(Cita.fecha, Cita.hora_inicio, Cita.id)
        .limit(LOTE)
        .with_for_update(skip_locked=True)
        .all()
    )
    if not citas:
        db.rollback()  # libera la transacción de lectura
        return 0

    marca = datetime.now(timezone.utc)
    for cita in citas:
        cita.recordatorio_enviado_en = marca
        event_publisher.cita_reminder(db, cita.to_dict())
    db.commit()
    logger.info("[Recordatorios] %d recordatorio(s) registrados", len(citas))
    return len(citas)
