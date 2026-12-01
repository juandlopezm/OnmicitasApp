"""Availability: no past dates, CITAS_ANTICIPACION_HORAS ahead, evaluated in America/Bogota (not UTC)."""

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


def test_fechas_pasadas_dan_422(db, medico, ahora_utc):
    ahora_utc(datetime(2027, 3, 10, 1, 0, tzinfo=timezone.utc))  # 09/03 20:00 en Bogotá
    with pytest.raises(HTTPException) as exc:
        AvailabilityService(db).get_disponibles(medico.id, date(2027, 3, 8))
    assert exc.value.status_code == 422
    assert exc.value.detail == "No se pueden consultar horarios de fechas pasadas."


def test_hoy_con_24h_no_ofrece_nada(db, medico, ahora_utc):
    # Antes "hoy" daba 422 fijo; ahora lo decide la anticipación: con 24 h, nada de hoy cumple
    ahora_utc(datetime(2027, 3, 9, 13, 0, tzinfo=timezone.utc))  # 08:00 en Bogotá
    _horarios(db, medico, date(2027, 3, 9), "09:00", "18:00")
    assert AvailabilityService(db).get_disponibles(medico.id, date(2027, 3, 9)) == []


def test_con_2h_se_ofrecen_horarios_del_mismo_dia(db, medico, ahora_utc, monkeypatch):
    from src.config.settings import settings
    monkeypatch.setattr(settings, "CITAS_ANTICIPACION_HORAS", 2)
    ahora_utc(datetime(2027, 3, 9, 13, 0, tzinfo=timezone.utc))  # 08:00 en Bogotá
    _horarios(db, medico, date(2027, 3, 9), "09:00", "10:00", "18:00")
    # 09:00 (1 h) no; 10:00 (2 h exactas) y 18:00 sí
    assert _horas(AvailabilityService(db).get_disponibles(medico.id, date(2027, 3, 9))) == ["10:00", "18:00"]


# ── Solo horarios con 24 h de anticipación (misma regla que appointment-service) ──
# Antes se ofrecía todo "mañana": a las 20:30, mañana a las 08:00 aparecía en el
# selector y appointment-service rechazaba la cita después de elegirla.

def _horarios(db, medico, fecha: date, *horas: str):
    from datetime import time
    from src.models.horario import Horario
    for hora in horas:
        inicio = time.fromisoformat(hora)
        db.add(Horario(medico_id=medico.id, sede_id=medico.sede_id_prueba, fecha=fecha,
                       hora_inicio=inicio, hora_fin=inicio, estado="disponible"))
    db.commit()


def _horas(resultado):
    return [h["hora_inicio"][:5] for h in resultado]


def test_manana_solo_los_que_faltan_24h_o_mas(db, medico, ahora_utc):
    # 2027-03-10 01:30 UTC = 2027-03-09 20:30 en Bogotá
    ahora_utc(datetime(2027, 3, 10, 1, 30, tzinfo=timezone.utc))
    _horarios(db, medico, date(2027, 3, 10), "08:00", "20:00", "20:30", "21:00")
    # 08:00 (11 h 30) y 20:00 (23 h 30) no; 20:30 (24 h exactas) y 21:00 sí
    assert _horas(AvailabilityService(db).get_disponibles(medico.id, date(2027, 3, 10))) == ["20:30", "21:00"]


def test_pasado_manana_se_ofrece_completo(db, medico, ahora_utc):
    ahora_utc(datetime(2027, 3, 10, 1, 30, tzinfo=timezone.utc))
    _horarios(db, medico, date(2027, 3, 11), "07:00", "08:00")
    assert _horas(AvailabilityService(db).get_disponibles(medico.id, date(2027, 3, 11))) == ["07:00", "08:00"]


def test_madrugada_casi_todo_manana_disponible(db, medico, ahora_utc):
    # 2027-03-09 06:00 UTC = 01:00 en Bogotá: mañana desde la 01:00 ya cumple las 24 h
    ahora_utc(datetime(2027, 3, 9, 6, 0, tzinfo=timezone.utc))
    _horarios(db, medico, date(2027, 3, 10), "00:30", "01:00", "08:00")
    assert _horas(AvailabilityService(db).get_disponibles(medico.id, date(2027, 3, 10))) == ["01:00", "08:00"]


def test_la_anticipacion_se_configura_con_la_misma_variable(db, medico, ahora_utc, monkeypatch):
    from src.config.settings import settings
    # 20:30 en Bogotá; con 12 h configuradas, mañana desde las 08:30 ya se ofrece
    monkeypatch.setattr(settings, "CITAS_ANTICIPACION_HORAS", 12)
    ahora_utc(datetime(2027, 3, 10, 1, 30, tzinfo=timezone.utc))
    _horarios(db, medico, date(2027, 3, 10), "08:00", "08:30", "20:00")
    assert _horas(AvailabilityService(db).get_disponibles(medico.id, date(2027, 3, 10))) == ["08:30", "20:00"]
