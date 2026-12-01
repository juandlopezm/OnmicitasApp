"""
AvailabilityService — filters and returns available horario slots.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session
from fastapi import HTTPException
from src.config.settings import settings
from src.repositories.horario_repository import HorarioRepository

def anticipacion_minima() -> timedelta:
    """
    Misma regla que appointment-service (agendar y reagendar): el paciente solo
    puede tomar horarios que empiecen al menos CITAS_ANTICIPACION_HORAS después.
    Ambos servicios leen la misma variable del .env, así no se desincronizan.
    """
    return timedelta(hours=settings.CITAS_ANTICIPACION_HORAS)


def ahora_local() -> datetime:
    """Momento actual en la zona horaria de negocio (America/Bogota)."""
    return datetime.now(ZoneInfo(settings.TIMEZONE))


def hoy_local() -> date:
    """Fecha actual en la zona horaria de negocio."""
    return ahora_local().date()


class FechaNoPermitida(ValueError):
    """La fecha consultada no es a partir de mañana (REST → 422, GraphQL → error)."""


class AvailabilityService:
    def __init__(self, db: Session):
        self.repo = HorarioRepository(db)

    def reservables(self, medico_id: int, fecha: date) -> list:
        """
        Horarios disponibles que un paciente puede reservar. La usan REST y GraphQL
        para que las dos interfaces apliquen la misma regla.
        """
        # La fecha debe ser al menos el día de mañana en la zona de negocio
        # (America/Bogota). Con UTC, desde las 19:00 hora Colombia "hoy" ya era
        # el día siguiente y se bloqueaban los horarios de mañana.
        ahora = ahora_local()
        if fecha <= ahora.date():
            raise FechaNoPermitida("Solo se pueden consultar horarios a partir de mañana.")

        # "Mañana" no basta: con 24 h, a las 15:00 de hoy, mañana a las 08:00 faltan
        # 17 h y appointment-service rechazaría la cita. Solo se ofrecen los reservables.
        limite = ahora + anticipacion_minima()
        zona = ahora.tzinfo
        return [
            h for h in self.repo.get_disponibles(medico_id, fecha)
            if datetime.combine(h.fecha, h.hora_inicio, tzinfo=zona) >= limite
        ]

    def get_disponibles(self, medico_id: int, fecha: date) -> list[dict]:
        """REST: lista de dicts; fecha no permitida → 422."""
        try:
            return [h.to_dict() for h in self.reservables(medico_id, fecha)]
        except FechaNoPermitida as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
