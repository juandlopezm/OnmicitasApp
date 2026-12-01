"""
Contrato de los canales de notificación.

Un canal recibe una Notificacion ya armada (asunto, texto, HTML, destinatario y
datos de la cita) y la entrega por su medio. Para agregar un canal nuevo
(WhatsApp, SMS, Telegram…):

  1. Cree una subclase de Canal con `nombre`, `aplica()` y `enviar()`.
  2. Regístrela en src/canales/__init__.py (CANALES_DISPONIBLES).
  3. Actívela con NOTIFICACIONES_CANALES en el .env.

enviar() debe lanzar una excepción si la entrega falla: el despachador la
reintenta y, si sigue fallando, la registra sin afectar a los demás canales.
"""

import re
from dataclasses import dataclass, field


@dataclass
class Contacto:
    """Datos del titular de la cuenta (a quien se avisa, también por sus beneficiarios)."""
    afiliado_id: int | None = None
    nombre: str = ""
    correo: str | None = None
    telefono: str | None = None

    def telefono_internacional(self, indicativo: str) -> str | None:
        """
        Formato E.164, el que piden WhatsApp y SMS:
          '300 123 4567'     + '57' → '+573001234567'  (número local: se antepone el indicativo)
          '+57 300 123 4567'        → '+573001234567'  (ya internacional: se respeta)
          '0057 3001234567'         → '+573001234567'
          '573001234567'            → '+573001234567'  (más de 10 dígitos: ya trae indicativo)
        Sin teléfono → None.
        """
        if not self.telefono:
            return None
        crudo = self.telefono.strip()
        digitos = re.sub(r"\D", "", crudo)
        if not digitos:
            return None
        if crudo.startswith("+"):
            return f"+{digitos}"
        if digitos.startswith("00"):
            return f"+{digitos[2:]}"
        indicativo = re.sub(r"\D", "", indicativo or "")
        if len(digitos) <= 10 and indicativo:
            return f"+{indicativo}{digitos}"
        return f"+{digitos}"


@dataclass
class Notificacion:
    message_id: str
    tipo: str            # cita.created | cita.cancelled | cita.rescheduled | cita.reminder
    asunto: str
    texto: str
    html: str
    contacto: Contacto
    cita: dict = field(default_factory=dict)


class Canal:
    nombre: str = ""

    def aplica(self, notificacion: Notificacion) -> bool:
        """False si a este destinatario no se le puede avisar por este canal (p. ej. sin correo)."""
        return True

    def enviar(self, notificacion: Notificacion) -> None:
        raise NotImplementedError


class ConfiguracionIncompleta(ValueError):
    """El canal está activado en NOTIFICACIONES_CANALES pero le falta una variable."""
