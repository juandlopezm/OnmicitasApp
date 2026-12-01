"""
Dashboard de agenda: arma EstadisticasAgenda a partir del repositorio (sin SQL aquí).

"Ahora" y la anticipación salen de availability_service: el próximo cupo usa
exactamente la misma regla que decide qué horarios se le ofrecen al paciente.
"""

import calendar
from datetime import date, time

from fastapi import HTTPException
from sqlalchemy.orm import Session

from src.repositories.estadisticas_repository import EstadisticasAgendaRepository
from src.schemas_estadisticas import (
    EstadisticasAgenda, Ocupacion, OcupacionDia, OcupacionMedico, Periodo, ProximoCupo,
)
from src.services import availability_service as disponibilidad

RANGO_MAXIMO_DIAS = 366


def porcentaje(parte: int, base: int) -> float | None:
    return round(100 * parte / base, 1) if base else None


def _hora(valor) -> str | None:
    if valor is None:
        return None
    return (valor if isinstance(valor, time) else time.fromisoformat(str(valor))).strftime("%H:%M")


def _fecha(valor) -> date | None:
    if valor is None or isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor))


class EstadisticasAgendaService:
    def __init__(self, db: Session):
        self.repo = EstadisticasAgendaRepository(db)

    def calcular(self, desde: date | None = None, hasta: date | None = None,
                 especialidad_id: int | None = None, sede_id: int | None = None) -> EstadisticasAgenda:
        ahora = disponibilidad.ahora_local()
        hoy = ahora.date()
        desde = desde or hoy.replace(day=1)
        hasta = hasta or hoy.replace(day=calendar.monthrange(hoy.year, hoy.month)[1])
        if hasta < desde:
            raise HTTPException(status_code=422, detail="La fecha 'hasta' debe ser igual o posterior a 'desde'")
        if (hasta - desde).days > RANGO_MAXIMO_DIAS:
            raise HTTPException(status_code=422, detail=f"El periodo no puede superar {RANGO_MAXIMO_DIAS} días")

        filtro = self.repo.filtro(desde, hasta, especialidad_id, sede_id)
        momento_local = ahora.replace(tzinfo=None)  # fecha/hora de los horarios son locales sin zona

        disponibles, ocupados, bloqueados, ociosos = self.repo.ocupacion(filtro, momento_local)
        return EstadisticasAgenda(
            periodo=Periodo(desde=desde, hasta=hasta, especialidad_id=especialidad_id, sede_id=sede_id),
            ocupacion=Ocupacion(
                disponibles=disponibles, ocupados=ocupados, bloqueados=bloqueados, ociosos=ociosos,
                pct_ocupacion=porcentaje(ocupados, disponibles + ocupados),
            ),
            por_medico=[
                OcupacionMedico(
                    medico_id=mid, nombre=f"{nombres} {apellidos}".strip(), especialidad=esp or "",
                    ofrecidos=int(disp) + int(ocup), ocupados=int(ocup), ociosos=int(ocio),
                    pct_ocupacion=porcentaje(int(ocup), int(disp) + int(ocup)),
                )
                for mid, nombres, apellidos, esp, disp, ocup, ocio in self.repo.por_medico(filtro, momento_local)
            ],
            por_dia=[
                OcupacionDia(fecha=_fecha(f), disponibles=int(d), ocupados=int(o))
                for f, d, o in self.repo.por_dia(filtro)
            ],
            proximo_cupo=self._proximo_cupo(ahora, sede_id, especialidad_id),
        )

    def _proximo_cupo(self, ahora, sede_id: int | None, especialidad_id: int | None) -> list[ProximoCupo]:
        reservable_desde = (ahora + disponibilidad.anticipacion_minima()).replace(tzinfo=None)
        cupos = []
        for esp_id, nombre, fecha, hora in self.repo.proximo_cupo(reservable_desde, sede_id):
            if especialidad_id is not None and esp_id != especialidad_id:
                continue
            fecha = _fecha(fecha)
            cupos.append(ProximoCupo(
                especialidad_id=esp_id, especialidad=nombre, fecha=fecha, hora=_hora(hora),
                dias_espera=(fecha - ahora.date()).days if fecha else None,
            ))
        # Primero las que más hacen esperar; las que no tienen cupo, al final
        return sorted(cupos, key=lambda c: (c.dias_espera is None, -(c.dias_espera or 0), c.especialidad))
