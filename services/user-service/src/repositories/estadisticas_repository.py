"""
Consultas de agregación del dashboard de afiliados. Todo el conteo ocurre en la
base; nada depende del motor (sirve igual en PostgreSQL y en SQLite).

Edad sin funciones de fecha del motor: "tiene N años o más" equivale a "nació
en o antes de hoy − N años", así que los rangos se arman comparando
fecha_nacimiento contra fechas de corte calculadas en Python.
"""

from datetime import date

from sqlalchemy import and_, case, extract, func, literal
from sqlalchemy.orm import Session

from src.models.afiliado import Afiliado

# (etiqueta, edad mínima del rango); el último no tiene tope
RANGOS_EDAD = (("0-17", 0), ("18-29", 18), ("30-44", 30), ("45-59", 45), ("60+", 60))
ACTIVO = Afiliado.estado == "activo"


def hace_anios(hoy: date, anios: int) -> date:
    """hoy − N años; el 29 de febrero pasa a 28 en años no bisiestos."""
    try:
        return hoy.replace(year=hoy.year - anios)
    except ValueError:
        return hoy.replace(year=hoy.year - anios, day=28)


def _tiene_texto(columna):
    return and_(columna.isnot(None), func.trim(columna) != "")


class EstadisticasAfiliadosRepository:
    def __init__(self, db: Session):
        self.db = db

    def contar_por(self, columna, solo_activos: bool) -> list[tuple]:
        consulta = self.db.query(columna, func.count())
        if solo_activos:
            consulta = consulta.filter(ACTIVO)
        return consulta.group_by(columna).order_by(func.count().desc()).all()

    def por_edad(self, hoy: date) -> list[tuple]:
        # Del rango mayor al menor: el primero que cumple gana
        ramas = [
            (Afiliado.fecha_nacimiento <= hace_anios(hoy, minimo), etiqueta)
            for etiqueta, minimo in reversed(RANGOS_EDAD) if minimo > 0
        ]
        rango = case(
            (Afiliado.fecha_nacimiento.is_(None), literal("sin_dato")),
            *ramas,
            else_=literal(RANGOS_EDAD[0][0]),
        )
        return self.db.query(rango, func.count()).filter(ACTIVO).group_by(rango).all()

    def por_ciudad(self, limite: int = 10) -> list[tuple]:
        return (
            self.db.query(Afiliado.ciudad, func.max(Afiliado.departamento), func.count())
            .filter(ACTIVO)
            .group_by(Afiliado.ciudad)
            .order_by(func.count().desc(), Afiliado.ciudad)
            .limit(limite).all()
        )

    def nuevos_por_mes(self, desde: date) -> list[tuple]:
        """(año, mes, total) de altas desde `desde` (creado_en está en UTC: precisión de mes)."""
        anio, mes = extract("year", Afiliado.creado_en), extract("month", Afiliado.creado_en)
        return (
            self.db.query(anio, mes, func.count())
            .filter(Afiliado.creado_en >= desde)
            .group_by(anio, mes).all()
        )

    def cobertura(self) -> tuple[int, int, int, int]:
        correo, telefono = _tiene_texto(Afiliado.correo), _tiene_texto(Afiliado.telefono)
        fila = self.db.query(
            func.count(),
            func.coalesce(func.sum(case((correo, 1), else_=0)), 0),
            func.coalesce(func.sum(case((telefono, 1), else_=0)), 0),
            func.coalesce(func.sum(case((and_(correo, telefono), 1), else_=0)), 0),
        ).filter(ACTIVO).one()
        return tuple(int(v) for v in fila)

    def totales(self) -> tuple[int, int]:
        fila = self.db.query(func.count(), func.coalesce(func.sum(case((ACTIVO, 1), else_=0)), 0)).one()
        return int(fila[0]), int(fila[1])
