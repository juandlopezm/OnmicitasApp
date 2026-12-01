import os


def _requerida(nombre: str) -> str:
    """Variable sin valor por defecto: las credenciales nunca van en el código."""
    valor = os.environ.get(nombre)
    if not valor:
        raise RuntimeError(f"Falta la variable de entorno {nombre} (ver .env.example)")
    return valor


class Settings:
    DATABASE_URL: str = _requerida("DATABASE_URL")
    PUBLIC_KEY_PATH: str = os.environ.get("PUBLIC_KEY_PATH", "/app/keys/public.pem")
    JWT_ALGORITHM: str = "RS256"
    # Zona horaria de negocio (edades y fechas del dashboard), igual que los demás servicios
    TIMEZONE: str = os.environ.get("TIMEZONE", "America/Bogota")


settings = Settings()
