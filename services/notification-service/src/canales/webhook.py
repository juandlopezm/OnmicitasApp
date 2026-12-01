"""
Canal "webhook": envía cada notificación como JSON (POST) a WEBHOOK_URL.

Es la integración universal: n8n, Make, Zapier o el backend de un proveedor de
WhatsApp/SMS reciben el JSON y deciden qué hacer, sin tocar OmniCitas.

Cuerpo enviado:
  {
    "evento": "cita.created", "id": "<id único del evento>",
    "asunto": "...", "mensaje": "...",
    "destinatario": {"afiliado_id": 1, "nombre": "...", "correo": "...",
                     "telefono": "3001234567", "telefono_internacional": "+573001234567"},
    "cita": {... datos de la cita ...}
  }

Seguridad (opcional, ambas se pueden usar a la vez):
  WEBHOOK_TOKEN   → cabecera "Authorization: Bearer <token>" (fácil en n8n/Make)
  WEBHOOK_SECRETO → cabecera "X-OmniCitas-Firma: sha256=<HMAC-SHA256 del cuerpo>"
El receptor puede usar "id" (también en la cabecera X-OmniCitas-Evento) para
descartar entregas repetidas.
"""

import hashlib
import hmac
import json
import urllib.request

from src.canales.base import Canal, ConfiguracionIncompleta, Notificacion


class CanalWebhook(Canal):
    nombre = "webhook"

    def __init__(self, settings):
        if not settings.WEBHOOK_URL:
            raise ConfiguracionIncompleta("falta WEBHOOK_URL")
        if not settings.WEBHOOK_URL.startswith(("http://", "https://")):
            raise ConfiguracionIncompleta("WEBHOOK_URL debe empezar por http:// o https://")
        self.url = settings.WEBHOOK_URL
        self.token = settings.WEBHOOK_TOKEN
        self.secreto = settings.WEBHOOK_SECRETO
        self.indicativo = settings.INDICATIVO

    def cuerpo(self, notificacion: Notificacion) -> bytes:
        contacto = notificacion.contacto
        return json.dumps({
            "evento": notificacion.tipo,
            "id": notificacion.message_id,
            "asunto": notificacion.asunto,
            "mensaje": notificacion.texto,
            "destinatario": {
                "afiliado_id": contacto.afiliado_id,
                "nombre": contacto.nombre,
                "correo": contacto.correo,
                "telefono": contacto.telefono,
                "telefono_internacional": contacto.telefono_internacional(self.indicativo),
            },
            "cita": notificacion.cita,
        }, ensure_ascii=False, default=str).encode("utf-8")

    def enviar(self, notificacion: Notificacion) -> None:
        cuerpo = self.cuerpo(notificacion)
        cabeceras = {
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "OmniCitas-Notificaciones/1.0",
            "X-OmniCitas-Evento": notificacion.message_id,
        }
        if self.token:
            cabeceras["Authorization"] = f"Bearer {self.token}"
        if self.secreto:
            firma = hmac.new(self.secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
            cabeceras["X-OmniCitas-Firma"] = f"sha256={firma}"
        solicitud = urllib.request.Request(self.url, data=cuerpo, headers=cabeceras, method="POST")
        # Una respuesta 4xx/5xx lanza HTTPError → el despachador reintenta
        with urllib.request.urlopen(solicitud, timeout=10) as respuesta:
            respuesta.read()
