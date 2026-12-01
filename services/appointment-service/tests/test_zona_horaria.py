"""The 24h rule uses the appointment's real start time in America/Bogota."""

from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from src.models.cita import Cita
from src.services import scheduling_service
from src.services.scheduling_service import SchedulingService
from tests.conftest import COTIZANTE_ID

BOGOTA = ZoneInfo("America/Bogota")
FECHA_CITA = date(2027, 3, 10)  # horario 100: 08:00–08:30 hora Colombia


@pytest.fixture
def reloj(monkeypatch, medical):
    for h in medical.horarios.values():
        h["fecha"] = FECHA_CITA.isoformat()

    def fijar(momento: datetime):
        monkeypatch.setattr(scheduling_service, "ahora", lambda: momento)

    return fijar


def _agendar(db):
    return SchedulingService(db).agendar(COTIZANTE_ID, {"horario_id": 100})


def test_agendar_con_23h30_de_anticipacion_se_rechaza(db, users, eventos, reloj):
    reloj(datetime(2027, 3, 9, 8, 30, tzinfo=BOGOTA))
    with pytest.raises(HTTPException) as exc:
        _agendar(db)
    assert exc.value.status_code == 422


def test_agendar_con_24h_exactas_se_permite(db, users, eventos, reloj):
    reloj(datetime(2027, 3, 9, 8, 0, tzinfo=BOGOTA))
    assert _agendar(db)["estado"] == "programada"


def test_agendar_cuenta_desde_la_hora_de_la_cita_no_desde_medianoche(db, users, eventos, reloj):
    # 07:00 del día anterior: faltan 25 h para las 08:00 (antes se medía hasta
    # la medianoche y se rechazaba)
    reloj(datetime(2027, 3, 9, 7, 0, tzinfo=BOGOTA))
    assert _agendar(db)["estado"] == "programada"


def test_el_reloj_en_utc_da_el_mismo_resultado(db, users, eventos, reloj):
    # 13:30 UTC = 08:30 Bogotá → faltan 23 h 30 min
    reloj(datetime(2027, 3, 9, 13, 30, tzinfo=timezone.utc))
    with pytest.raises(HTTPException):
        _agendar(db)


def test_admin_no_tiene_restriccion_de_anticipacion(db, users, eventos, reloj):
    reloj(datetime(2027, 3, 10, 7, 0, tzinfo=BOGOTA))
    cita = SchedulingService(db).agendar(COTIZANTE_ID, {"horario_id": 100}, admin=True)
    assert cita["estado"] == "programada"


@pytest.mark.parametrize("hora_actual,permitido", [(time(7, 59), True), (time(8, 1), False)])
def test_cancelar_respeta_24h_en_hora_colombia(db, users, eventos, reloj, hora_actual, permitido):
    reloj(datetime(2027, 3, 1, 9, 0, tzinfo=BOGOTA))
    cita = _agendar(db)

    reloj(datetime.combine(date(2027, 3, 9), hora_actual, tzinfo=BOGOTA))
    svc = SchedulingService(db)
    if permitido:
        assert svc.cancelar(cita["id"], afiliado_id=COTIZANTE_ID)["estado"] == "cancelada"
    else:
        with pytest.raises(HTTPException) as exc:
            svc.cancelar(cita["id"], afiliado_id=COTIZANTE_ID)
        assert exc.value.status_code == 422


# ── Reagendar: la regla de 24 h también aplica al horario NUEVO ───────────────
# Antes solo se revisaba la cita actual: un paciente podía mover su cita a un
# horario que empezaba en una hora (el selector ofrece "a partir de mañana").

@pytest.fixture
def cita_lejana(db, users, eventos, reloj, medical):
    """Cita el 12/03 08:00; el horario 101 (destino) queda el 10/03 08:30."""
    medical.horarios[100]["fecha"] = "2027-03-12"
    medical.horarios[101]["fecha"] = FECHA_CITA.isoformat()
    reloj(datetime(2027, 3, 1, 9, 0, tzinfo=BOGOTA))
    return _agendar(db)


def test_reagendar_a_horario_con_menos_de_24h_se_rechaza(db, medical, eventos, reloj, cita_lejana):
    reloj(datetime(2027, 3, 9, 9, 0, tzinfo=BOGOTA))  # faltan 23 h 30 min para el 10/03 08:30
    with pytest.raises(HTTPException) as exc:
        SchedulingService(db).reagendar(cita_lejana["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)
    assert exc.value.status_code == 422
    assert exc.value.detail == "El nuevo horario debe ser con al menos 24 horas de anticipación"
    # Nada cambió: el horario nuevo no se ocupó y la cita sigue en el original
    assert medical.ocupaciones == [100] and medical.horarios[101]["estado"] == "disponible"
    assert db.get(Cita, cita_lejana["id"]).horario_id == 100
    assert [tipo for tipo, _ in eventos] == ["cita.created"]


def test_reagendar_a_horario_con_mas_de_24h_se_permite(db, medical, reloj, cita_lejana):
    reloj(datetime(2027, 3, 9, 8, 0, tzinfo=BOGOTA))  # faltan 24 h 30 min
    cita = SchedulingService(db).reagendar(cita_lejana["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)
    assert cita["horario_id"] == 101 and cita["fecha"] == FECHA_CITA.isoformat()


def test_admin_puede_reagendar_a_horario_cercano(db, medical, reloj, cita_lejana):
    reloj(datetime(2027, 3, 10, 7, 0, tzinfo=BOGOTA))  # 1 h 30 min antes
    cita = SchedulingService(db).reagendar(cita_lejana["id"], {"horario_id": 101}, admin=True)
    assert cita["horario_id"] == 101
