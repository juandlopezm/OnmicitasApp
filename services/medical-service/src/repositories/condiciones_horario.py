"""
Condiciones de tiempo sobre horarios, compartidas por los repositorios.

Los horarios guardan fecha y hora LOCALES (sin zona); `momento` debe ser un
datetime local sin zona. Se compara por (fecha, hora) sin funciones de fecha
del motor, así que sirven igual en PostgreSQL y en SQLite.
"""

from datetime import datetime

from sqlalchemy import and_, or_

from src.models.horario import Horario


def empieza_antes_de(momento: datetime):
    """El horario empieza antes de `momento`."""
    return or_(
        Horario.fecha < momento.date(),
        and_(Horario.fecha == momento.date(), Horario.hora_inicio < momento.time()),
    )


def empieza_desde(momento: datetime):
    """El horario empieza en `momento` o después."""
    return or_(
        Horario.fecha > momento.date(),
        and_(Horario.fecha == momento.date(), Horario.hora_inicio >= momento.time()),
    )
