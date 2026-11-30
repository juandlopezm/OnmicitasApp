"""
Pure notification logic (no RabbitMQ): turn a cita event into a notification text
and discard duplicate deliveries.

Message format (appointment-service outbox):
  {"id": "<uuid>", "tipo": "cita.created|cita.cancelled|cita.rescheduled",
   "ocurrido_en": "<iso>", "cita": {...cita.to_dict()...}}
"""

import json
from collections import OrderedDict


class MensajeInvalido(ValueError):
    """The message can never be processed (bad JSON, unknown type): do not requeue it."""


def _fecha_hora(cita: dict) -> str:
    fecha = cita.get("fecha") or "¿fecha?"
    hora = (cita.get("hora_inicio") or "")[:5] or "¿hora?"
    try:
        anio, mes, dia = fecha.split("-")
        fecha = f"{dia}/{mes}/{anio}"
    except ValueError:
        pass
    return f"{fecha} a las {hora}"


def texto_notificacion(tipo: str, cita: dict) -> str:
    paciente = cita.get("paciente_nombre") or "el paciente"
    numero = cita.get("id", "?")
    cuando = _fecha_hora(cita)
    if tipo == "cita.created":
        medico = cita.get("medico_nombre") or "su médico"
        especialidad = cita.get("especialidad_nombre")
        sede = cita.get("sede_nombre")
        detalle = f" ({especialidad})" if especialidad else ""
        lugar = f" en {sede}" if sede else ""
        return f"Cita {numero} programada para {paciente} el {cuando} con {medico}{detalle}{lugar}."
    if tipo == "cita.rescheduled":
        sede = cita.get("sede_nombre")
        lugar = f" en {sede}" if sede else ""
        return f"Cita {numero} de {paciente} reprogramada para el {cuando}{lugar}."
    if tipo == "cita.cancelled":
        return f"Cita {numero} de {paciente} del {cuando} fue cancelada."
    raise MensajeInvalido(f"Tipo de evento desconocido: {tipo!r}")


def leer_mensaje(cuerpo: bytes) -> tuple[str, str, dict]:
    """Returns (message_id, tipo, cita). Raises MensajeInvalido if malformed."""
    try:
        datos = json.loads(cuerpo)
    except (ValueError, UnicodeDecodeError) as exc:
        raise MensajeInvalido(f"JSON inválido: {exc}") from exc
    if not isinstance(datos, dict) or not isinstance(datos.get("cita"), dict):
        raise MensajeInvalido("Falta el objeto 'cita'")
    return str(datos.get("id") or ""), str(datos.get("tipo") or ""), datos["cita"]


class Deduplicador:
    """
    Remembers the last N message ids. Delivery is at-least-once (the outbox may
    republish after a failure), so the same event can arrive twice.
    In memory: after a restart a duplicate could slip through (acceptable for
    notifications; a durable store would be needed for strict exactly-once).
    """

    def __init__(self, capacidad: int = 10_000):
        self.capacidad = capacidad
        self._vistos: OrderedDict[str, None] = OrderedDict()

    def ya_procesado(self, message_id: str) -> bool:
        return bool(message_id) and message_id in self._vistos

    def marcar(self, message_id: str) -> None:
        if not message_id:
            return
        self._vistos[message_id] = None
        self._vistos.move_to_end(message_id)
        while len(self._vistos) > self.capacidad:
            self._vistos.popitem(last=False)
