"""
Pure notification logic (no RabbitMQ): turn a cita event into a notification text
and discard duplicate deliveries.

Message format (appointment-service outbox):
  {"id": "<uuid>", "tipo": "cita.created|cita.cancelled|cita.rescheduled|cita.reminder",
   "ocurrido_en": "<iso>", "cita": {...cita.to_dict()...}}
"""

import json
from collections import OrderedDict
from html import escape

from src.canales.base import Contacto, Notificacion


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
    if tipo == "cita.reminder":
        medico = cita.get("medico_nombre") or "su médico"
        sede = cita.get("sede_nombre")
        lugar = f" en {sede}" if sede else ""
        # Sin "mañana": si el servicio estuvo caído o la cita se reagendó, puede salir el mismo día
        return (f"Recordatorio: {paciente} tiene cita el {cuando} con {medico}{lugar}. "
                "Si no puede asistir, cancélela en OmniCitas para liberar el turno.")
    if tipo == "cita.cupo_ofrecido":
        # Lista de espera (ADR-0002): oferta con enlace de un solo uso
        especialidad = cita.get("especialidad_nombre") or "su especialidad"
        medico = cita.get("medico_nombre")
        sede = cita.get("sede_nombre")
        con = f" con {medico}" if medico else ""
        lugar = f" en {sede}" if sede else ""
        vence = cita.get("oferta_vence_hora")
        plazo = f" antes de las {vence}" if vence else ""
        enlace = cita.get("oferta_url") or ""
        return (f"Se liberó un cupo de {especialidad} para {paciente}: el {cuando}{con}{lugar}. "
                f"Tómalo{plazo} en {enlace} (sujeto a disponibilidad: lo obtiene quien confirme primero). "
                "Si no lo necesitas, ignora este mensaje.")
    raise MensajeInvalido(f"Tipo de evento desconocido: {tipo!r}")


def enlace_seguro(url) -> str | None:
    """Solo enlaces http(s): un "javascript:" u otro esquema nunca llega al HTML."""
    if isinstance(url, str) and url.startswith(("https://", "http://")):
        return url
    return None


ASUNTOS = {
    "cita.created": "Cita programada",
    "cita.rescheduled": "Cita reprogramada",
    "cita.cancelled": "Cita cancelada",
    "cita.reminder": "Recordatorio de su cita",
    "cita.cupo_ofrecido": "Se liberó un cupo para usted",
}


def asunto_notificacion(tipo: str, cita: dict) -> str:
    base = ASUNTOS.get(tipo)
    if base is None:
        raise MensajeInvalido(f"Tipo de evento desconocido: {tipo!r}")
    return f"OmniCitas — {base} ({_fecha_hora(cita)})"


def html_notificacion(tipo: str, cita: dict, texto: str, nombre: str) -> str:
    """Versión HTML del correo. Todo valor se escapa (los nombres vienen de usuarios)."""
    filas = [
        ("Paciente", cita.get("paciente_nombre")),
        ("Fecha", _fecha_hora(cita)),
        ("Médico", cita.get("medico_nombre")),
        ("Especialidad", cita.get("especialidad_nombre")),
        ("Sede", cita.get("sede_nombre")),
    ]
    detalle = "".join(
        f"<tr><td style='padding:4px 12px 4px 0;color:#555'>{escape(k)}</td>"
        f"<td style='padding:4px 0'><strong>{escape(str(v))}</strong></td></tr>"
        for k, v in filas if v
    )
    saludo = f"Hola {escape(nombre)}," if nombre else "Hola,"
    enlace = enlace_seguro(cita.get("oferta_url"))
    boton = (
        f"<p style='margin:20px 0'><a href='{escape(enlace, quote=True)}' "
        "style='background:#0f5f8c;color:#fff;padding:10px 18px;border-radius:6px;text-decoration:none'>"
        "Tomar este cupo</a></p>"
        if enlace else ""
    )
    return (
        "<div style='font-family:Arial,sans-serif;max-width:560px;color:#222'>"
        f"<h2 style='color:#0f5f8c;margin:0 0 12px'>{escape(ASUNTOS.get(tipo, 'OmniCitas'))}</h2>"
        f"<p>{saludo}</p><p>{escape(texto)}</p>{boton}"
        f"<table style='border-collapse:collapse;font-size:14px'>{detalle}</table>"
        "<p style='color:#888;font-size:12px;margin-top:24px'>"
        "Mensaje automático de OmniCitas. No responda a este correo.</p></div>"
    )


def construir_notificacion(message_id: str, tipo: str, cita: dict, contacto: Contacto) -> Notificacion:
    """Arma la notificación completa. Lanza MensajeInvalido si el tipo es desconocido."""
    texto = texto_notificacion(tipo, cita)
    return Notificacion(
        message_id=message_id,
        tipo=tipo,
        asunto=asunto_notificacion(tipo, cita),
        texto=texto,
        html=html_notificacion(tipo, cita, texto, contacto.nombre),
        contacto=contacto,
        cita=cita,
    )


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
