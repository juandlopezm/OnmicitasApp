"""Admin — dashboard de indicadores de la agenda (ADR-0001)."""

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from src.config.database import get_db
from src.routers._auth import require_admin
from src.schemas_estadisticas import EstadisticasAgenda
from src.services.estadisticas_service import EstadisticasAgendaService

router = APIRouter(tags=["Admin — Estadísticas"])


@router.get("/api/admin/estadisticas/agenda", response_model=EstadisticasAgenda)
def estadisticas_agenda(
    desde: date | None = Query(None, description="Por defecto, el primer día del mes en curso"),
    hasta: date | None = Query(None, description="Por defecto, el último día del mes en curso"),
    especialidad_id: int | None = Query(None, ge=1),
    sede_id: int | None = Query(None, ge=1),
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return EstadisticasAgendaService(db).calcular(desde, hasta, especialidad_id, sede_id)
