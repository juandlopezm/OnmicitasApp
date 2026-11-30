"""/api/internal/auth/validate (called by Kong): returns exp so Kong never caches past expiry."""

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from src.config.settings import settings
from src.services import token_service


@pytest.fixture
def llaves(tmp_path, monkeypatch):
    """Par RS256 temporal: la prueba no depende de la llave privada local (fuera de git)."""
    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ruta_priv, ruta_pub = tmp_path / "private.pem", tmp_path / "public.pem"
    ruta_priv.write_bytes(privada.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    ruta_pub.write_bytes(privada.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setattr(settings, "PRIVATE_KEY_PATH", str(ruta_priv))
    monkeypatch.setattr(settings, "PUBLIC_KEY_PATH", str(ruta_pub))


def test_validate_devuelve_exp(client, llaves):
    token = token_service.create_token(subject=7, role="afiliado")
    r = client.get("/api/internal/auth/validate", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    datos = r.json()
    assert datos["sub"] == "7" and datos["role"] == "afiliado"
    assert isinstance(datos["exp"], int) and datos["exp"] > 0


def test_validate_token_revocado(client, llaves):
    token = token_service.create_token(subject=7, role="afiliado")
    cabecera = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/auth/logout", headers=cabecera).status_code == 200
    r = client.get("/api/internal/auth/validate", headers=cabecera)
    assert r.status_code == 401 and r.json()["detail"] == "Token revocado"
