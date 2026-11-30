"""GET /api/admin/citas: optional pagination, text search and X-Total-Count."""

from datetime import date, time, timedelta

import pytest

from src.models.cita import Cita
from tests.test_api_validacion import client  # noqa: F401  (fixture)


@pytest.fixture
def citas(db):
    base = date.today() + timedelta(days=5)
    pacientes = ["Carlos Ruiz", "Sofía Ruiz", "Marta Díaz", "Pablo 100% Díaz"]
    for i in range(25):
        db.add(Cita(
            # afiliado distinto por cita: el índice único impide 2 activas de la misma especialidad
            afiliado_id=100 + i, medico_id=10, especialidad_id=5, sede_id=7, horario_id=1000 + i,
            paciente_nombre=pacientes[i % 4], medico_nombre="Ana Pérez",
            especialidad_nombre="Medicina General" if i % 2 else "Odontología",
            sede_nombre="Sede Norte", fecha=base + timedelta(days=i),
            hora_inicio=time(8, 0), hora_fin=time(8, 30),
            estado="cancelada" if i % 5 == 0 else "programada",
        ))
    db.commit()


def test_sin_parametros_devuelve_todo_como_antes(client, citas):
    r = client.get("/api/admin/citas")
    assert r.status_code == 200
    assert len(r.json()) == 25
    assert r.headers["X-Total-Count"] == "25"


def test_paginas(client, citas):
    p1 = client.get("/api/admin/citas", params={"pagina": 1, "limite": 10})
    p3 = client.get("/api/admin/citas", params={"pagina": 3, "limite": 10})
    assert len(p1.json()) == 10 and len(p3.json()) == 5
    assert p1.headers["X-Total-Count"] == p3.headers["X-Total-Count"] == "25"
    ids = {c["id"] for c in p1.json()} | {c["id"] for c in p3.json()}
    assert len(ids) == 15  # sin repetidos entre páginas


def test_solo_pagina_usa_limite_por_defecto(client, citas):
    assert len(client.get("/api/admin/citas", params={"pagina": 1}).json()) == 20


def test_busqueda_y_filtro_cuentan_en_el_total(client, citas):
    r = client.get("/api/admin/citas", params={"q": "ruiz odonto", "estado": "programada", "limite": 50})
    datos = r.json()
    assert datos and all("Ruiz" in c["paciente_nombre"] for c in datos)
    assert all(c["especialidad_nombre"] == "Odontología" and c["estado"] == "programada" for c in datos)
    assert r.headers["X-Total-Count"] == str(len(datos))


def test_busqueda_trata_comodines_como_texto(client, citas):
    datos = client.get("/api/admin/citas", params={"q": "100%"}).json()
    assert datos and all("100%" in c["paciente_nombre"] for c in datos)
    assert client.get("/api/admin/citas", params={"q": "_"}).json() == []


@pytest.mark.parametrize("params", [{"pagina": 0}, {"limite": 0}, {"limite": 201}])
def test_parametros_fuera_de_rango(client, params):
    r = client.get("/api/admin/citas", params=params)
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], str)
