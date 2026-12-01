import os


def _entero(nombre: str, defecto: int) -> int:
    try:
        return int(os.environ.get(nombre, "") or defecto)
    except ValueError:
        return defecto


class Settings:
    # Sin credenciales por defecto: vacío = el consumidor no arranca (se informa en /api/health)
    RABBITMQ_URL: str = os.environ.get("RABBITMQ_URL", "")
    EXCHANGE: str = "omnicitas.events"
    COLA: str = os.environ.get("NOTIFICACIONES_COLA", "notificaciones.citas")
    PREFETCH: int = _entero("NOTIFICACIONES_PREFETCH", 10)

    # ── Canales ───────────────────────────────────────────────────────────────
    # Lista separada por comas: log, email, webhook. "log" solo escribe en el log.
    CANALES: str = os.environ.get("NOTIFICACIONES_CANALES", "log")
    # Intentos por canal antes de darse por vencido con una notificación
    INTENTOS: int = _entero("NOTIFICACIONES_INTENTOS", 3)
    # Indicativo para pasar teléfonos locales a formato internacional (+57…)
    INDICATIVO: str = os.environ.get("NOTIFICACIONES_INDICATIVO", "57")

    # De dónde se saca el correo y el teléfono del titular (endpoint interno)
    USER_SERVICE_URL: str = os.environ.get("USER_SERVICE_URL", "")

    # ── Canal "email" (SMTP) ──────────────────────────────────────────────────
    SMTP_HOST: str = os.environ.get("SMTP_HOST", "")
    SMTP_PUERTO: int = _entero("SMTP_PUERTO", 587)
    SMTP_USUARIO: str = os.environ.get("SMTP_USUARIO", "")
    SMTP_CLAVE: str = os.environ.get("SMTP_CLAVE", "")
    SMTP_REMITENTE: str = os.environ.get("SMTP_REMITENTE", "OmniCitas <no-responder@omnicitas.local>")
    # starttls (puerto 587) | ssl (puerto 465) | ninguna (p. ej. Mailpit en desarrollo)
    SMTP_SEGURIDAD: str = os.environ.get("SMTP_SEGURIDAD", "starttls").lower()

    # ── Canal "webhook" (n8n, Make, Zapier, un proveedor de WhatsApp…) ────────
    WEBHOOK_URL: str = os.environ.get("WEBHOOK_URL", "")
    # Opcional: se envía como "Authorization: Bearer <token>"
    WEBHOOK_TOKEN: str = os.environ.get("WEBHOOK_TOKEN", "")
    # Opcional: firma HMAC-SHA256 del cuerpo en "X-OmniCitas-Firma: sha256=<hex>"
    WEBHOOK_SECRETO: str = os.environ.get("WEBHOOK_SECRETO", "")


settings = Settings()
