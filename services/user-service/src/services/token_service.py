"""
token_service — verificación de JWT RS256 (este servicio no emite tokens).

Aísla la librería JWT (PyJWT): el resto del código solo conoce verify_token y
TokenInvalido, así un cambio de librería no toca los routers.
"""

import jwt

from src.config.settings import settings

_key_cache: dict[str, str] = {}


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
    if path not in _key_cache:
        with open(path, "r") as f:
            _key_cache[path] = f.read()
    return _key_cache[path]


def verify_token(token: str) -> dict:
    """Devuelve los claims del token; lanza TokenInvalido si no sirve."""
    return _decodificar(token, _load_key(settings.PUBLIC_KEY_PATH))
