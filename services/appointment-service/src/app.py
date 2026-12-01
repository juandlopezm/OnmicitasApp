"""
appointment-service — OmniCitas
Sub-domains: scheduling, management, history, events.
Owns: citas → db-appointments
Saga: HTTP lock (medical-service) → INSERT cita + outbox event → compensate on failure.
Events: a background task publishes the outbox (eventos_pendientes) to RabbitMQ.
Reminders: another task adds cita.reminder to the outbox when a cita enters the
reminder window (RECORDATORIO_HORAS_ANTES).
"""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from fastapi import FastAPI
from src import errores_validacion
from src.config.database import SessionLocal, init_db
from src.config.settings import settings
from src.services import event_publisher, recordatorios
from src.routers.scheduling import router as scheduling_router
from src.routers.management import router as management_router
from src.routers.admin_citas import router as admin_router
from src.routers.reglas import router as reglas_router
from src.routers.estadisticas import difusor, router as estadisticas_router
from src.routers.lista_espera import router as lista_espera_router
from src.services import asignador
from src.services.completar_edades import completar_edades
from src.resilience.circuit_breakers import MEDICAL_SERVICE_CB, USER_SERVICE_CB


logger = logging.getLogger(__name__)


def _con_sesion(trabajo) -> None:
    db = SessionLocal()
    try:
        trabajo(db)
    finally:
        db.close()


async def _repetir(nombre: str, trabajo, intervalo_s: float) -> None:
    """Ejecuta trabajo(db) cada intervalo_s segundos, fuera de los requests."""
    while True:
        try:
            await asyncio.to_thread(_con_sesion, trabajo)  # pika y SQLAlchemy son bloqueantes
        except Exception as exc:  # nunca detener el ciclo (p. ej. base caída un momento)
            logger.warning("[%s] Ciclo falló: %s", nombre, exc)
        await asyncio.sleep(intervalo_s)


async def _una_vez(nombre: str, trabajo) -> None:
    """Ejecuta trabajo(db) una vez en segundo plano; un fallo se registra, no detiene el servicio."""
    try:
        await asyncio.to_thread(_con_sesion, trabajo)
    except Exception as exc:
        logger.warning("[%s] Falló: %s", nombre, exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    tareas = [
        # Outbox → RabbitMQ
        asyncio.create_task(_repetir("Outbox", event_publisher.publicar_pendientes,
                                     settings.OUTBOX_INTERVALO_S)),
        # Citas que entran en la ventana del recordatorio → evento cita.reminder
        asyncio.create_task(_repetir("Recordatorios", recordatorios.registrar_recordatorios,
                                     settings.RECORDATORIO_INTERVALO_S)),
        # Dashboard en tiempo real: detecta cambios de citas y avisa por SSE
        asyncio.create_task(difusor.ejecutar()),
        # Lista de espera: ofrece cupos libres (una sola réplica por vuelta, ADR-0002)
        asyncio.create_task(_repetir("ListaEspera", asignador.ejecutar_ciclo,
                                     settings.LISTA_ESPERA_INTERVALO_S)),
        # Una sola vez: edad del paciente en citas anteriores a esa columna
        asyncio.create_task(_una_vez("Edades", completar_edades)),
    ]
    yield
    for tarea in tareas:
        tarea.cancel()
    for tarea in tareas:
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
app.include_router(reglas_router)
app.include_router(estadisticas_router)
app.include_router(lista_espera_router)


@app.get("/api/health", tags=["Health"])
def health():
    return {
        "status": "ok"
    }
