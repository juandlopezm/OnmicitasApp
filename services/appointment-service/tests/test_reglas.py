"""Reglas de citas configurables por .env y publicadas en GET /api/citas/reglas."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.app import app
from src.config import settings as modulo_settings
from src.config.settings import settings
from src.services import scheduling_service
from src.services.scheduling_service import SchedulingService
from tests.conftest import COTIZANTE_ID

BOGOTA = ZoneInfo("America/Bogota")


@pytest.fixture
def reloj(monkeypatch, medical):
    # Horario 100: 10/03/2027 08:00. Ahora: 09/03/2027 20:00 → faltan 12 h
    for h in medical.horarios.values():
        h["fecha"] = "2027-03-10"
    monkeypatch.setattr(scheduling_service, "ahora", lambda: datetime(2027, 3, 9, 20, 0, tzinfo=BOGOTA))


def _agendar(db):
    return SchedulingService(db).agendar(COTIZANTE_ID, {"horario_id": 100})


def test_con_24h_la_cita_a_12h_se_rechaza(db, users, eventos, reloj):
    with pytest.raises(HTTPException) as exc:
        _agendar(db)
    assert exc.value.detail == "Las citas deben agendarse con al menos 24 horas de anticipación"


def test_con_12h_configuradas_la_misma_cita_se_acepta(db, users, eventos, reloj, monkeypatch):
    monkeypatch.setattr(settings, "CITAS_ANTICIPACION_HORAS", 12)
    assert _agendar(db)["estado"] == "programada"


@pytest.mark.parametrize("horas,texto", [(48, "48 horas"), (1, "1 hora"), (1.5, "1.5 horas")])
def test_el_mensaje_usa_el_valor_configurado(db, users, eventos, reloj, monkeypatch, horas, texto):
    monkeypatch.setattr(settings, "CITAS_ANTICIPACION_HORAS", horas)
    monkeypatch.setattr(scheduling_service, "ahora", lambda: datetime(2027, 3, 10, 7, 59, 30, tzinfo=BOGOTA))
    with pytest.raises(HTTPException) as exc:
        _agendar(db)
    assert exc.value.detail == f"Las citas deben agendarse con al menos {texto} de anticipación"


def test_cero_horas_desactiva_la_restriccion(db, users, eventos, reloj, monkeypatch):
    monkeypatch.setattr(settings, "CITAS_ANTICIPACION_HORAS", 0)
    monkeypatch.setattr(scheduling_service, "ahora", lambda: datetime(2027, 3, 10, 7, 59, tzinfo=BOGOTA))
    assert _agendar(db)["estado"] == "programada"


def test_cancelar_tambien_usa_el_parametro(db, users, eventos, reloj, monkeypatch):
    monkeypatch.setattr(settings, "CITAS_ANTICIPACION_HORAS", 6)
    cita = _agendar(db)  # faltan 12 h ≥ 6 h
    # 3 h antes: no se puede cancelar con 6 h configuradas
    monkeypatch.setattr(scheduling_service, "ahora", lambda: datetime(2027, 3, 10, 5, 0, tzinfo=BOGOTA))
    with pytest.raises(HTTPException) as exc:
        SchedulingService(db).cancelar(cita["id"], afiliado_id=COTIZANTE_ID)
    assert exc.value.detail == "Solo se puede cancelar con al menos 6 horas de anticipación"


# ── Endpoint público para el frontend ─────────────────────────────────────────

def test_endpoint_reglas_publica_los_valores(monkeypatch):
    monkeypatch.setattr(settings, "CITAS_ANTICIPACION_HORAS", 12)
    monkeypatch.setattr(settings, "CITAS_DIAS_MAXIMOS_AGENDAR", 60)
    r = TestClient(app).get("/api/citas/reglas")  # sin token
    assert r.status_code == 200
    assert r.json() == {
        "anticipacion_minima_horas": 12, "dias_maximos_agendar": 60, "dias_maximos_reagendar": 7,
        "recordatorio_horas_antes": 24, "zona_horaria": "America/Bogota",
    }


# ── Validación de los valores del .env ────────────────────────────────────────

@pytest.mark.parametrize("valor,error", [
    ("doce", "CITAS_ANTICIPACION_HORAS debe ser un número"),
    ("-1", "CITAS_ANTICIPACION_HORAS debe ser mayor o igual a 0"),
])
def test_valor_invalido_detiene_el_arranque(monkeypatch, valor, error):
    monkeypatch.setenv("CITAS_ANTICIPACION_HORAS", valor)
    with pytest.raises(RuntimeError, match=error):
        modulo_settings._numero("CITAS_ANTICIPACION_HORAS", 24)


def test_variable_vacia_usa_el_valor_por_defecto(monkeypatch):
    monkeypatch.setenv("CITAS_ANTICIPACION_HORAS", "")
    assert modulo_settings._numero("CITAS_ANTICIPACION_HORAS", 24) == 24
