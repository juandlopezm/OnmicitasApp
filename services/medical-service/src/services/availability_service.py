"""
AvailabilityService — filters and returns available horario slots.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session
from fastapi import HTTPException
from src.config.settings import settings
from src.repositories.horario_repository import HorarioRepository


def hoy_local() -> date:
    """Fecha actual en la zona horaria de negocio."""
    return datetime.now(ZoneInfo(settings.TIMEZONE)).date()


class AvailabilityService:
    def __init__(self, db: Session):
        self.repo = HorarioRepository(db)

    def get_disponibles(self, medico_id: int, fecha: date) -> list[dict]:
        # Restricción: la fecha debe ser al menos el día de mañana en la zona de
        # negocio (America/Bogota). Con UTC, desde las 19:00 hora Colombia "hoy"
        # ya era el día siguiente y se bloqueaban los horarios de mañana.
        hoy = hoy_local()
        if fecha <= hoy:
            raise HTTPException(
                status_code=422,
                detail="Solo se pueden consultar horarios a partir de mañana.",
            )

        horarios = self.repo.get_disponibles(medico_id, fecha)
        return [h.to_dict() for h in horarios]
