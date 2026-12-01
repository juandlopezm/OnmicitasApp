"""Dashboard de afiliados: arma EstadisticasAfiliados a partir del repositorio (sin SQL aquí)."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from src.config.settings import settings
from src.models.afiliado import Afiliado
from src.repositories.estadisticas_repository import RANGOS_EDAD, EstadisticasAfiliadosRepository
from src.schemas_estadisticas import Cobertura, EstadisticasAfiliados, Grupo, Mes

NOMBRES = {
    "estado": {"activo": "Activo", "inactivo": "Inactivo", "suspendido": "Suspendido"},
    "tipo": {"cotizante": "Cotizante", "beneficiario": "Beneficiario"},
    "genero": {"M": "Masculino", "F": "Femenino", "O": "Otro"},
}


def hoy_local() -> date:
    return datetime.now(ZoneInfo(settings.TIMEZONE)).date()


def porcentaje(parte: int, base: int) -> float | None:
    return round(100 * parte / base, 1) if base else None


def ultimos_meses(hoy: date, cantidad: int = 12) -> list[tuple[int, int]]:
    """[(año, mes)] de los últimos `cantidad` meses, del más antiguo al actual."""
    meses, anio, mes = [], hoy.year, hoy.month
    for _ in range(cantidad):
        meses.append((anio, mes))
        anio, mes = (anio, mes - 1) if mes > 1 else (anio - 1, 12)
    return list(reversed(meses))


def _grupos(filas, nombres: dict[str, str]) -> list[Grupo]:
    return [
        Grupo(clave=clave or "sin_dato", nombre=nombres.get(clave, clave) if clave else "Sin dato", total=total)
        for clave, total in filas
    ]


class EstadisticasAfiliadosService:
    def __init__(self, db: Session):
        self.repo = EstadisticasAfiliadosRepository(db)

    def calcular(self, hoy: date | None = None) -> EstadisticasAfiliados:
        hoy = hoy or hoy_local()
        total, activos = self.repo.totales()
        base_contacto, con_correo, con_telefono, con_ambos = self.repo.cobertura()
        return EstadisticasAfiliados(
            total=total,
            activos=activos,
            por_estado=_grupos(self.repo.contar_por(Afiliado.estado, solo_activos=False), NOMBRES["estado"]),
            por_tipo=_grupos(self.repo.contar_por(Afiliado.tipo, solo_activos=True), NOMBRES["tipo"]),
            por_genero=_grupos(self.repo.contar_por(Afiliado.genero, solo_activos=True), NOMBRES["genero"]),
            por_edad=self._edad(hoy),
            por_ciudad=[
                Grupo(clave=ciudad or "sin_dato",
                      nombre=f"{ciudad}, {departamento}" if ciudad and departamento else (ciudad or "Sin dato"),
                      total=n)
                for ciudad, departamento, n in self.repo.por_ciudad()
            ],
            nuevos_por_mes=self._nuevos_por_mes(hoy),
            cobertura=Cobertura(
                activos=base_contacto, con_correo=con_correo, con_telefono=con_telefono, con_ambos=con_ambos,
                pct_correo=porcentaje(con_correo, base_contacto),
                pct_telefono=porcentaje(con_telefono, base_contacto),
            ),
        )

    def _edad(self, hoy: date) -> list[Grupo]:
        conteo = dict(self.repo.por_edad(hoy))
        grupos = [Grupo(clave=e, nombre=f"{e} años", total=conteo.get(e, 0)) for e, _ in RANGOS_EDAD]
        if conteo.get("sin_dato"):
            grupos.append(Grupo(clave="sin_dato", nombre="Sin dato", total=conteo["sin_dato"]))
        return grupos

    def _nuevos_por_mes(self, hoy: date) -> list[Mes]:
        meses = ultimos_meses(hoy)
        primero = date(*meses[0], 1)
        conteo = {(int(a), int(m)): n for a, m, n in self.repo.nuevos_por_mes(primero)}
        return [Mes(mes=f"{a:04d}-{m:02d}", total=conteo.get((a, m), 0)) for a, m in meses]
