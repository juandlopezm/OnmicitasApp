import os


def _requerida(nombre: str) -> str:
    """Variable sin valor por defecto: las credenciales nunca van en el código."""
    valor = os.environ.get(nombre)
    if not valor:
        raise RuntimeError(f"Falta la variable de entorno {nombre} (ver .env.example)")
    return valor


class Settings:
    DATABASE_URL: str = _requerida("DATABASE_URL")
    PRIVATE_KEY_PATH: str = os.environ.get("PRIVATE_KEY_PATH", "/app/keys/private.pem")
    PUBLIC_KEY_PATH: str = os.environ.get("PUBLIC_KEY_PATH", "/app/keys/public.pem")
    JWT_ALGORITHM: str = "RS256"
    # Segundos de tolerancia entre relojes de servidores al validar exp / iat
    JWT_TOLERANCIA_RELOJ_S: int = int(os.environ.get("JWT_TOLERANCIA_RELOJ_S", "10"))
    JWT_EXPIRE_HOURS: int = int(os.environ.get("JWT_EXPIRE_HOURS", "8"))
    JWT_ISSUER: str = "omnicitas-auth"
    USER_SERVICE_URL: str = os.environ.get("USER_SERVICE_URL", "http://user-service:8002")

settings = Settings()
