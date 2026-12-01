"""
Dashboard de citas: arma EstadisticasCitas a partir de las agregaciones del
repositorio (porcentajes, rangos, orden). Sin SQL aquí.

Definiciones: docs/adr/0001-dashboard-de-indicadores.md.
"""

import calendar
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import case
from sqlalchemy.orm import Session

from src.models.cita import Cita
from src.repositories.estadisticas_repository import RANGOS_EDAD, EstadisticasRepository
from src.schemas_estadisticas import (
    Celda, EfectoRecordatorio, EstadisticasCitas, Grupo, Mes, PacienteInasistente, Periodo, Resumen,
)
from src.services import scheduling_service as agenda
from src.services.scheduling_service import ZONA_HORARIA

RANGO_MAXIMO_DIAS = 366
NOMBRES_CANAL = {"web": "Web", "admin": "Administración", "whatsapp": "WhatsApp",
                 "app_movil": "App móvil", "telefono": "Teléfono", "lista_espera": "Lista de espera"}


def porcentaje(parte: int, base: int) -> float | None:
    """None si no hay base: 0 % sería un dato falso."""
    return round(100 * parte / base, 1) if base else None


def periodo_por_defecto(hoy: date) -> tuple[date, date]:
    """Mes en curso (hora de Colombia)."""
    ultimo = calendar.monthrange(hoy.year, hoy.month)[1]
    return hoy.replace(day=1), hoy.replace(day=ultimo)


def validar_periodo(desde: date, hasta: date) -> None:
    if hasta < desde:
        raise HTTPException(status_code=422, detail="La fecha 'hasta' debe ser igual o posterior a 'desde'")
    if (hasta - desde).days > RANGO_MAXIMO_DIAS:
        raise HTTPException(
            status_code=422, detail=f"El periodo no puede superar {RANGO_MAXIMO_DIAS} días",
        )


def _grupo(clave, nombre, total, completadas, no_asistio, canceladas) -> Grupo:
    return Grupo(
        clave=str(clave), nombre=nombre or "Sin nombre", total=total,
        completadas=int(completadas), no_asistio=int(no_asistio), canceladas=int(canceladas),
        pct_inasistencia=porcentaje(int(no_asistio), int(completadas) + int(no_asistio)),
    )


def _rango_cancelacion(fecha: date, hora, cancelada_en: datetime) -> str:
    inicio = datetime.combine(fecha, hora, tzinfo=ZONA_HORARIA)
    cancelada = cancelada_en if cancelada_en.tzinfo else cancelada_en.replace(tzinfo=timezone.utc)
    horas = (inicio - cancelada).total_seconds() / 3600
    if horas < 24:
        return "menos_24h"
    return "1_3_dias" if horas <= 72 else "mas_3_dias"


class EstadisticasCitasService:
    def __init__(self, db: Session):
        self.repo = EstadisticasRepository(db)

    def calcular(self, desde: date | None = None, hasta: date | None = None,
                 especialidad_id: int | None = None, sede_id: int | None = None) -> EstadisticasCitas:
        hoy = agenda.ahora().date()
        defecto_desde, defecto_hasta = periodo_por_defecto(hoy)
        desde, hasta = desde or defecto_desde, hasta or defecto_hasta
        validar_periodo(desde, hasta)
        filtro = self.repo.filtro(desde, hasta, especialidad_id, sede_id)

        return EstadisticasCitas(
            periodo=Periodo(desde=desde, hasta=hasta, especialidad_id=especialidad_id, sede_id=sede_id),
            resumen=self._resumen(filtro, hoy),
            por_mes=[
                Mes(mes=f"{int(anio):04d}-{int(mes):02d}", total=total, completadas=int(c),
                    no_asistio=int(n), canceladas=int(x))
                for anio, mes, total, c, n, x in self.repo.por_mes(filtro)
            ],
            por_especialidad=self._dimension(filtro, Cita.especialidad_id, Cita.especialidad_nombre),
            por_sede=self._dimension(filtro, Cita.sede_id, Cita.sede_nombre),
            por_medico=self._dimension(filtro, Cita.medico_id, Cita.medico_nombre, limite=10),
            por_canal=[
                _grupo(clave, NOMBRES_CANAL.get(clave, clave), *resto)
                for clave, _, *resto in self.repo.por_dimension(filtro, Cita.canal, Cita.canal)
            ],
            por_tipo_paciente=self._tipo_paciente(filtro),
            por_edad=self._edad(filtro),
            demanda_dia_hora=[
                # La base cuenta domingo = 0; el contrato usa lunes = 0
                Celda(dia=(int(dia) + 6) % 7, hora=int(hora), total=total)
                for dia, hora, total in self.repo.demanda_dia_hora(filtro)
            ],
            cancelacion_anticipacion=self._cancelaciones(filtro),
            efecto_recordatorio=self._efecto_recordatorio(filtro),
            inasistencia_repetida=[
                PacienteInasistente(paciente_id=pid, nombre=nombre or "Sin nombre", inasistencias=n)
                for pid, nombre, n in self.repo.inasistencia_repetida(filtro)
            ],
            pacientes_con_cita_ultimos_6_meses=self.repo.pacientes_con_cita_desde(hoy - timedelta(days=182)),
        )

    # ── Bloques ───────────────────────────────────────────────────────────────

    def _resumen(self, filtro, hoy: date) -> Resumen:
        por_estado = self.repo.por_estado(filtro)
        totales = self.repo.totales(filtro, hoy)
        completadas = por_estado.get("completada", 0)
        no_asistio = por_estado.get("no_asistio", 0)
        oportunidad = self.repo.oportunidad_promedio(filtro)
        return Resumen(
            total=totales["total"],
            pacientes_distintos=totales["pacientes_distintos"],
            por_estado=por_estado,
            pct_atendidas=porcentaje(completadas, completadas + no_asistio),
            pct_inasistencia=porcentaje(no_asistio, completadas + no_asistio),
            pct_cancelacion=porcentaje(por_estado.get("cancelada", 0), totales["total"]),
            oportunidad_promedio_dias=round(oportunidad, 1) if oportunidad is not None else None,
            reagendamientos=totales["reagendamientos"],
            pasadas_sin_resolver=totales["pasadas_sin_resolver"],
        )

    def _dimension(self, filtro, clave, nombre, limite: int | None = None) -> list[Grupo]:
        return [_grupo(*fila) for fila in self.repo.por_dimension(filtro, clave, nombre, limite)]

    def _tipo_paciente(self, filtro) -> list[Grupo]:
        tipo = case((Cita.beneficiario_id.is_(None), "titular"), else_="beneficiario")
        nombres = {"titular": "Titular (cotizante)", "beneficiario": "Beneficiario"}
        return [
            _grupo(clave, nombres[clave], *resto)
            for clave, _, *resto in self.repo.por_dimension(filtro, tipo, tipo)
        ]

    def _edad(self, filtro) -> list[Grupo]:
        """Siempre los mismos rangos y en orden (eje estable aunque alguno esté en cero)."""
        filas = {clave: resto for clave, *resto in self.repo.por_edad(filtro)}
        orden = [etiqueta for etiqueta, _, _ in RANGOS_EDAD] + ["sin_dato"]
        nombres = {etiqueta: f"{etiqueta} años" for etiqueta in orden[:-1]} | {"sin_dato": "Sin dato"}
        grupos = [_grupo(clave, nombres[clave], *filas.get(clave, (0, 0, 0, 0))) for clave in orden]
        # "Sin dato" solo aparece si hay citas sin edad
        return [g for g in grupos if g.clave != "sin_dato" or g.total]

    def _cancelaciones(self, filtro) -> list[Grupo]:
        conteo = {"menos_24h": 0, "1_3_dias": 0, "mas_3_dias": 0}
        for fecha, hora, cancelada_en in self.repo.canceladas(filtro):
            conteo[_rango_cancelacion(fecha, hora, cancelada_en)] += 1
        nombres = {"menos_24h": "Menos de 24 h", "1_3_dias": "1 a 3 días", "mas_3_dias": "Más de 3 días"}
        return [Grupo(clave=c, nombre=nombres[c], total=n, canceladas=n) for c, n in conteo.items()]

    def _efecto_recordatorio(self, filtro) -> EfectoRecordatorio:
        filas = {int(con): (int(total), int(no_asistio)) for con, total, no_asistio in self.repo.efecto_recordatorio(filtro)}
        con_total, con_no = filas.get(1, (0, 0))
        sin_total, sin_no = filas.get(0, (0, 0))
        return EfectoRecordatorio(
            con_recordatorio_resueltas=con_total,
            con_recordatorio_pct_inasistencia=porcentaje(con_no, con_total),
            sin_recordatorio_resueltas=sin_total,
            sin_recordatorio_pct_inasistencia=porcentaje(sin_no, sin_total),
        )
