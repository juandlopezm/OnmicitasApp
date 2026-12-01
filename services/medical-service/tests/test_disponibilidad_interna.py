"""GET /internal/disponibilidad: horarios libres por especialidad para la lista de espera (ADR-0002)."""

from datetime import date, time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import errores_validacion
from src.config.database import get_db
from src.models.especialidad import Especialidad
from src.models.horario import Horario
from src.models.medico import Medico
from src.routers import internal


def _horario(db, medico_id, sede_id, fecha, hora, estado="disponible"):
    inicio = time.fromisoformat(hora)
    db.add(Horario(medico_id=medico_id, sede_id=sede_id, fecha=date.fromisoformat(fecha),
                   hora_inicio=inicio, hora_fin=inicio, estado=estado))


@pytest.fixture
def api(db, medico):
    sede = medico.sede_id_prueba
    otra_esp = Especialidad(nombre="Pediatría")
    db.add(otra_esp)
    db.flush()
    inactivo = Medico(nombres="Luis", apellidos="Gómez", especialidad_id=medico.especialidad_id,
                      especialidad_nombre="Medicina General", activo=False)
    pediatra = Medico(nombres="Eva", apellidos="Ríos", especialidad_id=otra_esp.id,
                      especialidad_nombre="Pediatría", activo=True)
    db.add_all([inactivo, pediatra])
    db.flush()
    _horario(db, medico.id, sede, "2027-03-20", "09:00")              # antes del momento: no
    _horario(db, medico.id, sede, "2027-03-20", "14:00")              # sí
    _horario(db, medico.id, sede, "2027-03-21", "08:00")              # sí
    _horario(db, medico.id, sede, "2027-03-21", "08:30", "ocupado")   # ocupado: no
    _horario(db, medico.id, sede, "2027-03-21", "09:00", "bloqueado") # bloqueado: no
    _horario(db, medico.id, sede + 1, "2027-03-22", "08:00")          # otra sede: sí (si no se filtra)
    _horario(db, medico.id, sede, "2027-04-30", "08:00")              # fuera del rango: no
    _horario(db, inactivo.id, sede, "2027-03-21", "10:00")            # médico inactivo: no
    _horario(db, pediatra.id, sede, "2027-03-21", "10:00")            # otra especialidad: no
    db.commit()

    app = FastAPI()
    errores_validacion.registrar(app)
    app.include_router(internal.router)
    app.dependency_overrides[get_db] = lambda: db
    cliente = TestClient(app)
    cliente.medico = medico
    return cliente


def _consultar(api, **extra):
    params = {"especialidad_id": api.medico.especialidad_id, "desde": "2027-03-20", "hasta": "2027-03-31",
              "desde_momento": "2027-03-20T12:00:00", **extra}
    r = api.get("/internal/disponibilidad", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_solo_libres_de_medicos_activos_desde_el_momento(api):
    horarios = _consultar(api)
    assert [(h["fecha"], h["hora_inicio"][:5]) for h in horarios] == [
        ("2027-03-20", "14:00"), ("2027-03-21", "08:00"), ("2027-03-22", "08:00"),
    ]
    assert horarios[0]["medico_nombre"] == "Ana Pérez"
    assert horarios[0]["especialidad_nombre"] == "Medicina General"


def test_filtros_de_sede_y_medico(api):
    sede = api.medico.sede_id_prueba
    assert len(_consultar(api, sede_id=sede)) == 2
    assert len(_consultar(api, medico_id=api.medico.id)) == 3
    assert _consultar(api, medico_id=9999) == []


def test_momento_con_zona_se_interpreta_como_hora_local(api):
    # La hora es local de negocio: la zona que traiga el parámetro se ignora
    assert len(_consultar(api, desde_momento="2027-03-20T12:00:00-05:00")) == 3


def test_rango_y_momento_son_obligatorios(api):
    r = api.get("/internal/disponibilidad", params={"especialidad_id": 1})
    assert r.status_code == 422 and "desde" in r.json()["detail"]
