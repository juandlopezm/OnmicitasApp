"""
Despachador: entrega una notificación por todos los canales activos.

- Cada canal se intenta hasta `intentos` veces (espera 1 s, 2 s… entre intentos).
- Un canal que falla NO afecta a los demás ni hace que el mensaje se reprocese:
  así no se reenvía el correo cuando el que falló fue el webhook.
- Lleva contadores por canal para /api/health.
"""

import logging
import time
from dataclasses import dataclass

from src.canales.base import Canal, Notificacion

logger = logging.getLogger(__name__)


@dataclass
class EstadoCanal:
    enviados: int = 0
    omitidos: int = 0      # el destinatario no tiene dato para ese canal (p. ej. sin correo)
    fallidos: int = 0
    ultimo_error: str | None = None


class Despachador:
    def __init__(self, canales: list[Canal], intentos: int = 3, espera_base: float = 1.0,
                 dormir=time.sleep):
        self.canales = canales
        self.intentos = max(1, intentos)
        self.espera_base = espera_base
        self._dormir = dormir
        self.estado = {c.nombre: EstadoCanal() for c in canales}

    def enviar(self, notificacion: Notificacion) -> dict[str, str]:
        """Devuelve el resultado por canal: enviado | omitido | fallido."""
        resultados = {}
        for canal in self.canales:
            estado = self.estado[canal.nombre]
            if not canal.aplica(notificacion):
                estado.omitidos += 1
                resultados[canal.nombre] = "omitido"
                logger.info("[Notificaciones] %s omitido para el evento %s (el titular no tiene el dato)",
                            canal.nombre, notificacion.message_id)
                continue
            resultados[canal.nombre] = self._enviar_con_reintentos(canal, notificacion, estado)
        return resultados

    def _enviar_con_reintentos(self, canal: Canal, notificacion: Notificacion, estado: EstadoCanal) -> str:
        for intento in range(1, self.intentos + 1):
            try:
                canal.enviar(notificacion)
                estado.enviados += 1
                return "enviado"
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"[:300]
                if intento < self.intentos:
                    logger.warning("[Notificaciones] %s falló (intento %d/%d): %s",
                                   canal.nombre, intento, self.intentos, error)
                    self._dormir(self.espera_base * 2 ** (intento - 1))
                    continue
                estado.fallidos += 1
                estado.ultimo_error = error
                logger.error("[Notificaciones] %s no pudo entregar el evento %s tras %d intentos: %s",
                             canal.nombre, notificacion.message_id, self.intentos, error)
        return "fallido"

    def resumen(self) -> dict:
        return {nombre: vars(estado).copy() for nombre, estado in self.estado.items()}
