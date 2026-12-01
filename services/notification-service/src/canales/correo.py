"""
Canal "email": envía la notificación por SMTP (texto + HTML).

Sirve con cualquier servidor SMTP. Ejemplos de .env:
  Desarrollo (Mailpit): SMTP_HOST=mailpit  SMTP_PUERTO=1025 SMTP_SEGURIDAD=ninguna
  Gmail:                SMTP_HOST=smtp.gmail.com SMTP_PUERTO=587 SMTP_SEGURIDAD=starttls
                        SMTP_USUARIO=<cuenta> SMTP_CLAVE=<contraseña de aplicación>
  Office 365:           SMTP_HOST=smtp.office365.com SMTP_PUERTO=587 SMTP_SEGURIDAD=starttls
  Amazon SES:           SMTP_HOST=email-smtp.<región>.amazonaws.com SMTP_PUERTO=587 …
"""

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from src.canales.base import Canal, ConfiguracionIncompleta, Notificacion

SEGURIDADES = ("starttls", "ssl", "ninguna")


class CanalCorreo(Canal):
    nombre = "email"

    def __init__(self, settings):
        if not settings.SMTP_HOST:
            raise ConfiguracionIncompleta("falta SMTP_HOST")
        if settings.SMTP_SEGURIDAD not in SEGURIDADES:
            raise ConfiguracionIncompleta(
                f"SMTP_SEGURIDAD debe ser una de: {', '.join(SEGURIDADES)}"
            )
        if settings.SMTP_USUARIO and not settings.SMTP_CLAVE:
            raise ConfiguracionIncompleta("SMTP_USUARIO está definido pero falta SMTP_CLAVE")
        self.host = settings.SMTP_HOST
        self.puerto = settings.SMTP_PUERTO
        self.usuario = settings.SMTP_USUARIO
        self.clave = settings.SMTP_CLAVE
        self.remitente = settings.SMTP_REMITENTE
        self.seguridad = settings.SMTP_SEGURIDAD

    def aplica(self, notificacion: Notificacion) -> bool:
        return bool(notificacion.contacto.correo)

    def construir(self, notificacion: Notificacion) -> EmailMessage:
        mensaje = EmailMessage()
        mensaje["Subject"] = notificacion.asunto
        mensaje["From"] = self.remitente
        mensaje["To"] = formataddr((notificacion.contacto.nombre, notificacion.contacto.correo))
        # Mismo evento → mismo Message-ID: ayuda a los servidores a descartar duplicados
        mensaje["Message-ID"] = (
            f"<{notificacion.message_id}@omnicitas>" if notificacion.message_id
            else make_msgid(domain="omnicitas")
        )
        mensaje.set_content(notificacion.texto)
        mensaje.add_alternative(notificacion.html, subtype="html")
        return mensaje

    def enviar(self, notificacion: Notificacion) -> None:
        mensaje = self.construir(notificacion)
        if self.seguridad == "ssl":
            servidor = smtplib.SMTP_SSL(self.host, self.puerto, timeout=15,
                                        context=ssl.create_default_context())
        else:
            servidor = smtplib.SMTP(self.host, self.puerto, timeout=15)
        with servidor:
            if self.seguridad == "starttls":
                servidor.starttls(context=ssl.create_default_context())
            if self.usuario:
                servidor.login(self.usuario, self.clave)
            servidor.send_message(mensaje)
