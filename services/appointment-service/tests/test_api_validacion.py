"""HTTP-level validation: Pydantic bodies + Spanish, string 'detail' on 422."""

import pytest
from fastapi.testclient import TestClient

from src.app import app
from src.config.database import get_db
from src.routers import admin_citas, management, scheduling
from tests.conftest import COTIZANTE_ID, ESPECIALIDAD_ID


@pytest.fixture
def client(db, medical, users, eventos):
    afiliado = lambda: {"sub": str(COTIZANTE_ID), "role": "afiliado"}  # noqa: E731
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[scheduling.require_afiliado] = afiliado
    app.dependency_overrides[management.require_afiliado] = afiliado
    app.dependency_overrides[admin_citas.require_admin] = lambda: {"sub": "1", "role": "admin"}
    yield TestClient(app)
    app.dependency_overrides.clear()


# Payload tal como lo envía el frontend (citasService.crearCita)
PAYLOAD_FRONTEND = {
    "horario_id": 100,
    "especialidad_id": ESPECIALIDAD_ID,
    "sede_id": 7,
    "medico_nombre": "Ana Pérez",
    "especialidad_nombre": "Medicina General",
    "sede_nombre": "Sede Norte",
}


def test_payload_del_frontend_se_acepta(client):
    r = client.post("/api/citas", json=PAYLOAD_FRONTEND)
    assert r.status_code == 201, r.text
    assert r.json()["canal"] == "web"


@pytest.mark.parametrize("body,esperado", [
    ({}, "El campo 'horario_id' es obligatorio"),
    ({"horario_id": "abc"}, "El campo 'horario_id' debe ser un número entero"),
    ({"horario_id": 0}, "El campo 'horario_id' debe ser mayor que 0"),
    ({"horario_id": True}, "El campo 'horario_id': debe ser un número entero"),
    ({"horario_id": 100, "notas": "x" * 501}, "El campo 'notas' no puede tener más de 500 caracteres"),
    ({"horario_id": 100, "canal": "fax"}, "El campo 'canal' debe ser uno de:"),
])
def test_errores_de_validacion_en_espanol(client, body, esperado):
    r = client.post("/api/citas", json=body)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert isinstance(detail, str), "el frontend necesita un texto, no una lista"
    assert detail.startswith(esperado), detail


def test_body_que_no_es_objeto(client):
    r = client.post("/api/citas", json=[1, 2])
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], str)


def test_varios_errores_se_unen(client):
    r = client.post("/api/admin/citas", json={"horario_id": "x"})
    detail = r.json()["detail"]
    assert "afiliado_id" in detail and "horario_id" in detail


def test_horario_id_como_texto_numerico_se_acepta(client):
    # Compatibilidad: antes se aceptaba "100"
    r = client.post("/api/citas", json={"horario_id": "100"})
    assert r.status_code == 201, r.text


def test_reagendar_requiere_horario(client):
    cita = client.post("/api/citas", json=PAYLOAD_FRONTEND).json()
    r = client.put(f"/api/citas/{cita['id']}/reagendar", json={"nueva_sede_id": 7})
    assert r.status_code == 422
    assert r.json()["detail"] == "El campo 'horario_id' es obligatorio"

    r = client.put(f"/api/citas/{cita['id']}/reagendar", json={"horario_id": 101, "nueva_sede_id": 7})
    assert r.status_code == 200, r.text


def test_admin_crear_y_cambiar_estado(client):
    r = client.post("/api/admin/citas", json={**PAYLOAD_FRONTEND, "afiliado_id": COTIZANTE_ID, "notas": "control"})
    assert r.status_code == 201, r.text
    cita_id = r.json()["id"]

    r = client.put(f"/api/admin/citas/{cita_id}/estado", json={"estado": "borrada"})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("El campo 'estado' debe ser uno de:")

    r = client.put(f"/api/admin/citas/{cita_id}/estado", json={"estado": "confirmada"})
    assert r.status_code == 200
    assert r.json()["estado"] == "confirmada"


def test_query_param_invalido_tambien_en_espanol(client):
    r = client.get("/api/admin/citas", params={"medico_id": "x"})
    assert r.status_code == 422
    assert r.json()["detail"] == "El campo 'medico_id' debe ser un número entero"


def test_fecha_invalida_en_filtro_da_422_no_500(client):
    r = client.get("/api/admin/citas", params={"desde": "2026-13-45"})
    assert r.status_code == 422
    assert r.json()["detail"] == "El campo 'desde' debe ser una fecha AAAA-MM-DD"
    assert client.get("/api/admin/citas", params={"desde": "2026-01-01"}).status_code == 200


def test_reagendar_a_horario_cercano_da_422_con_mensaje(client, medical, monkeypatch):
    # El frontend muestra "detail" tal cual en el modal de reagendar
    from datetime import date, datetime, timedelta
    from src.services import scheduling_service
    cita = client.post("/api/citas", json=PAYLOAD_FRONTEND).json()   # FECHA_FUTURA (5 días adelante)
    medical.horarios[101]["fecha"] = (date.today() + timedelta(days=1)).isoformat()
    manana_101 = datetime.combine(date.today() + timedelta(days=1), datetime.min.time(),
                                  tzinfo=scheduling_service.ZONA_HORARIA).replace(hour=8, minute=30)
    monkeypatch.setattr(scheduling_service, "ahora", lambda: manana_101 - timedelta(hours=12))
    r = client.put(f"/api/citas/{cita['id']}/reagendar", json={"horario_id": 101})
    assert r.status_code == 422
    assert r.json()["detail"] == "El nuevo horario debe ser con al menos 24 horas de anticipación"
