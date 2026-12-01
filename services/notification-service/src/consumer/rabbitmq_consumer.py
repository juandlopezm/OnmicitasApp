"""
RabbitMQ consumer of appointment events (cita.*).

- Durable queue bound to the topic exchange omnicitas.events with "cita.*".
- Manual ack: a message is acknowledged only AFTER it was processed, so a crash
  in the middle means redelivery, not loss.
- Duplicates (same message_id) are acknowledged without notifying twice.
- Malformed messages are rejected without requeue (they would fail forever);
  an unexpected error is requeued once and rejected if it fails again.
- Runs in a background thread and reconnects with backoff if RabbitMQ is down.

Delivery goes through the channels enabled in NOTIFICACIONES_CANALES (log,
email, webhook…; see src/canales). A failing channel is retried on its own and
never causes the message to be reprocessed, so the other channels don't resend.
"""

import logging
import threading
import time

import pika

from src.canales import construir_canales
from src.canales.base import Contacto, Notificacion
from src.canales.despachador import Despachador
from src.clientes.usuarios import ContactoNoDisponible, obtener_contacto
from src.config.settings import settings
from src.consumer.notificaciones import (
    Deduplicador,
    MensajeInvalido,
    asunto_notificacion,
    construir_notificacion,
    leer_mensaje,
)

logger = logging.getLogger(__name__)


class Consumidor:
    def __init__(self):
        self.estado = "detenido"   # detenido | conectando | conectado | reconectando | sin configurar
        self.procesados = 0
        self.duplicados = 0
        self.rechazados = 0
        self.sin_contacto = 0      # user-service no respondió: se notificó sin correo/teléfono
        self.ultimas: list[str] = []  # últimas notificaciones (para /api/health)
        canales, self.canales_desactivados = construir_canales(settings)
        self.despachador = Despachador(canales, intentos=settings.INTENTOS)
        self._dedup = Deduplicador()
        self._detener = threading.Event()
        self._conexion = None
        self._canal = None
        self._hilo: threading.Thread | None = None

    # ── Ciclo de vida ─────────────────────────────────────────────────────────

    def iniciar(self) -> None:
        if not settings.RABBITMQ_URL:
            self.estado = "sin configurar"
            logger.warning("[Notificaciones] RABBITMQ_URL no configurada: el consumidor no arranca")
            return
        self._hilo = threading.Thread(target=self._ejecutar, name="consumidor-citas", daemon=True)
        self._hilo.start()

    def detener(self) -> None:
        self._detener.set()
        conexion, canal = self._conexion, self._canal
        if conexion is not None and canal is not None:
            try:
                # pika no es thread-safe: se pide al hilo del consumidor que pare
                conexion.add_callback_threadsafe(canal.stop_consuming)
            except Exception:
                pass
        if self._hilo is not None:
            self._hilo.join(timeout=10)
        self.estado = "detenido"

    def _ejecutar(self) -> None:
        espera = 2
        while not self._detener.is_set():
            try:
                self.estado = "conectando"
                self._consumir()
                espera = 2
            except Exception as exc:
                if self._detener.is_set():
                    break
                self.estado = "reconectando"
                logger.warning("[Notificaciones] Conexión con RabbitMQ perdida (%s); reintento en %ss", exc, espera)
                self._detener.wait(espera)
                espera = min(espera * 2, 30)
            finally:
                self._cerrar()

    def _consumir(self) -> None:
        params = pika.URLParameters(settings.RABBITMQ_URL)
        params.heartbeat = 30
        self._conexion = pika.BlockingConnection(params)
        self._canal = canal = self._conexion.channel()
        canal.exchange_declare(exchange=settings.EXCHANGE, exchange_type="topic", durable=True)
        canal.queue_declare(queue=settings.COLA, durable=True)
        canal.queue_bind(queue=settings.COLA, exchange=settings.EXCHANGE, routing_key="cita.*")
        canal.basic_qos(prefetch_count=settings.PREFETCH)
        canal.basic_consume(queue=settings.COLA, on_message_callback=self.al_recibir, auto_ack=False)
        self.estado = "conectado"
        logger.info("[Notificaciones] Escuchando cita.* en la cola %s", settings.COLA)
        canal.start_consuming()  # bloquea hasta stop_consuming() o error de conexión

    def _cerrar(self) -> None:
        if self._conexion is not None and self._conexion.is_open:
            try:
                self._conexion.close()
            except Exception:
                pass
        self._conexion = self._canal = None

    # ── Procesamiento de cada mensaje ─────────────────────────────────────────

    def al_recibir(self, canal, method, properties, cuerpo: bytes) -> None:
        try:
            message_id, tipo, cita = leer_mensaje(cuerpo)
            message_id = message_id or getattr(properties, "message_id", "") or ""
            if self._dedup.ya_procesado(message_id):
                self.duplicados += 1
                logger.info("[Notificaciones] Duplicado ignorado: %s", message_id)
                canal.basic_ack(delivery_tag=method.delivery_tag)
                return
            notificacion = self._armar(message_id, tipo or method.routing_key, cita)
            self._notificar(notificacion)
            self._dedup.marcar(message_id)
            self.procesados += 1
            canal.basic_ack(delivery_tag=method.delivery_tag)
        except MensajeInvalido as exc:
            self.rechazados += 1
            logger.error("[Notificaciones] Mensaje descartado (%s): %r", exc, cuerpo[:200])
            canal.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        except Exception:
            # Error inesperado: se reintenta una vez; si vuelve a fallar se descarta
            reintentar = not method.redelivered
            if not reintentar:
                self.rechazados += 1
            logger.exception("[Notificaciones] Error procesando el mensaje (reintentar=%s)", reintentar)
            canal.basic_nack(delivery_tag=method.delivery_tag, requeue=reintentar)

    def _armar(self, message_id: str, tipo: str, cita: dict) -> Notificacion:
        asunto_notificacion(tipo, cita)  # tipo desconocido → MensajeInvalido, antes de ir a la red
        try:
            # Se avisa al titular de la cuenta, también cuando la cita es de un beneficiario
            contacto = obtener_contacto(cita.get("afiliado_id"), settings.USER_SERVICE_URL)
        except ContactoNoDisponible as exc:
            self.sin_contacto += 1
            logger.warning("[Notificaciones] Evento %s sin datos de contacto: %s", message_id, exc)
            contacto = Contacto(afiliado_id=cita.get("afiliado_id"))
        return construir_notificacion(message_id, tipo, cita, contacto)

    def _notificar(self, notificacion: Notificacion) -> None:
        self.despachador.enviar(notificacion)
        self.ultimas = (self.ultimas + [notificacion.texto])[-5:]


consumidor = Consumidor()
