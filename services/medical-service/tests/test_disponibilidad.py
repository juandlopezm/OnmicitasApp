"""'Desde mañana' is evaluated in America/Bogota, not UTC."""

from datetime import date, datetime, timezone

import pytest
from fastapi import HTTPException

from src.services import availability_service
from src.services.availability_service import AvailabilityService


@pytest.fixture
def ahora_utc(monkeypatch):
    def fijar(momento_utc: datetime):
        class RelojFijo(datetime):
            @classmethod
            def now(cls, tz=None):
                return momento_utc.astimezone(tz) if tz else momento_utc

        monkeypatch.setattr(availability_service, "datetime", RelojFijo)

    return fijar


def test_a_las_8pm_en_colombia_se_pueden_ver_horarios_de_manana(db, medico, ahora_utc):
    # 2027-03-10 01:00 UTC = 2027-03-09 20:00 en Bogotá: "mañana" es el 10
    ahora_utc(datetime(2027, 3, 10, 1, 0, tzinfo=timezone.utc))
    assert availability_service.hoy_local() == date(2027, 3, 9)
    assert AvailabilityService(db).get_disponibles(medico.id, date(2027, 3, 10)) == []


def test_no_se_pueden_ver_horarios_de_hoy(db, medico, ahora_utc):
    ahora_utc(datetime(2027, 3, 10, 1, 0, tzinfo=timezone.utc))
    with pytest.raises(HTTPException) as exc:
        AvailabilityService(db).get_disponibles(medico.id, date(2027, 3, 9))
    assert exc.value.status_code == 422
