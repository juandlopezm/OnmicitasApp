"""
EventoPendiente — transactional outbox for RabbitMQ events.

The event row is inserted in the SAME transaction as the cita change, so an event
exists if and only if the change was committed. A background task publishes the
pending rows (see services/event_publisher.py) and marks them as published.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Index, Integer, String, Text

from src.config.database import Base


class EventoPendiente(Base):
    __tablename__ = "eventos_pendientes"

    __table_args__ = (
        # The publisher only reads unpublished rows, oldest first
        Index("ix_eventos_pendientes_publicado_id", "publicado_en", "id"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    # Sent as AMQP message_id: lets consumers discard duplicates (at-least-once delivery)
    message_id = Column(String(36), nullable=False, unique=True, default=lambda: str(uuid.uuid4()))
    routing_key = Column(String(50), nullable=False)
    payload = Column(Text, nullable=False)  # JSON
    creado_en = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    publicado_en = Column(DateTime, nullable=True)
    intentos = Column(Integer, nullable=False, default=0)
    ultimo_error = Column(String(300), nullable=True)
