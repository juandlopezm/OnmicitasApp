"""
Contrato del dashboard de citas (GET /api/admin/estadisticas/citas).

Definiciones de cada indicador: docs/adr/0001-dashboard-de-indicadores.md.
Los porcentajes son None cuando no hay base para calcularlos (p. ej. ninguna
cita resuelta): mostrar 0 % en ese caso sería un dato falso.
"""

from datetime import date

from pydantic import BaseModel


class Periodo(BaseModel):
    desde: date
    hasta: date
    especialidad_id: int | None = None
    sede_id: int | None = None


class Resumen(BaseModel):
    total: int
    pacientes_distintos: int
    por_estado: dict[str, int]
    pct_atendidas: float | None
    pct_inasistencia: float | None
    pct_cancelacion: float | None
    oportunidad_promedio_dias: float | None
    reagendamientos: int
    # Calidad del dato: citas ya pasadas que siguen activas (nadie marcó atendida / no asistió)
    pasadas_sin_resolver: int


class Grupo(BaseModel):
    """Fila de un desglose (especialidad, sede, médico, canal, rango de edad…)."""
    clave: str
    nombre: str
    total: int
    completadas: int = 0
    no_asistio: int = 0
    canceladas: int = 0
    pct_inasistencia: float | None = None


class Mes(BaseModel):
    mes: str  # "2027-03"
    total: int
    completadas: int
    no_asistio: int
    canceladas: int


class Celda(BaseModel):
    """Demanda por día de la semana (0 = lunes … 6 = domingo) y hora de inicio."""
    dia: int
    hora: int
    total: int


class EfectoRecordatorio(BaseModel):
    con_recordatorio_resueltas: int
    con_recordatorio_pct_inasistencia: float | None
    sin_recordatorio_resueltas: int
    sin_recordatorio_pct_inasistencia: float | None


class PacienteInasistente(BaseModel):
    paciente_id: int
    nombre: str
    inasistencias: int


class EstadisticasCitas(BaseModel):
    periodo: Periodo
    resumen: Resumen
    por_mes: list[Mes]
    por_especialidad: list[Grupo]
    por_sede: list[Grupo]
    por_medico: list[Grupo]          # los 10 con más citas
    por_canal: list[Grupo]
    por_tipo_paciente: list[Grupo]   # titular / beneficiario
    por_edad: list[Grupo]            # rangos fijos, en orden
    demanda_dia_hora: list[Celda]
    cancelacion_anticipacion: list[Grupo]  # < 24 h, 1–3 días, > 3 días
    efecto_recordatorio: EfectoRecordatorio
    inasistencia_repetida: list[PacienteInasistente]
    # Pacientes con alguna cita (no cancelada) en los últimos 6 meses, sin filtros:
    # el frontend lo cruza con los afiliados activos para "afiliados sin cita".
    pacientes_con_cita_ultimos_6_meses: int
