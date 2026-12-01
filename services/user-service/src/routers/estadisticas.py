"""Admin — dashboard de indicadores de afiliados (ADR-0001)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.config.database import get_db
from src.routers.search import require_admin
from src.schemas_estadisticas import EstadisticasAfiliados
from src.services.estadisticas_service import EstadisticasAfiliadosService

router = APIRouter(tags=["Admin — Estadísticas"])


@router.get("/api/admin/estadisticas/afiliados", response_model=EstadisticasAfiliados)
def estadisticas_afiliados(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return EstadisticasAfiliadosService(db).calcular()
