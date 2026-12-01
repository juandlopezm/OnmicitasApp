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

    # ── Lista de espera (ADR-0002) ─────────────────────────────────────────────
    # Cada cuánto busca cupos libres para ofrecer (una sola réplica a la vez)
    LISTA_ESPERA_INTERVALO_S: float = _numero("LISTA_ESPERA_INTERVALO_S", 60, minimo=5)
    # A cuántos pacientes se ofrece cada cupo a la vez (1 = de a uno)
    LISTA_ESPERA_OFERTAS_SIMULTANEAS: int = int(_numero("LISTA_ESPERA_OFERTAS_SIMULTANEAS", 3, minimo=1))
    # Cuánto dura una oferta
    LISTA_ESPERA_MINUTOS_OFERTA: float = _numero("LISTA_ESPERA_MINUTOS_OFERTA", 30, minimo=1)
    # No se ofrecen cupos que empiezan antes de esto (salta CITAS_ANTICIPACION_HORAS)
    LISTA_ESPERA_ANTICIPACION_MIN_HORAS: float = _numero("LISTA_ESPERA_ANTICIPACION_MIN_HORAS", 2, minimo=0.5)
    # Hasta cuántos días adelante puede pedir el rango
    LISTA_ESPERA_DIAS_MAXIMOS: int = int(_numero("LISTA_ESPERA_DIAS_MAXIMOS", 60, minimo=1))
    # Base del enlace de la oferta (lo que abre el paciente desde el correo / WhatsApp)
    APP_PUBLIC_URL: str = os.environ.get("APP_PUBLIC_URL", "https://localhost").rstrip("/")


settings = Settings()

# Una oferta debe vencer antes de que empiece la cita que ofrece
if settings.LISTA_ESPERA_MINUTOS_OFERTA >= settings.LISTA_ESPERA_ANTICIPACION_MIN_HORAS * 60:
    raise RuntimeError(
        "LISTA_ESPERA_MINUTOS_OFERTA debe ser menor que LISTA_ESPERA_ANTICIPACION_MIN_HORAS × 60: "
        "si no, una oferta podría seguir abierta cuando la cita ya empezó"
    )
