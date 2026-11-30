import os


class Settings:
    # Sin credenciales por defecto: vacío = el consumidor no arranca (se informa en /api/health)
    RABBITMQ_URL: str = os.environ.get("RABBITMQ_URL", "")
    EXCHANGE: str = "omnicitas.events"
    COLA: str = os.environ.get("NOTIFICACIONES_COLA", "notificaciones.citas")
    PREFETCH: int = int(os.environ.get("NOTIFICACIONES_PREFETCH", "10"))


settings = Settings()
