import os


def _requerida(nombre: str) -> str:
    """Variable sin valor por defecto: las credenciales nunca van en el código."""
    valor = os.environ.get(nombre)
    if not valor:
        raise RuntimeError(f"Falta la variable de entorno {nombre} (ver .env.example)")
    return valor


def _numero(nombre: str, defecto: float, minimo: float = 0) -> float:
    """Parámetro numérico de negocio. Un valor inválido detiene el arranque con un mensaje claro."""
    crudo = os.environ.get(nombre, "")
    if crudo.strip() == "":
        return defecto
    try:
        valor = float(crudo)
    except ValueError:
        raise RuntimeError(f"{nombre} debe ser un número (valor actual: {crudo!r})") from None
    if valor < minimo:
        raise RuntimeError(f"{nombre} debe ser mayor o igual a {minimo:g} (valor actual: {crudo!r})")
    return valor


class Settings:
    DATABASE_URL: str = _requerida("DATABASE_URL")
    PUBLIC_KEY_PATH: str = os.environ.get("PUBLIC_KEY_PATH", "/app/keys/public.pem")
    JWT_ALGORITHM: str = "RS256"
    # Segundos de tolerancia entre relojes de servidores al validar exp / iat
    JWT_TOLERANCIA_RELOJ_S: int = int(os.environ.get("JWT_TOLERANCIA_RELOJ_S", "10"))
    # Zona horaria de negocio: fechas y horas de horarios/citas son hora local.
    TIMEZONE: str = os.environ.get("TIMEZONE", "America/Bogota")
    # Anticipación mínima de una cita. Es la MISMA variable que lee appointment-service
    # (docker-compose la pasa a ambos desde .env): aquí decide qué horarios se ofrecen.
    CITAS_ANTICIPACION_HORAS: float = _numero("CITAS_ANTICIPACION_HORAS", 24)


settings = Settings()
