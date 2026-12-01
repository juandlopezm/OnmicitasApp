"""
AvailabilityService — filters and returns available horario slots.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session
from fastapi import HTTPException
from src.config.settings import settings
from src.repositories.horario_repository import HorarioRepository

# Misma regla que appointment-service (agendar y reagendar): el paciente solo
# puede tomar horarios que empiecen al menos 24 h después. Si cambia allí,
# cambia aquí; si no, el selector ofrecería horarios que luego se rechazan.
ANTICIPACION_MINIMA = timedelta(hours=24)


def ahora_local() -> datetime:
    """Momento actual en la zona horaria de negocio (America/Bogota)."""
    return datetime.now(ZoneInfo(settings.TIMEZONE))


def hoy_local() -> date:
    """Fecha actual en la zona horaria de negocio."""
    return ahora_local().date()


class AvailabilityService:
    def __init__(self, db: Session):
        self.repo = HorarioRepository(db)

    def get_disponibles(self, medico_id: int, fecha: date) -> list[dict]:
        # Restricción: la fecha debe ser al menos el día de mañana en la zona de
        # negocio (America/Bogota). Con UTC, desde las 19:00 hora Colombia "hoy"
        # ya era el día siguiente y se bloqueaban los horarios de mañana.
        ahora = ahora_local()
        if fecha <= ahora.date():
            raise HTTPException(
                status_code=422,
                detail="Solo se pueden consultar horarios a partir de mañana.",
            )

        # "Mañana" no basta: a las 15:00 de hoy, mañana a las 08:00 faltan 17 h y
        # appointment-service rechazaría la cita. Solo se ofrecen los reservables.
        limite = ahora + ANTICIPACION_MINIMA
        zona = ahora.tzinfo
        horarios = self.repo.get_disponibles(medico_id, fecha)
        return [
            h.to_dict() for h in horarios
            if datetime.combine(h.fecha, h.hora_inicio, tzinfo=zona) >= limite
        ]
