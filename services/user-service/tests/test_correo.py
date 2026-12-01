"""Correo de contacto del afiliado: se guarda, se normaliza y llega al endpoint interno."""

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

from src.config.database import agregar_columnas_nuevas
from tests.conftest import COTIZANTE_ID
from tests.test_api_validacion import NUEVO, _detail


def test_crear_guarda_el_correo(client):
    # Antes se descartaba: la lista de afiliados lo mostraba siempre vacío
    r = client.post("/api/admin/afiliados", json=NUEVO)
    assert r.status_code == 201, r.text
    assert r.json()["correo"] == "ana@example.com"
    assert client.get(f"/api/admin/afiliados/{r.json()['id']}").json()["correo"] == "ana@example.com"


def test_correo_se_normaliza(client):
    r = client.post("/api/admin/afiliados", json={**NUEVO, "correo": "  Ana.Diaz@Example.COM "})
    assert r.status_code == 201, r.text
    assert r.json()["correo"] == "ana.diaz@example.com"


def test_correo_vacio_es_sin_correo(client):
    r = client.post("/api/admin/afiliados", json={**NUEVO, "correo": ""})
    assert r.status_code == 201, r.text
    assert r.json()["correo"] is None


@pytest.mark.parametrize("correo", ["ana", "ana@", "ana@example", "a b@example.com", "x" * 115 + "@a.com"])
def test_correo_invalido_da_422(client, correo):
    r = client.post("/api/admin/afiliados", json={**NUEVO, "correo": correo})
    assert r.status_code == 422
    assert _detail(r) == "El campo 'correo': debe ser un correo electrónico válido"


def test_correo_puede_repetirse(client):
    # Un beneficiario puede usar el correo de su cotizante
    client.post("/api/admin/afiliados", json=NUEVO)
    r = client.post("/api/admin/afiliados", json={
        **NUEVO, "numero_documento": "999", "tipo": "beneficiario", "cotizante_id": COTIZANTE_ID,
    })
    assert r.status_code == 201, r.text


def test_admin_actualiza_y_borra_el_correo(client):
    r = client.put(f"/api/admin/afiliados/{COTIZANTE_ID}", json={"correo": "carlos@example.com"})
    assert r.status_code == 200 and r.json()["correo"] == "carlos@example.com"
    r = client.put(f"/api/admin/afiliados/{COTIZANTE_ID}", json={"correo": ""})
    assert r.status_code == 200 and r.json()["correo"] is None


def test_afiliado_actualiza_su_correo(client):
    r = client.put("/api/users/me", json={"correo": "Carlos@Example.com"})
    assert r.status_code == 200, r.text
    assert r.json()["correo"] == "carlos@example.com"


def test_endpoint_interno_entrega_el_correo(client):
    # notification-service lo consultará aquí para enviar los correos
    client.put(f"/api/admin/afiliados/{COTIZANTE_ID}", json={"correo": "carlos@example.com"})
    r = client.get(f"/internal/users/{COTIZANTE_ID}")
    assert r.status_code == 200 and r.json()["correo"] == "carlos@example.com"


def test_columna_se_agrega_en_bases_existentes():
    # Tabla creada por una versión anterior, sin la columna correo
    engine = create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE afiliados (id INTEGER PRIMARY KEY, nombres VARCHAR(100))"))
        conn.execute(text("INSERT INTO afiliados (id, nombres) VALUES (1, 'Carlos')"))

    assert agregar_columnas_nuevas(engine) == ["afiliados.correo"]
    assert "correo" in {c["name"] for c in inspect(engine).get_columns("afiliados")}
    assert agregar_columnas_nuevas(engine) == []  # idempotente
    with engine.connect() as conn:
        assert conn.execute(text("SELECT nombres, correo FROM afiliados")).one() == ("Carlos", None)
