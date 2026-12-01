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
    # Zona horaria de negocio: fechas y horas de horarios/citas son hora local.
    TIMEZONE: str = os.environ.get("TIMEZONE", "America/Bogota")
    MEDICAL_SERVICE_URL: str = os.environ.get("MEDICAL_SERVICE_URL", "http://medical-service:8004")
    USER_SERVICE_URL: str = os.environ.get("USER_SERVICE_URL", "http://user-service:8002")
    # Sin credenciales por defecto; vacío = no se publican eventos (se registra un aviso)
    RABBITMQ_URL: str = os.environ.get("RABBITMQ_URL", "")
    # Cada cuántos segundos se publican los eventos pendientes del outbox
    OUTBOX_INTERVALO_S: float = float(os.environ.get("OUTBOX_INTERVALO_S", "2"))
    # Recordatorios: cuántas horas antes de la cita se avisa y cada cuánto se revisa
    RECORDATORIO_HORAS_ANTES: float = _numero("RECORDATORIO_HORAS_ANTES", 24)
    RECORDATORIO_INTERVALO_S: float = _numero("RECORDATORIO_INTERVALO_S", 300, minimo=1)

    # ── Reglas de citas (se publican en GET /api/citas/reglas para el frontend) ──
    # Anticipación mínima para que el paciente agende, cancele o reagende.
    # medical-service lee la MISMA variable para ofrecer solo esos horarios.
    CITAS_ANTICIPACION_HORAS: float = _numero("CITAS_ANTICIPACION_HORAS", 24)
    # Hasta cuántos días adelante se puede elegir fecha (selector del frontend)
    CITAS_DIAS_MAXIMOS_AGENDAR: int = int(_numero("CITAS_DIAS_MAXIMOS_AGENDAR", 30, minimo=1))
    CITAS_DIAS_MAXIMOS_REAGENDAR: int = int(_numero("CITAS_DIAS_MAXIMOS_REAGENDAR", 7, minimo=1))

    # ── Dashboard en tiempo real (SSE) ─────────────────────────────────────────
    # Cada cuánto se buscan cambios (una consulta por réplica, no por navegador)
    DASHBOARD_SSE_INTERVALO_S: float = _numero("DASHBOARD_SSE_INTERVALO_S", 2, minimo=0.5)
    # Duración máxima de cada conexión: al reconectar, Kong vuelve a validar el token
    DASHBOARD_SSE_DURACION_S: float = _numero("DASHBOARD_SSE_DURACION_S", 300, minimo=30)
    # Latido para que Nginx/Kong (timeout 60 s) no cierren la conexión inactiva
    DASHBOARD_SSE_LATIDO_S: float = _numero("DASHBOARD_SSE_LATIDO_S", 15, minimo=1)


settings = Settings()
