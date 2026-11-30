"""HTTP-level validation of auth-service: Spanish string 'detail' on 422."""

import pytest


def _detail(r):
    detail = r.json()["detail"]
    assert isinstance(detail, str), "el frontend necesita un texto, no una lista"
    return detail


def test_desactivar_credencial(client):
    r = client.put("/api/admin/users/1", json={"activo": False})
    assert r.status_code == 200
    assert r.json()["activo"] is False
    assert r.json()["correo"] == "uno@example.com"  # lo no enviado no cambia


@pytest.mark.parametrize("body,esperado", [
    ({"activo": "tal vez"}, "El campo 'activo' debe ser verdadero o falso"),
    ({"correo": "no-es-correo"}, "El campo 'correo'"),
])
def test_actualizar_credencial_invalida(client, body, esperado):
    r = client.put("/api/admin/users/1", json=body)
    assert r.status_code == 422
    assert _detail(r).startswith(esperado)


def test_correo_duplicado_da_409(client):
    r = client.put("/api/admin/users/1", json={"correo": "dos@example.com"})
    assert r.status_code == 409
    assert _detail(r) == "El correo ya está registrado"


def test_login_sin_campos_da_mensaje_en_espanol(client):
    # LoginRequest ya era Pydantic, pero su 422 llegaba como lista en inglés
    r = client.post("/api/auth/login", json={"tipo_documento": "CC"})
    assert r.status_code == 422
    assert "'numero_documento' es obligatorio" in _detail(r)
    assert "'password' es obligatorio" in _detail(r)
