"""
appointment-service — OmniCitas
Sub-domains: scheduling, management, history, events.
Owns: citas → db-appointments
Saga: HTTP lock (medical-service) → INSERT cita + outbox event → compensate on failure.
Events: a background task publishes the outbox (eventos_pendientes) to RabbitMQ.
"""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from fastapi import FastAPI
from src import errores_validacion
from src.config.database import SessionLocal, init_db
from src.config.settings import settings
from src.services import event_publisher
from src.routers.scheduling import router as scheduling_router
from src.routers.management import router as management_router
from src.routers.admin_citas import router as admin_router
from src.resilience.circuit_breakers import MEDICAL_SERVICE_CB, USER_SERVICE_CB


logger = logging.getLogger(__name__)


def _publicar_lote() -> None:
    db = SessionLocal()
    try:
        event_publisher.publicar_pendientes(db)
    finally:
        db.close()


async def _publicador_outbox() -> None:
    """Publica los eventos pendientes cada OUTBOX_INTERVALO_S segundos (fuera del request)."""
    while True:
        try:
            await asyncio.to_thread(_publicar_lote)  # pika y SQLAlchemy son bloqueantes
        except Exception as exc:  # nunca detener el ciclo (p. ej. base caída un momento)
            logger.warning("[Outbox] Ciclo de publicación falló: %s", exc)
        await asyncio.sleep(settings.OUTBOX_INTERVALO_S)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    tarea = asyncio.create_task(_publicador_outbox())
    yield
    tarea.cancel()
    with suppress(asyncio.CancelledError):
        await tarea


app = FastAPI(
    title="OmniCitas — appointment-service",
    description="Gestión de citas: agendamiento (Saga), cancelación, reagendamiento, historial.",
    version="1.0.0",
    lifespan=lifespan,
)

errores_validacion.registrar(app)  # 422 con mensaje en español (no una lista)

app.include_router(scheduling_router)
app.include_router(management_router)
app.include_router(admin_router)


@app.get("/api/health", tags=["Health"])
def health():
    return {
        "status": "ok"
    }
