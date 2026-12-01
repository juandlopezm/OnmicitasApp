"""
notification-service — OmniCitas
Consumes appointment events (cita.*) from RabbitMQ and delivers a notification
for each one through the channels enabled in NOTIFICACIONES_CANALES
(log, email, webhook — see src/canales).
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.consumer.rabbitmq_consumer import consumidor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    consumidor.iniciar()
    yield
    consumidor.detener()


app = FastAPI(
    title="OmniCitas — notification-service",
    description="Consume eventos de citas desde RabbitMQ y emite notificaciones.",
    version="0.2.0",
    lifespan=lifespan,
)


@app.get("/api/health", tags=["Health"])
def health():
    return {
        "status": "ok",
        "consumidor": consumidor.estado,
        "procesados": consumidor.procesados,
        "duplicados": consumidor.duplicados,
        "rechazados": consumidor.rechazados,
        "sin_contacto": consumidor.sin_contacto,
        # Por canal: enviados, omitidos (titular sin el dato), fallidos y último error
        "canales": consumidor.despachador.resumen(),
        # Canales pedidos en NOTIFICACIONES_CANALES que no arrancaron, y por qué
        "canales_desactivados": consumidor.canales_desactivados,
        "ultimas_notificaciones": consumidor.ultimas,
    }
