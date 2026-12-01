"""HTTP-level validation of user-service: Pydantic bodies + Spanish string 'detail'."""

from datetime import timedelta

import pytest

from src.models.afiliado import Afiliado
from src.services.estadisticas_service import hoy_local
from tests.conftest import COTIZANTE_ID


def _detail(r):
    detail = r.json()["detail"]
    assert isinstance(detail, str), "el frontend necesita un texto, no una lista"
    return detail


# Payload como lo arma afiliadosService.crearAfiliado
NUEVO = {
    "tipo_documento": "CC", "numero_documento": "555000111", "nombres": "Ana", "apellidos": "Díaz",
    "genero": "F", "fecha_nacimiento": "1990-05-01", "telefono": "3000000000",
    "correo": "ana@example.com", "departamento": "Cesar", "ciudad": "Valledupar",
    "ips_medica": "IPS Norte", "tipo": "cotizante", "estado": "activo",
}


def test_crear_afiliado_payload_frontend(client):
    r = client.post("/api/admin/afiliados", json=NUEVO)
    assert r.status_code == 201, r.text
    assert r.json()["genero"] == "F"


def test_crear_afiliado_campos_vacios_del_formulario(client):
    r = client.post("/api/admin/afiliados", json={**NUEVO, "fecha_nacimiento": "", "genero": "", "telefono": ""})
    assert r.status_code == 201, r.text
    assert r.json()["fecha_nacimiento"] is None


def test_crear_beneficiario(client):
    r = client.post("/api/admin/afiliados", json={
        **NUEVO, "numero_documento": "777", "tipo": "beneficiario", "cotizante_id": COTIZANTE_ID,
    })
    assert r.status_code == 201, r.text
    assert r.json()["cotizante_id"] == COTIZANTE_ID


@pytest.mark.parametrize("cambios,esperado", [
    ({"tipo_documento": "XX"}, "El campo 'tipo_documento' debe ser uno de:"),
    ({"nombres": ""}, "El campo 'nombres' debe tener al menos 1 caracteres"),
    ({"fecha_nacimiento": "01/05/1990"}, "El campo 'fecha_nacimiento' debe ser una fecha AAAA-MM-DD"),
    ({"genero": "X"}, "El campo 'genero' debe ser uno de:"),
    ({"telefono": "1" * 21}, "El campo 'telefono' no puede tener más de 20 caracteres"),
    ({"estado": "borrado"}, "El campo 'estado' debe ser uno de:"),
])
def test_crear_afiliado_invalido(client, cambios, esperado):
    r = client.post("/api/admin/afiliados", json={**NUEVO, **cambios})
    assert r.status_code == 422
    assert _detail(r).startswith(esperado), _detail(r)


# ── Fecha de nacimiento ───────────────────────────────────────────────────────

FECHA_FUTURA = "El campo 'fecha_nacimiento': no puede ser una fecha futura"


def _manana() -> str:
    return str(hoy_local() + timedelta(days=1))


def test_crear_con_fecha_nacimiento_futura(client):
    r = client.post("/api/admin/afiliados", json={**NUEVO, "fecha_nacimiento": _manana()})
    assert r.status_code == 422
    assert _detail(r) == FECHA_FUTURA


def test_crear_con_fecha_nacimiento_hoy(client):
    r = client.post("/api/admin/afiliados", json={**NUEVO, "fecha_nacimiento": str(hoy_local())})
    assert r.status_code == 201, r.text


@pytest.mark.parametrize("url", [f"/api/admin/afiliados/{COTIZANTE_ID}", "/api/users/me"])
def test_actualizar_con_fecha_nacimiento_futura(client, url):
    r = client.put(url, json={"fecha_nacimiento": _manana()})
    assert r.status_code == 422
    assert _detail(r) == FECHA_FUTURA


def test_mismo_numero_con_otro_tipo_da_409_no_500(client):
    r = client.post("/api/admin/afiliados", json={**NUEVO, "tipo_documento": "TI", "numero_documento": "1234567890"})
    assert r.status_code == 409
    assert "número de documento" in _detail(r)


def test_admin_actualiza_estado_parcial(client, db):
    r = client.put(f"/api/admin/afiliados/{COTIZANTE_ID}", json={"estado": "suspendido"})
    assert r.status_code == 200
    assert r.json()["estado"] == "suspendido"
    assert r.json()["nombres"] == "Carlos"  # lo no enviado no cambia


def test_admin_nombres_null_no_borra(client):
    r = client.put(f"/api/admin/afiliados/{COTIZANTE_ID}", json={"nombres": None})
    assert r.status_code == 200
    assert r.json()["nombres"] == "Carlos"


def test_afiliado_no_puede_cambiar_su_estado(client, db):
    db.get(Afiliado, COTIZANTE_ID).estado = "suspendido"
    db.commit()
    r = client.put("/api/users/me", json={"estado": "activo", "telefono": "3111111111"})
    assert r.status_code == 200
    assert r.json()["estado"] == "suspendido"  # "estado" se ignora en el perfil propio
    assert r.json()["telefono"] == "3111111111"


def test_perfil_payload_frontend_con_nulls(client):
    # PerfilPage envía null en los campos vacíos
    r = client.put("/api/users/me", json={
        "nombres": "Carlos", "apellidos": "Ruiz", "genero": "M", "fecha_nacimiento": None,
        "telefono": None, "departamento": None, "ciudad": None, "ips_medica": None,
    })
    assert r.status_code == 200, r.text


# ── Borrado ───────────────────────────────────────────────────────────────────

def test_no_se_borra_cotizante_con_beneficiarios(client, db):
    client.post("/api/admin/afiliados", json={
        **NUEVO, "numero_documento": "888", "tipo": "beneficiario", "cotizante_id": COTIZANTE_ID,
    })
    r = client.delete(f"/api/admin/afiliados/{COTIZANTE_ID}")
    assert r.status_code == 409 and "beneficiarios" in _detail(r)
    assert db.get(Afiliado, COTIZANTE_ID) is not None


def test_afiliado_sin_beneficiarios_se_borra(client):
    nuevo = client.post("/api/admin/afiliados", json=NUEVO).json()
    assert client.delete(f"/api/admin/afiliados/{nuevo['id']}").status_code == 200
