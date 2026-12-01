"""Admin — dashboard de indicadores de citas (ADR-0001)."""

from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from src.config.database import SessionLocal, get_db
from src.config.settings import settings
from src.routers.admin_citas import require_admin
from src.schemas_estadisticas import EstadisticasCitas
from src.services.cambios import Difusor, FuenteOutbox, flujo_sse
from src.services.estadisticas_service import EstadisticasCitasService

router = APIRouter(tags=["Admin — Estadísticas"])

# Una sola instancia por proceso (réplica); app.lifespan arranca su ciclo.
difusor = Difusor(FuenteOutbox(SessionLocal), settings.DASHBOARD_SSE_INTERVALO_S)


def get_difusor() -> Difusor:
    return difusor


@router.get("/api/admin/estadisticas/citas", response_model=EstadisticasCitas)
def estadisticas_citas(
    desde: date | None = Query(None, description="Por defecto, el primer día del mes en curso"),
    hasta: date | None = Query(None, description="Por defecto, el último día del mes en curso"),
    especialidad_id: int | None = Query(None, ge=1),
    sede_id: int | None = Query(None, ge=1),
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return EstadisticasCitasService(db).calcular(desde, hasta, especialidad_id, sede_id)


@router.get("/api/admin/estadisticas/stream")
async def estadisticas_stream(
    request: Request,
    _: dict = Depends(require_admin),
    difusor_: Difusor = Depends(get_difusor),
):
    """
    Server-Sent Events: "cambio" cada vez que cambia una cita (el dashboard
    vuelve a pedir los indicadores), latido cada DASHBOARD_SSE_LATIDO_S y "fin"
    a los DASHBOARD_SSE_DURACION_S para que el navegador reconecte.
    """
    return StreamingResponse(
        flujo_sse(
            difusor_, request.is_disconnected,
            duracion_s=settings.DASHBOARD_SSE_DURACION_S, latido_s=settings.DASHBOARD_SSE_LATIDO_S,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # Nginx: no acumular el flujo
            "Connection": "keep-alive",
        },
    )
