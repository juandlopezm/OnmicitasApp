"""
Contrato del dashboard de agenda (GET /api/admin/estadisticas/agenda).
Definiciones: docs/adr/0001-dashboard-de-indicadores.md.
"""

from datetime import date

from pydantic import BaseModel


class Periodo(BaseModel):
    desde: date
    hasta: date
    especialidad_id: int | None = None
    sede_id: int | None = None


class Ocupacion(BaseModel):
    disponibles: int
    ocupados: int
    bloqueados: int
    # ocupados / (disponibles + ocupados): los bloqueados no son capacidad ofrecida
    pct_ocupacion: float | None
    # Horarios ya pasados que quedaron libres: capacidad ofrecida y no usada
    ociosos: int


class OcupacionMedico(BaseModel):
    medico_id: int
    nombre: str
    especialidad: str
    ofrecidos: int
    ocupados: int
    ociosos: int
    pct_ocupacion: float | None


class OcupacionDia(BaseModel):
    fecha: date
    disponibles: int
    ocupados: int


class ProximoCupo(BaseModel):
    especialidad_id: int
    especialidad: str
    # None = no hay horarios reservables generados para esa especialidad
    fecha: date | None
    hora: str | None
    dias_espera: int | None


class EstadisticasAgenda(BaseModel):
    periodo: Periodo
    ocupacion: Ocupacion
    por_medico: list[OcupacionMedico]
    por_dia: list[OcupacionDia]
    proximo_cupo: list[ProximoCupo]
