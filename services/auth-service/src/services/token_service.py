"""
TokenService — RS256 JWT emission and verification.
Single Responsibility: only handles token lifecycle.
Dependency Inversion: depends on key paths from settings, not hardcoded values.

Aísla la librería JWT (PyJWT): el resto del código solo conoce create_token,
verify_token y TokenInvalido, así un cambio de librería no toca los routers.
"""

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt

from src.config.settings import settings


class TokenInvalido(Exception):
    """El token no sirve: vencido, mal firmado, con otro algoritmo o malformado.

    Es la única excepción que ven los routers: no dependen de la librería JWT.
    """

    def __init__(self, expirado: bool = False):
        self.expirado = expirado
        self.detalle = "Token expirado" if expirado else "Token inválido"
        super().__init__(self.detalle)


def _decodificar(token: str, llave_publica: str) -> dict:
    """Solo acepta JWT_ALGORITHM (RS256): un token con alg "none", o HS256 firmado
    con la llave pública (confusión de algoritmo), se rechaza. Exige exp, iat y sub;
    la tolerancia de reloj cubre servidores con la hora levemente desfasada."""
    try:
        return jwt.decode(
            token,
            llave_publica,
            algorithms=[settings.JWT_ALGORITHM],
            leeway=settings.JWT_TOLERANCIA_RELOJ_S,
            options={"require": ["exp", "iat", "sub"], "verify_aud": False},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenInvalido(expirado=True) from exc
    except jwt.PyJWTError as exc:
        raise TokenInvalido() from exc


def _load_key(path: str) -> str:
    return Path(path).read_text()


def create_token(subject: str, role: str, **extra_claims) -> str:
    private_key = _load_key(settings.PRIVATE_KEY_PATH)
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject),
        "iss": settings.JWT_ISSUER,
        "iat": now,
        "exp": now + timedelta(hours=settings.JWT_EXPIRE_HOURS),
        "jti": str(uuid.uuid4()),  # JWT ID único — usado para revocación
        "role": role,
        **extra_claims,
    }
    return jwt.encode(payload, private_key, algorithm=settings.JWT_ALGORITHM)


def verify_token(token: str) -> dict:
    """Devuelve los claims del token; lanza TokenInvalido si no sirve."""
    return _decodificar(token, _load_key(settings.PUBLIC_KEY_PATH))
