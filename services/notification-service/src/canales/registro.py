"""Canal "log": escribe la notificación en el log del servicio (siempre disponible)."""

import logging

from src.canales.base import Canal, Notificacion

logger = logging.getLogger("notificaciones")


class CanalLog(Canal):
    nombre = "log"

    def __init__(self, settings=None):
        pass

    def enviar(self, notificacion: Notificacion) -> None:
        destino = notificacion.contacto.correo or "sin correo"
        logger.info("[Notificación] %s (titular: %s)", notificacion.texto, destino)
