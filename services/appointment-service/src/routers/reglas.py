"""
Reglas de citas configurables (.env), publicadas para el frontend.

El frontend no puede leer el .env en tiempo de ejecución: consulta este
endpoint para habilitar botones, mostrar avisos y limitar los selectores de
fecha con los mismos valores que aplica el backend. Es público (Kong no pide
token): no expone datos de ningún afiliado.
"""

from fastapi import APIRouter

from src.config.settings import settings

router = APIRouter(tags=["Reglas"])


@router.get("/api/citas/reglas")
def reglas():
    return {
        "anticipacion_minima_horas": settings.CITAS_ANTICIPACION_HORAS,
        "dias_maximos_agendar": settings.CITAS_DIAS_MAXIMOS_AGENDAR,
        "dias_maximos_reagendar": settings.CITAS_DIAS_MAXIMOS_REAGENDAR,
        "recordatorio_horas_antes": settings.RECORDATORIO_HORAS_ANTES,
        "lista_espera_dias_maximos": settings.LISTA_ESPERA_DIAS_MAXIMOS,
        "zona_horaria": settings.TIMEZONE,
    }
