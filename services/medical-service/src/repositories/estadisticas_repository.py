"""
Consultas de agregación del dashboard de agenda. Todo el conteo ocurre en la
base y nada depende del motor (PostgreSQL en producción, SQLite en pruebas).
"""

from datetime import date, datetime

from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from src.models.especialidad import Especialidad
from src.models.horario import Horario
from src.models.medico import Medico


def _cuenta_si(condicion):
    return func.coalesce(func.sum(case((condicion, 1), else_=0)), 0)


DISPONIBLES = _cuenta_si(Horario.estado == "disponible")
OCUPADOS = _cuenta_si(Horario.estado == "ocupado")
BLOQUEADOS = _cuenta_si(Horario.estado == "bloqueado")


def empieza_antes_de(momento: datetime):
    """Horario cuyo inicio (fecha + hora local) es anterior a `momento` (hora local)."""
    return or_(
        Horario.fecha < momento.date(),
        and_(Horario.fecha == momento.date(), Horario.hora_inicio < momento.time()),
    )


def empieza_desde(momento: datetime):
    return or_(
        Horario.fecha > momento.date(),
        and_(Horario.fecha == momento.date(), Horario.hora_inicio >= momento.time()),
    )


class EstadisticasAgendaRepository:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def filtro(desde: date, hasta: date, especialidad_id: int | None, sede_id: int | None):
        condiciones = [Horario.fecha >= desde, Horario.fecha <= hasta]
        if especialidad_id is not None:
            condiciones.append(Medico.especialidad_id == especialidad_id)
        if sede_id is not None:
            condiciones.append(Horario.sede_id == sede_id)
        return and_(*condiciones)

    def _base(self, *columnas):
        return self.db.query(*columnas).select_from(Horario).join(Medico, Medico.id == Horario.medico_id)

    def ocupacion(self, filtro, ahora: datetime) -> tuple[int, int, int, int]:
        ociosos = _cuenta_si(and_(Horario.estado == "disponible", empieza_antes_de(ahora)))
        fila = self._base(DISPONIBLES, OCUPADOS, BLOQUEADOS, ociosos).filter(filtro).one()
        return tuple(int(v) for v in fila)

    def por_medico(self, filtro, ahora: datetime) -> list[tuple]:
        """(id, nombres, apellidos, especialidad, disponibles, ocupados, ociosos), más ociosos primero."""
        ociosos = _cuenta_si(and_(Horario.estado == "disponible", empieza_antes_de(ahora)))
        return (
            self._base(Medico.id, Medico.nombres, Medico.apellidos, Medico.especialidad_nombre,
                       DISPONIBLES, OCUPADOS, ociosos)
            .filter(filtro)
            .group_by(Medico.id, Medico.nombres, Medico.apellidos, Medico.especialidad_nombre)
            .order_by(ociosos.desc(), Medico.id)
            .all()
        )

    def por_dia(self, filtro) -> list[tuple]:
        return (
            self._base(Horario.fecha, DISPONIBLES, OCUPADOS)
            .filter(filtro).group_by(Horario.fecha).order_by(Horario.fecha).all()
        )

    def proximo_cupo(self, desde_momento: datetime, sede_id: int | None) -> list[tuple]:
        """
        Primer horario disponible y reservable por especialidad activa, en una sola
        consulta (ROW_NUMBER por especialidad). Devuelve (esp_id, nombre, fecha, hora),
        con fecha/hora None si la especialidad no tiene ninguno.
        """
        condiciones = [Horario.estado == "disponible", Medico.activo.is_(True), empieza_desde(desde_momento)]
        if sede_id is not None:
            condiciones.append(Horario.sede_id == sede_id)
        orden = func.row_number().over(
            partition_by=Medico.especialidad_id, order_by=(Horario.fecha, Horario.hora_inicio),
        )
        candidatos = (
            self._base(Medico.especialidad_id.label("esp_id"), Horario.fecha.label("fecha"),
                       Horario.hora_inicio.label("hora"), orden.label("n"))
            .filter(*condiciones)
            .subquery()
        )
        primeros = self.db.query(candidatos).filter(candidatos.c.n == 1).subquery()
        return (
            self.db.query(Especialidad.id, Especialidad.nombre, primeros.c.fecha, primeros.c.hora)
            .outerjoin(primeros, primeros.c.esp_id == Especialidad.id)
            .filter(Especialidad.activa.isnot(False))
            .order_by(Especialidad.nombre)
            .all()
        )
