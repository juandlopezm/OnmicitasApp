"""
HTTP-level validation of medical-service admin endpoints.

The app is assembled here with the same routers and the same validation handler
as src/app.py, without GraphQL (strawberry is not needed for these endpoints).
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import errores_validacion
from src.config.database import get_db
from src.models.especialidad import Especialidad
from src.models.sede import Sede
from src.routers import availability, doctors, locations, specialties
from src.routers._auth import require_admin
from tests.conftest import LUNES_ISO


@pytest.fixture
def client(db):
    app = FastAPI()
    errores_validacion.registrar(app)
    for r in (doctors, specialties, locations, availability):
        app.include_router(r.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_admin] = lambda: {"sub": "1", "role": "admin"}
    return TestClient(app)


def _detail(r):
    detail = r.json()["detail"]
    assert isinstance(detail, str), "el frontend necesita un texto, no una lista"
    return detail


# ── Especialidades ────────────────────────────────────────────────────────────

def test_crear_especialidad_payload_frontend(client):
    r = client.post("/api/admin/especialidades", json={
        "nombre": "Pediatría", "descripcion": "Niños", "duracion_min": 20, "modalidad": "ambas",
    })
    assert r.status_code == 201, r.text
    assert r.json()["modalidad"] == "ambas"


def test_crear_especialidad_ignora_id_enviado(client, db):
    r = client.post("/api/admin/especialidades", json={"id": 999, "nombre": "Dermatología"})
    assert r.status_code == 201
    assert r.json()["id"] != 999


def test_especialidad_nombre_duplicado_da_409(client):
    client.post("/api/admin/especialidades", json={"nombre": "Cardiología"})
    r = client.post("/api/admin/especialidades", json={"nombre": "Cardiología"})
    assert r.status_code == 409
    assert _detail(r) == "Ya existe una especialidad con ese nombre"


@pytest.mark.parametrize("body,esperado", [
    ({}, "El campo 'nombre' es obligatorio"),
    ({"nombre": ""}, "El campo 'nombre' debe tener al menos 1 caracteres"),
    ({"nombre": "X", "modalidad": "remota"}, "El campo 'modalidad' debe ser uno de:"),
    ({"nombre": "X", "duracion_min": 0}, "El campo 'duracion_min' debe ser mayor o igual a 5"),
])
def test_especialidad_invalida(client, body, esperado):
    r = client.post("/api/admin/especialidades", json=body)
    assert r.status_code == 422
    assert _detail(r).startswith(esperado)


def test_actualizar_especialidad_parcial(client):
    esp = client.post("/api/admin/especialidades", json={"nombre": "Neurología", "descripcion": "x"}).json()
    r = client.put(f"/api/admin/especialidades/{esp['id']}", json={"activa": False})
    assert r.status_code == 200
    assert r.json()["activa"] is False
    assert r.json()["nombre"] == "Neurología"  # lo no enviado no cambia


# ── Sedes ─────────────────────────────────────────────────────────────────────

def test_crear_sede_con_horas_vacias(client):
    r = client.post("/api/admin/sedes", json={
        "nombre": "Sede Sur", "ciudad": "Valledupar", "direccion": "Cra 1",
        "hora_apertura": "", "hora_cierre": "",
    })
    assert r.status_code == 201, r.text
    assert r.json()["hora_apertura"] is None


def test_sede_apertura_despues_del_cierre(client):
    r = client.post("/api/admin/sedes", json={"nombre": "S", "hora_apertura": "18:00", "hora_cierre": "07:00"})
    assert r.status_code == 422
    assert "anterior" in _detail(r)


def test_actualizar_sede_quita_horario(client, db):
    sede = client.post("/api/admin/sedes", json={"nombre": "S", "hora_apertura": "07:00", "hora_cierre": "18:00"}).json()
    r = client.put(f"/api/admin/sedes/{sede['id']}", json={"hora_apertura": None, "hora_cierre": None})
    assert r.status_code == 200
    assert r.json()["hora_apertura"] is None


# ── Médicos y jornadas ────────────────────────────────────────────────────────

def test_crear_medico_y_registro_duplicado(client, medico):
    body = {"nombres": "Luis", "apellidos": "Gómez", "registro_medico": "RM-1",
            "especialidad_id": medico.especialidad_id}
    assert client.post("/api/admin/medicos", json=body).status_code == 201
    r = client.post("/api/admin/medicos", json=body)
    assert r.status_code == 409
    assert _detail(r) == "Ya existe un médico con ese registro médico"


def test_medicos_sin_registro_no_chocan(client, medico):
    body = {"nombres": "A", "apellidos": "B", "registro_medico": "", "especialidad_id": medico.especialidad_id}
    assert client.post("/api/admin/medicos", json=body).status_code == 201
    assert client.post("/api/admin/medicos", json=body).status_code == 201


def test_jornada_payload_frontend(client, medico):
    r = client.post(f"/api/admin/medicos/{medico.id}/jornadas", json={
        "sede_id": medico.sede_id_prueba, "dia_semana": 2, "hora_inicio": "08:00",
        "hora_fin": "12:00", "duracion_cita_min": 20,
    })
    assert r.status_code == 201, r.text


@pytest.mark.parametrize("cambios,esperado", [
    ({"duracion_cita_min": 0}, "El campo 'duracion_cita_min' debe ser mayor o igual a 5"),
    ({"dia_semana": 7}, "El campo 'dia_semana' debe ser menor o igual a 6"),
    ({"hora_inicio": "12:00", "hora_fin": "08:00"}, "La hora de inicio debe ser anterior"),
    ({"hora_inicio": "8 am"}, "El campo 'hora_inicio' debe ser una hora HH:MM"),
    ({"duracion_cita_min": 300, "hora_fin": "09:00"}, "La duración de la cita no puede ser mayor"),
])
def test_jornada_invalida(client, medico, cambios, esperado):
    body = {"sede_id": medico.sede_id_prueba, "dia_semana": 2, "hora_inicio": "08:00",
            "hora_fin": "12:00", "duracion_cita_min": 30, **cambios}
    r = client.post(f"/api/admin/medicos/{medico.id}/jornadas", json=body)
    assert r.status_code == 422
    assert esperado in _detail(r)


# ── Horarios y días no hábiles ────────────────────────────────────────────────

def test_generar_payload_frontend(client, medico):
    r = client.post("/api/admin/horarios/generar",
                    json={"medico_id": medico.id, "desde": LUNES_ISO, "hasta": LUNES_ISO})
    assert r.status_code == 200
    assert r.json()["generados"] == 4


def test_generar_sin_fechas(client, medico):
    r = client.post("/api/admin/horarios/generar", json={"medico_id": medico.id})
    assert r.status_code == 422
    assert "'desde' es obligatorio" in _detail(r) and "'hasta' es obligatorio" in _detail(r)


def test_crear_horario_estado_ocupado_no_permitido(client, medico):
    r = client.post("/api/admin/horarios", json={
        "medico_id": medico.id, "sede_id": medico.sede_id_prueba, "fecha": LUNES_ISO,
        "hora_inicio": "08:00", "hora_fin": "08:30", "estado": "ocupado",
    })
    assert r.status_code == 422
    assert _detail(r).startswith("El campo 'estado' debe ser uno de:")


def test_dia_no_habil(client):
    r = client.post("/api/admin/horarios/dias-no-habiles", json={"fecha": "2026-12-25", "descripcion": "Navidad"})
    assert r.status_code == 201
    r = client.post("/api/admin/horarios/dias-no-habiles", json={"fecha": "25/12/2026"})
    assert r.status_code == 422
    assert _detail(r) == "El campo 'fecha' debe ser una fecha AAAA-MM-DD"


@pytest.mark.parametrize("duracion", ["", None])
def test_jornada_duracion_vacia_usa_30(client, medico, duracion):
    r = client.post(f"/api/admin/medicos/{medico.id}/jornadas", json={
        "sede_id": medico.sede_id_prueba, "dia_semana": 3, "hora_inicio": "08:00",
        "hora_fin": "12:00", "duracion_cita_min": duracion,
    })
    assert r.status_code == 201, r.text
    assert r.json()["duracion_cita_min"] == 30


# ── Paginación de horarios (compatible) ───────────────────────────────────────

def test_horarios_admin_paginados(client, medico):
    client.post("/api/admin/horarios/generar", json={"medico_id": medico.id, "desde": LUNES_ISO, "hasta": LUNES_ISO})
    todos = client.get("/api/admin/horarios", params={"medico_id": medico.id})
    assert len(todos.json()) == 4 and todos.headers["X-Total-Count"] == "4"  # sin parámetros: todo

    p2 = client.get("/api/admin/horarios", params={"medico_id": medico.id, "pagina": 2, "limite": 3})
    assert [h["hora_inicio"] for h in p2.json()] == ["09:30:00"]
    assert p2.headers["X-Total-Count"] == "4"
