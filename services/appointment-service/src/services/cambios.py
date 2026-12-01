"""
Tiempo real del dashboard: detecta cambios en las citas y avisa por SSE.

  FuenteOutbox ──(cada N s, una consulta por réplica)──▶ Difusor ──▶ una cola por navegador ──▶ flujo_sse

- La fuente lee el último id del outbox (cada cambio de cita escribe ahí en su
  misma transacción). Está detrás de `FuenteCambios` para poder cambiarla por
  un consumidor de RabbitMQ o LISTEN/NOTIFY sin tocar el resto (ADR-0001).
- El Difusor consulta UNA vez por intervalo sin importar cuántos navegadores
  haya, y solo mientras haya al menos uno conectado.
- Cada navegador tiene una cola de tamaño 1: varios cambios seguidos se juntan
  en un aviso ("algo cambió, vuelve a pedir los datos").
"""

import asyncio
import json
import logging
from typing import AsyncIterator, Callable, Protocol

from src.models.evento_pendiente import EventoPendiente

logger = logging.getLogger(__name__)


class FuenteCambios(Protocol):
    def ultimo(self) -> tuple[int, str] | None:
        """(id, tipo) del cambio más reciente, o None si no hay ninguno."""


class FuenteOutbox:
    def __init__(self, fabrica_sesion: Callable):
        self._fabrica_sesion = fabrica_sesion

    def ultimo(self) -> tuple[int, str] | None:
        db = self._fabrica_sesion()
        try:
            fila = (
                db.query(EventoPendiente.id, EventoPendiente.routing_key)
                .order_by(EventoPendiente.id.desc())
                .first()
            )
            return (fila[0], fila[1]) if fila else None
        finally:
            db.close()


class Difusor:
    def __init__(self, fuente: FuenteCambios, intervalo_s: float):
        self.fuente = fuente
        self.intervalo_s = intervalo_s
        self._suscriptores: set[asyncio.Queue] = set()
        self._ultimo_id: int | None = None
        self._con_linea_base = False

    @property
    def conectados(self) -> int:
        return len(self._suscriptores)

    def suscribir(self) -> asyncio.Queue:
        cola: asyncio.Queue = asyncio.Queue(maxsize=1)
        self._suscriptores.add(cola)
        return cola

    def desuscribir(self, cola: asyncio.Queue) -> None:
        self._suscriptores.discard(cola)

    async def revisar(self) -> bool:
        """Una pasada: consulta la fuente y avisa si hubo cambio. Devuelve True si avisó."""
        if not self._suscriptores:
            self._con_linea_base = False  # al volver a haber público, se toma una nueva línea base
            return False
        ultimo = await asyncio.to_thread(self.fuente.ultimo)
        ultimo_id, tipo = ultimo if ultimo else (0, None)
        if not self._con_linea_base:
            self._ultimo_id, self._con_linea_base = ultimo_id, True
            return False
        if ultimo_id == self._ultimo_id:
            return False
        self._ultimo_id = ultimo_id
        aviso = {"ultimo_evento": ultimo_id, "tipo": tipo}
        for cola in list(self._suscriptores):
            if cola.full():
                continue  # ya tiene un aviso pendiente: basta con uno
            cola.put_nowait(aviso)
        return True

    async def ejecutar(self) -> None:
        while True:
            try:
                await self.revisar()
            except Exception as exc:  # base caída un momento: no detener el ciclo
                logger.warning("[Dashboard] No se pudo revisar cambios: %s", exc)
            await asyncio.sleep(self.intervalo_s)


def _evento(nombre: str, datos: dict) -> str:
    return f"event: {nombre}\ndata: {json.dumps(datos)}\n\n"


async def flujo_sse(difusor: Difusor, desconectado: Callable, duracion_s: float,
                    latido_s: float) -> AsyncIterator[str]:
    """
    Mensajes SSE para un navegador:
      conectado → cambio* (con latidos entre medio) → fin (a los duracion_s)
    Al recibir "fin" el navegador reconecta y Kong vuelve a validar su token.
    """
    cola = difusor.suscribir()
    reloj = asyncio.get_running_loop()
    limite = reloj.time() + duracion_s
    try:
        yield "retry: 5000\n" + _evento("conectado", {"duracion_s": duracion_s})
        while (restante := limite - reloj.time()) > 0:
            if await desconectado():
                return
            try:
                aviso = await asyncio.wait_for(cola.get(), timeout=min(latido_s, restante))
                yield _evento("cambio", aviso)
            except asyncio.TimeoutError:
                yield ": latido\n\n"  # comentario SSE: mantiene viva la conexión en Nginx/Kong
        yield _evento("fin", {"motivo": "renovar"})
    finally:
        difusor.desuscribir(cola)
