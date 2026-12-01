"""
Reglas de tiempo de las citas. Funciones puras salvo `ahora()`, que es el único
reloj del dominio: las pruebas lo fijan aquí (monkeypatch de `reglas.ahora`).

Horarios y citas guardan fecha y hora LOCALES (sin zona); se interpretan en
ZONA_HORARIA (America/Bogota por defecto).
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from src.config.settings import settings

ZONA_HORARIA = ZoneInfo(settings.TIMEZONE)


def ahora() -> datetime:
    """Momento actual en la zona de negocio. Único punto de acceso al reloj."""
    return datetime.now(ZONA_HORARIA)


def hora(valor) -> time:
    """"08:00:00" o time → time."""
    return valor if isinstance(valor, time) else time.fromisoformat(valor)


def inicio_cita(fecha: date, hora_inicio: time) -> datetime:
    return datetime.combine(fecha, hora_inicio, tzinfo=ZONA_HORARIA)


def anticipacion_minima() -> timedelta:
    """Anticipación mínima para agendar, cancelar o reagendar (CITAS_ANTICIPACION_HORAS)."""
    return timedelta(hours=settings.CITAS_ANTICIPACION_HORAS)


def texto_anticipacion() -> str:
    """'24 horas', '1 hora', '1.5 horas' — para los mensajes de error."""
    horas = settings.CITAS_ANTICIPACION_HORAS
    numero = f"{horas:g}"
    return f"{numero} hora" if horas == 1 else f"{numero} horas"


def excede_horizonte(fecha: date, dias_maximos: int) -> bool:
    """True si la fecha está más allá de hoy + dias_maximos (hoy en hora de Bogotá)."""
    return fecha > ahora().date() + timedelta(days=dias_maximos)


def edad_en(fecha_nacimiento, fecha: date) -> int | None:
    """Edad cumplida en `fecha`. Sin fecha de nacimiento (o inválida) → None."""
    try:
        nacimiento = (
            fecha_nacimiento if isinstance(fecha_nacimiento, date)
            else date.fromisoformat(str(fecha_nacimiento))
        )
    except (TypeError, ValueError):
        return None
    edad = fecha.year - nacimiento.year - ((fecha.month, fecha.day) < (nacimiento.month, nacimiento.day))
    return edad if 0 <= edad <= 130 else None


def ventana_recordatorio() -> timedelta:
    """Con cuánta anticipación se envía el recordatorio (RECORDATORIO_HORAS_ANTES)."""
    return timedelta(hours=settings.RECORDATORIO_HORAS_ANTES)


def preparar_recordatorio(cita) -> None:
    """
    Al agendar o reagendar: si la cita ya está dentro de la ventana del
    recordatorio, se da por avisada (la confirmación acaba de llegar y no tiene
    sentido mandar las dos juntas); si no, queda pendiente para la tarea periódica.
    """
    inminente = inicio_cita(cita.fecha, cita.hora_inicio) - ahora() <= ventana_recordatorio()
    cita.recordatorio_enviado_en = datetime.now(timezone.utc) if inminente else None
