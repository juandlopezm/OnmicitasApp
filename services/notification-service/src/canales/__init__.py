"""
Registro de canales. Para agregar uno nuevo, impórtelo y súmelo a
CANALES_DISPONIBLES; se activa con NOTIFICACIONES_CANALES en el .env.
"""

import logging

from src.canales.base import Canal, ConfiguracionIncompleta
from src.canales.correo import CanalCorreo
from src.canales.registro import CanalLog
from src.canales.webhook import CanalWebhook

logger = logging.getLogger(__name__)

CANALES_DISPONIBLES: dict[str, type[Canal]] = {
    CanalLog.nombre: CanalLog,
    CanalCorreo.nombre: CanalCorreo,
    CanalWebhook.nombre: CanalWebhook,
}


def construir_canales(settings) -> tuple[list[Canal], dict[str, str]]:
    """
    Devuelve (canales activos, problemas de configuración por nombre).
    Un canal mal configurado no detiene el servicio: queda fuera y se informa
    en el log y en /api/health.
    """
    nombres = [n.strip().lower() for n in (settings.CANALES or "").split(",") if n.strip()]
    activos: list[Canal] = []
    problemas: dict[str, str] = {}
    for nombre in dict.fromkeys(nombres):  # sin repetidos, en orden
        clase = CANALES_DISPONIBLES.get(nombre)
        if clase is None:
            problemas[nombre] = (
                f"canal desconocido (disponibles: {', '.join(CANALES_DISPONIBLES)})"
            )
            continue
        try:
            activos.append(clase(settings))
        except ConfiguracionIncompleta as exc:
            problemas[nombre] = str(exc)
    for nombre, problema in problemas.items():
        logger.error("[Notificaciones] Canal '%s' desactivado: %s", nombre, problema)
    if activos:
        logger.info("[Notificaciones] Canales activos: %s", ", ".join(c.nombre for c in activos))
    return activos, problemas
