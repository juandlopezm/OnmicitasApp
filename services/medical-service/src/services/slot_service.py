"""
SlotService — generates Horario slots from JornadaMedico definitions.

Generation is idempotent: a slot is skipped when the doctor already has a
horario that day overlapping it (same start or any time overlap), so running
"Generar" twice, or after changing a jornada's duration, never double-books.
"""

from datetime import date, timedelta, datetime, time
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi import HTTPException
from src.models.horario import Horario
from src.models.jornada_medico import JornadaMedico
from src.repositories.horario_repository import HorarioRepository
from src.repositories.medico_repository import MedicoRepository

# Upper bound for one "Generar" request, to avoid huge accidental inserts.
MAX_DIAS_GENERACION = 366


def _se_cruzan(a_inicio: time, a_fin: time, b_inicio: time, b_fin: time) -> bool:
    return a_inicio < b_fin and b_inicio < a_fin


class SlotService:
    def __init__(self, db: Session):
        self.db = db
        self.horario_repo = HorarioRepository(db)
        self.medico_repo = MedicoRepository(db)

    def generar(self, medico_id: int, desde: date, hasta: date) -> tuple[int, int]:
        """
        Generate available horario slots for a doctor between two dates.
        Returns (generados, omitidos): omitidos are slots that already existed
        or overlapped an existing horario.
        """
        if hasta < desde:
            raise HTTPException(status_code=422, detail="La fecha 'hasta' debe ser posterior a 'desde'")
        if (hasta - desde).days >= MAX_DIAS_GENERACION:
            raise HTTPException(
                status_code=422,
                detail=f"El rango no puede superar {MAX_DIAS_GENERACION} días",
            )

        jornadas = self.medico_repo.get_jornadas(medico_id)
        if not jornadas:
            raise HTTPException(
                status_code=422,
                detail=(
                    "El médico no tiene jornadas configuradas. "
                    "Agrega jornadas en la pestaña 'Médicos y Jornadas' primero."
                ),
            )
        dias_no_habiles = {
            d.fecha for d in self.horario_repo.get_dias_no_habiles()
        }
        ocupados = self.horario_repo.intervalos_por_fecha(medico_id, desde, hasta)

        slots: list[Horario] = []
        omitidos = 0
        current = desde
        while current <= hasta:
            if current not in dias_no_habiles:
                dia_semana = current.weekday()  # 0=Mon ... 6=Sun
                jornadas_hoy = [j for j in jornadas if j.dia_semana == dia_semana]
                for jornada in jornadas_hoy:
                    for slot in self._slots_from_jornada(jornada, current):
                        del_dia = ocupados[current]
                        if any(_se_cruzan(slot.hora_inicio, slot.hora_fin, i, f) for i, f in del_dia):
                            omitidos += 1
                            continue
                        del_dia.append((slot.hora_inicio, slot.hora_fin))
                        slots.append(slot)
            current += timedelta(days=1)

        try:
            generados = self.horario_repo.bulk_save(slots)
        except IntegrityError:
            # Another request generated the same slots concurrently (unique index)
            self.horario_repo.rollback()
            raise HTTPException(
                status_code=409,
                detail="Se generaron horarios en paralelo para este médico. Intente de nuevo.",
            )
        return generados, omitidos

    def _slots_from_jornada(self, jornada: JornadaMedico, fecha: date) -> list[Horario]:
        slots = []
        inicio = datetime.combine(fecha, jornada.hora_inicio)
        fin = datetime.combine(fecha, jornada.hora_fin)
        duracion = timedelta(minutes=jornada.duracion_cita_min)
        if duracion <= timedelta(0):
            # Legacy rows created before validation: avoid an infinite loop
            return slots

        current = inicio
        while current + duracion <= fin:
            slot_fin = current + duracion
            slots.append(
                Horario(
                    medico_id=jornada.medico_id,
                    sede_id=jornada.sede_id,
                    fecha=fecha,
                    hora_inicio=current.time(),
                    hora_fin=slot_fin.time(),
                    estado="disponible",
                )
            )
            current = slot_fin
        return slots
