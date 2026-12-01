"""Dashboard de agenda: ocupación, capacidad ociosa y próximo cupo, calculados a mano."""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import errores_validacion
from src.config.database import get_db
from src.config.settings import settings
from src.models.especialidad import Especialidad
from src.models.horario import Horario
from src.models.medico import Medico
from src.routers import estadisticas
from src.services import availability_service
from src.services.estadisticas_service import EstadisticasAgendaService

AHORA = datetime(2027, 3, 20, 10, 0, tzinfo=ZoneInfo("America/Bogota"))


@pytest.fixture
def reloj(monkeypatch):
    monkeypatch.setattr(availability_service, "ahora_local", lambda: AHORA)


def _horario(db, medico_id, sede_id, fecha, hora, estado="disponible"):
    inicio = time.fromisoformat(hora)
    db.add(Horario(medico_id=medico_id, sede_id=sede_id, fecha=date.fromisoformat(fecha),
                   hora_inicio=inicio, hora_fin=inicio, estado=estado))


@pytest.fixture
def agenda(db, medico):
    """
    Ana (activa, Medicina General) + Luis (inactivo, Odontología). Ahora: 20/03 10:00.
    Con 24 h de anticipación se puede reservar desde el 21/03 10:00.
    """
    sede = medico.sede_id_prueba
    _horario(db, medico.id, sede, "2027-03-10", "08:00")               # pasado libre → ocioso
    _horario(db, medico.id, sede, "2027-03-10", "08:30", "ocupado")
    _horario(db, medico.id, sede, "2027-03-20", "09:00")               # hoy, ya pasó → ocioso
    _horario(db, medico.id, sede, "2027-03-20", "11:00")               # hoy, aún no → no es ocioso
    _horario(db, medico.id, sede, "2027-03-21", "09:00")               # faltan 23 h: no reservable
    _horario(db, medico.id, sede, "2027-03-21", "10:00")               # justo 24 h → próximo cupo
    _horario(db, medico.id, sede, "2027-03-22", "08:00", "bloqueado")
    _horario(db, medico.id, sede, "2027-04-01", "08:00")               # fuera del periodo

    odonto = Especialidad(nombre="Odontología")
    db.add(odonto)
    db.flush()
    luis = Medico(nombres="Luis", apellidos="Gómez", especialidad_id=odonto.id,
                  especialidad_nombre="Odontología", activo=False)
    db.add(luis)
    db.flush()
    _horario(db, luis.id, sede, "2027-03-23", "08:00")                 # médico inactivo: no es cupo
    db.add(Especialidad(nombre="Pediatría"))                           # sin médicos ni horarios
    db.commit()
    return medico


def _calcular(db, **filtros):
    return EstadisticasAgendaService(db).calcular(date(2027, 3, 1), date(2027, 3, 31), **filtros)


def test_ocupacion_del_periodo(db, agenda, reloj):
    o = _calcular(db).ocupacion
    assert (o.disponibles, o.ocupados, o.bloqueados, o.ociosos) == (6, 1, 1, 2)
    assert o.pct_ocupacion == 14.3  # 1 / (6 + 1): los bloqueados no son capacidad


def test_por_medico_mas_ociosos_primero(db, agenda, reloj):
    medicos = _calcular(db).por_medico
    assert [(m.nombre, m.ofrecidos, m.ocupados, m.ociosos, m.pct_ocupacion) for m in medicos] == [
        ("Ana Pérez", 6, 1, 2, 16.7),
        ("Luis Gómez", 1, 0, 0, 0.0),
    ]


def test_por_dia(db, agenda, reloj):
    dias = [(d.fecha.isoformat(), d.disponibles, d.ocupados) for d in _calcular(db).por_dia]
    assert dias == [("2027-03-10", 1, 1), ("2027-03-20", 2, 0), ("2027-03-21", 2, 0),
                    ("2027-03-22", 0, 0), ("2027-03-23", 1, 0)]


def test_proximo_cupo_respeta_la_anticipacion_y_los_medicos_activos(db, agenda, reloj):
    cupos = {c.especialidad: c for c in _calcular(db).proximo_cupo}
    general = cupos["Medicina General"]
    assert (general.fecha, general.hora, general.dias_espera) == (date(2027, 3, 21), "10:00", 1)
    assert cupos["Odontología"].fecha is None      # solo tiene horarios de un médico inactivo
    assert cupos["Pediatría"].dias_espera is None
    # Las que tienen cupo primero; las que no, al final
    assert list(cupos)[0] == "Medicina General"


def test_proximo_cupo_con_otra_anticipacion(db, agenda, reloj, monkeypatch):
    monkeypatch.setattr(settings, "CITAS_ANTICIPACION_HORAS", 0)
    general = next(c for c in _calcular(db).proximo_cupo if c.especialidad == "Medicina General")
    assert (general.fecha, general.hora, general.dias_espera) == (date(2027, 3, 20), "11:00", 0)


def test_filtro_por_especialidad(db, agenda, reloj):
    datos = _calcular(db, especialidad_id=agenda.especialidad_id)
    assert datos.ocupacion.disponibles == 5
    assert [c.especialidad for c in datos.proximo_cupo] == ["Medicina General"]


def test_sin_horarios_no_inventa_porcentajes(db, reloj):
    o = _calcular(db).ocupacion
    assert o.disponibles == 0 and o.pct_ocupacion is None


def _api(db, admin: bool) -> TestClient:
    """Misma composición que src/app.py para este router, sin GraphQL (como test_api_validacion)."""
    app = FastAPI()
    errores_validacion.registrar(app)
    app.include_router(estadisticas.router)
    app.dependency_overrides[get_db] = lambda: db
    if admin:
        app.dependency_overrides[estadisticas.require_admin] = lambda: {"sub": "1", "role": "admin"}
    return TestClient(app)


def test_endpoint(db, agenda, reloj):
    r = _api(db, admin=True).get("/api/admin/estadisticas/agenda", params={"desde": "2027-03-01", "hasta": "2027-03-31"})
    assert r.status_code == 200, r.text
    assert r.json()["ocupacion"]["ocupados"] == 1


def test_endpoint_exige_admin(db):
    assert _api(db, admin=False).get("/api/admin/estadisticas/agenda").status_code in (401, 403)


def test_periodo_invalido(db, reloj):
    r = _api(db, admin=True).get("/api/admin/estadisticas/agenda", params={"desde": "2027-03-31", "hasta": "2027-03-01"})
    assert r.status_code == 422
