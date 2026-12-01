"""
ReagendarCita — Saga de cambio de horario.

  1. Bloquear la fila de la cita y verificar dueño, estado y anticipación
  2. El horario nuevo: mismo médico; anticipación y horizonte del paciente
  3. Ocupar el horario nuevo (medical-service)
  4. Actualizar la cita + evento cita.rescheduled en el outbox, en una transacción
  5. Si falla → compensar liberando el horario NUEVO (la cita sigue en el viejo)
  6. Solo después del commit se libera el horario viejo: un fallo nunca deja al
     paciente sin ninguno de los dos
"""

from datetime import date

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from src.config.settings import settings
from src.models.cita import Cita
from src.services import event_publisher
from src.services.citas import reglas
from src.services.citas.base import MSG_HORARIO_TOMADO, CasoDeUsoCita
from src.services.citas.entrada import id_requerido


class ReagendarCita(CasoDeUsoCita):
    def ejecutar(self, cita_id: int, body: dict, afiliado_id: int | None = None, admin: bool = False) -> dict:
        nuevo_horario_id = id_requerido(body, "horario_id")

        cita = self._cita_para_modificar(cita_id, afiliado_id, accion="reagendar")
        if not admin:
            self._exigir_anticipacion(cita, accion="reagendar")

        if nuevo_horario_id == cita.horario_id:
            raise HTTPException(status_code=422, detail="Seleccione un horario distinto al actual")

        nuevo_horario = self.catalogo.get_horario(nuevo_horario_id)
        if not nuevo_horario:
            raise HTTPException(status_code=503, detail="No se pudo obtener el nuevo horario")

        # La cita conserva médico y especialidad: el horario nuevo debe ser del mismo médico
        if nuevo_horario["medico_id"] != cita.medico_id:
            raise HTTPException(status_code=422, detail="El nuevo horario debe ser con el mismo médico de la cita")

        if not admin:
            self._exigir_reglas_del_paciente(nuevo_horario)

        # Ocupar el horario nuevo
        _, err = self.catalogo.ocupar_horario(nuevo_horario_id)
        if err:
            raise HTTPException(status_code=409, detail=err)

        horario_anterior = cita.horario_id
        self._mover(cita, nuevo_horario_id, nuevo_horario)
        try:
            self.db.flush()  # aplica el cambio (y los timestamps) antes del snapshot del evento
            # Outbox: el evento cita.rescheduled se confirma JUNTO con el cambio
            event_publisher.cita_rescheduled(self.db, cita.to_dict())
            self.repo.commit()
        except Exception as exc:
            # Compensación: la cita sigue apuntando al horario viejo; se libera el nuevo
            self.repo.rollback()
            self.catalogo.liberar_horario(nuevo_horario_id)
            if isinstance(exc, IntegrityError):
                raise HTTPException(status_code=409, detail=MSG_HORARIO_TOMADO) from exc
            raise HTTPException(status_code=500, detail="Error al reagendar la cita") from exc

        self.catalogo.liberar_horario(horario_anterior)
        return cita.to_dict()

    def _exigir_reglas_del_paciente(self, horario: dict) -> None:
        """
        La misma regla de anticipación que al agendar, ahora sobre el horario NUEVO
        (antes solo se revisaba la cita actual), y el horizonte CITAS_DIAS_MAXIMOS_REAGENDAR.
        """
        inicio = reglas.inicio_cita(date.fromisoformat(horario["fecha"]), reglas.hora(horario["hora_inicio"]))
        if inicio - reglas.ahora() < reglas.anticipacion_minima():
            self.repo.rollback()  # libera el bloqueo de la fila de la cita
            raise HTTPException(
                status_code=422,
                detail=f"El nuevo horario debe ser con al menos {reglas.texto_anticipacion()} de anticipación",
            )
        dias = settings.CITAS_DIAS_MAXIMOS_REAGENDAR
        if reglas.excede_horizonte(inicio.date(), dias):
            self.repo.rollback()
            raise HTTPException(status_code=422, detail=f"Solo se puede reagendar hasta {dias} días adelante")

    def _mover(self, cita: Cita, horario_id: int, horario: dict) -> None:
        cita.horario_id = horario_id
        cita.fecha = date.fromisoformat(horario["fecha"])
        cita.hora_inicio = reglas.hora(horario["hora_inicio"])
        cita.hora_fin = reglas.hora(horario["hora_fin"])
        if horario["sede_id"] != cita.sede_id:
            sede = self.catalogo.get_sede(horario["sede_id"])
            cita.sede_nombre = (sede or {}).get("nombre") or ""
        cita.sede_id = horario["sede_id"]
        cita.reagendamientos = (cita.reagendamientos or 0) + 1
        reglas.preparar_recordatorio(cita)  # nueva fecha → nuevo recordatorio (si aún no es inminente)
