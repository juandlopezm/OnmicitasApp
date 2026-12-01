"""
Consultas de agregación del dashboard de citas.

Todo el conteo ocurre en la base (GROUP BY + sumas condicionales); a Python solo
llegan filas ya agregadas. Lo único que difiere entre PostgreSQL (producción) y
SQLite (pruebas) es la aritmética de fechas: está aislado en `_fecha_local` y
`_dias_entre`.

Fechas: `citas.fecha` / `hora_inicio` son hora local de Colombia;
`creado_en` y `cancelada_en` se guardan en UTC (sin zona).
"""

from datetime import date

from sqlalchemy import and_, case, extract, func, literal
from sqlalchemy.orm import Session

from src.models.cita import ESTADOS_ACTIVOS, Cita

ZONA = "America/Bogota"
RANGOS_EDAD = (("0-17", 0, 17), ("18-29", 18, 29), ("30-44", 30, 44), ("45-59", 45, 59), ("60+", 60, None))


def _cuenta_si(condicion):
    return func.coalesce(func.sum(case((condicion, 1), else_=0)), 0)


COMPLETADAS = _cuenta_si(Cita.estado == "completada")
NO_ASISTIO = _cuenta_si(Cita.estado == "no_asistio")
CANCELADAS = _cuenta_si(Cita.estado == "cancelada")
PACIENTE_ID = func.coalesce(Cita.beneficiario_id, Cita.afiliado_id)


class EstadisticasRepository:
    def __init__(self, db: Session):
        self.db = db
        self.dialecto = db.get_bind().dialect.name

    # ── Aritmética de fechas por motor ────────────────────────────────────────

    def _fecha_local(self, columna_utc):
        """Fecha en Colombia de un timestamp guardado en UTC."""
        if self.dialecto == "postgresql":
            return func.date(func.timezone(ZONA, func.timezone("UTC", columna_utc)))
        return func.date(columna_utc, "-5 hours")  # SQLite (pruebas); Colombia no tiene horario de verano

    def _dias_entre(self, posterior, anterior):
        if self.dialecto == "postgresql":
            return posterior - anterior  # date - date = días (entero)
        return func.julianday(posterior) - func.julianday(anterior)

    # ── Filtros ───────────────────────────────────────────────────────────────

    @staticmethod
    def filtro(desde: date, hasta: date, especialidad_id: int | None = None, sede_id: int | None = None):
        """Citas cuya fecha cae en [desde, hasta], opcionalmente de una especialidad / sede."""
        condiciones = [Cita.fecha >= desde, Cita.fecha <= hasta]
        if especialidad_id is not None:
            condiciones.append(Cita.especialidad_id == especialidad_id)
        if sede_id is not None:
            condiciones.append(Cita.sede_id == sede_id)
        return and_(*condiciones)

    # ── Consultas ─────────────────────────────────────────────────────────────

    def por_estado(self, filtro) -> dict[str, int]:
        filas = self.db.query(Cita.estado, func.count()).filter(filtro).group_by(Cita.estado).all()
        return {estado: total for estado, total in filas}

    def totales(self, filtro, hoy: date) -> dict:
        fila = self.db.query(
            func.count(),
            func.count(func.distinct(case((Cita.estado != "cancelada", PACIENTE_ID)))),
            func.coalesce(func.sum(Cita.reagendamientos), 0),
            _cuenta_si(and_(Cita.estado.in_(ESTADOS_ACTIVOS), Cita.fecha < hoy)),
        ).filter(filtro).one()
        return {
            "total": fila[0], "pacientes_distintos": fila[1],
            "reagendamientos": int(fila[2]), "pasadas_sin_resolver": int(fila[3]),
        }

    def oportunidad_promedio(self, filtro) -> float | None:
        dias = self._dias_entre(Cita.fecha, self._fecha_local(Cita.creado_en))
        valor = (
            self.db.query(func.avg(dias))
            .filter(filtro, Cita.estado != "cancelada", Cita.creado_en.isnot(None))
            .scalar()
        )
        return float(valor) if valor is not None else None

    def por_mes(self, filtro) -> list[tuple]:
        anio, mes = extract("year", Cita.fecha), extract("month", Cita.fecha)
        return (
            self.db.query(anio, mes, func.count(), COMPLETADAS, NO_ASISTIO, CANCELADAS)
            .filter(filtro).group_by(anio, mes).order_by(anio, mes).all()
        )

    def por_dimension(self, filtro, clave, nombre, limite: int | None = None) -> list[tuple]:
        """(clave, nombre, total, completadas, no_asistio, canceladas), de más a menos citas."""
        consulta = (
            self.db.query(clave, func.max(nombre), func.count(), COMPLETADAS, NO_ASISTIO, CANCELADAS)
            .filter(filtro).group_by(clave).order_by(func.count().desc(), clave)
        )
        return consulta.limit(limite).all() if limite else consulta.all()

    def por_edad(self, filtro) -> list[tuple]:
        rango = case(
            *[
                (Cita.paciente_edad >= minimo, etiqueta) if maximo is None
                else (Cita.paciente_edad.between(minimo, maximo), etiqueta)
                for etiqueta, minimo, maximo in RANGOS_EDAD
            ],
            else_=literal("sin_dato"),
        )
        return (
            self.db.query(rango, func.count(), COMPLETADAS, NO_ASISTIO, CANCELADAS)
            .filter(filtro).group_by(rango).all()
        )

    def demanda_dia_hora(self, filtro) -> list[tuple]:
        """(día de la semana con domingo = 0, hora, total)."""
        dia, hora = extract("dow", Cita.fecha), extract("hour", Cita.hora_inicio)
        return self.db.query(dia, hora, func.count()).filter(filtro).group_by(dia, hora).all()

    def canceladas(self, filtro) -> list[tuple]:
        """(fecha, hora_inicio, cancelada_en) de las canceladas: pocas filas, se clasifican en Python."""
        return (
            self.db.query(Cita.fecha, Cita.hora_inicio, Cita.cancelada_en)
            .filter(filtro, Cita.estado == "cancelada", Cita.cancelada_en.isnot(None))
            .all()
        )

    def efecto_recordatorio(self, filtro) -> list[tuple]:
        """(tuvo recordatorio, resueltas, no_asistio) sobre citas resueltas."""
        con_recordatorio = case((Cita.recordatorio_enviado_en.isnot(None), 1), else_=0)
        return (
            self.db.query(con_recordatorio, func.count(), NO_ASISTIO)
            .filter(filtro, Cita.estado.in_(("completada", "no_asistio")))
            .group_by(con_recordatorio).all()
        )

    def inasistencia_repetida(self, filtro, minimo: int = 2, limite: int = 10) -> list[tuple]:
        return (
            self.db.query(PACIENTE_ID, func.max(Cita.paciente_nombre), func.count())
            .filter(filtro, Cita.estado == "no_asistio")
            .group_by(PACIENTE_ID)
            .having(func.count() >= minimo)
            .order_by(func.count().desc(), PACIENTE_ID)
            .limit(limite).all()
        )

    def pacientes_con_cita_desde(self, desde: date) -> int:
        return (
            self.db.query(func.count(func.distinct(PACIENTE_ID)))
            .filter(Cita.fecha >= desde, Cita.estado != "cancelada")
            .scalar()
        ) or 0
