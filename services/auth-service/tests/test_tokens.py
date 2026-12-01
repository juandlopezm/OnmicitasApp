"""
Verificación de tokens (PyJWT): además del caso válido, los ataques que motivaron
dejar python-jose — alg "none" y confusión de algoritmo (HS256 firmado con la
llave pública RS256) — y que el router responda 401 con el detalle correcto.
"""

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from src.config.settings import settings
from src.routers.user_admin import require_admin
from src.services import token_service
from src.services.token_service import TokenInvalido, verify_token


def _pem_privada(llave):
    return llave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                               serialization.NoEncryption())


@pytest.fixture
def llaves(tmp_path, monkeypatch):
    """Par RS256 temporal; devuelve (pem privada, pem pública)."""
    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    publica = privada.public_key().public_bytes(serialization.Encoding.PEM,
                                                serialization.PublicFormat.SubjectPublicKeyInfo)
    (tmp_path / "private.pem").write_bytes(_pem_privada(privada))
    (tmp_path / "public.pem").write_bytes(publica)
    monkeypatch.setattr(settings, "PUBLIC_KEY_PATH", str(tmp_path / "public.pem"))
    if hasattr(settings, "PRIVATE_KEY_PATH"):
        monkeypatch.setattr(settings, "PRIVATE_KEY_PATH", str(tmp_path / "private.pem"))
    return _pem_privada(privada), publica


def _claims(**cambios):
    ahora = datetime.now(timezone.utc)
    base = {"sub": "7", "role": "admin", "iat": ahora, "exp": ahora + timedelta(hours=1)}
    return {**base, **cambios}


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _token_a_mano(cabecera: dict, claims: dict, firma: bytes = b"") -> str:
    """Arma un JWT sin librería, para probar tokens que PyJWT se niega a emitir."""
    claims = {k: int(v.timestamp()) if isinstance(v, datetime) else v for k, v in claims.items()}
    parte = f"{_b64(json.dumps(cabecera).encode())}.{_b64(json.dumps(claims).encode())}"
    return f"{parte}.{_b64(firma)}" if firma else f"{parte}."


def test_token_valido(llaves):
    privada, _ = llaves
    claims = verify_token(jwt.encode(_claims(), privada, algorithm="RS256"))
    assert claims["sub"] == "7" and claims["role"] == "admin"


def test_token_vencido(llaves):
    privada, _ = llaves
    pasado = datetime.now(timezone.utc) - timedelta(hours=2)
    with pytest.raises(TokenInvalido) as exc:
        verify_token(jwt.encode(_claims(iat=pasado, exp=pasado + timedelta(minutes=5)), privada, algorithm="RS256"))
    assert exc.value.expirado and exc.value.detalle == "Token expirado"


def test_tolerancia_de_reloj(llaves, monkeypatch):
    """Un iat unos segundos en el futuro (relojes desfasados) se acepta dentro de la tolerancia."""
    privada, _ = llaves
    futuro = datetime.now(timezone.utc) + timedelta(seconds=5)
    token = jwt.encode(_claims(iat=futuro), privada, algorithm="RS256")
    assert verify_token(token)["sub"] == "7"
    monkeypatch.setattr(settings, "JWT_TOLERANCIA_RELOJ_S", 0)
    with pytest.raises(TokenInvalido):
        verify_token(token)


def test_firmado_con_otra_llave(llaves):
    ajena = _pem_privada(rsa.generate_private_key(public_exponent=65537, key_size=2048))
    with pytest.raises(TokenInvalido) as exc:
        verify_token(jwt.encode(_claims(), ajena, algorithm="RS256"))
    assert not exc.value.expirado and exc.value.detalle == "Token inválido"


def test_rechaza_alg_none(llaves):
    with pytest.raises(TokenInvalido):
        verify_token(_token_a_mano({"alg": "none", "typ": "JWT"}, _claims()))


def test_rechaza_confusion_de_algoritmo(llaves):
    """HS256 usando como secreto la llave PÚBLICA (que cualquiera conoce): CVE-2024-33663."""
    _, publica = llaves
    sin_firma = _token_a_mano({"alg": "HS256", "typ": "JWT"}, _claims())[:-1]
    firma = hmac.new(publica, sin_firma.encode(), hashlib.sha256).digest()
    with pytest.raises(TokenInvalido):
        verify_token(f"{sin_firma}.{_b64(firma)}")


@pytest.mark.parametrize("falta", ["exp", "iat", "sub"])
def test_exige_claims_basicos(llaves, falta):
    privada, _ = llaves
    claims = _claims()
    del claims[falta]
    with pytest.raises(TokenInvalido):
        verify_token(jwt.encode(claims, privada, algorithm="RS256"))


@pytest.mark.parametrize("basura", ["", "abc", "a.b.c", "Bearer x.y.z"])
def test_token_malformado(llaves, basura):
    with pytest.raises(TokenInvalido):
        verify_token(basura)


def test_el_router_responde_401_con_el_detalle(llaves):
    privada, _ = llaves
    pasado = datetime.now(timezone.utc) - timedelta(hours=2)
    vencido = jwt.encode(_claims(iat=pasado, exp=pasado + timedelta(minutes=5)), privada, algorithm="RS256")
    with pytest.raises(HTTPException) as exc:
        require_admin(HTTPAuthorizationCredentials(scheme="Bearer", credentials=vencido))
    assert exc.value.status_code == 401 and exc.value.detail == "Token expirado"
    valido = jwt.encode(_claims(), privada, algorithm="RS256")
    assert require_admin(HTTPAuthorizationCredentials(scheme="Bearer", credentials=valido))["sub"] == "7"


def test_emite_y_verifica(llaves):
    """auth-service emite con PyJWT; los demás servicios verifican con la misma lógica."""
    token = token_service.create_token(subject=7, role="afiliado", user_id=7)
    claims = verify_token(token)
    assert claims["sub"] == "7" and claims["role"] == "afiliado" and claims["iss"] == settings.JWT_ISSUER
    assert jwt.get_unverified_header(token)["alg"] == "RS256" and claims["jti"]
