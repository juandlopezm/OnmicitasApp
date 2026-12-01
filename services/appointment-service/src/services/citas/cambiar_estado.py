"""CambiarEstadoCita — el administrador marca atendida, no asistió, confirmada… o cancela."""

from fastapi import HTTPException

from src.models.cita import ESTADOS_VALIDOS
from src.services.citas.base import CasoDeUsoCita


class CambiarEstadoCita(CasoDeUsoCita):
    def ejecutar(self, cita_id: int, nuevo_estado) -> dict:
        if nuevo_estado not in ESTADOS_VALIDOS:
            permitidos = ", ".join(sorted(ESTADOS_VALIDOS))
            raise HTTPException(status_code=422, detail=f"Estado inválido. Valores permitidos: {permitidos}")

        cita = self.repo.find_by_id_for_update(cita_id)
        if not cita:
            raise HTTPException(status_code=404, detail="Cita no encontrada")

        if cita.estado == nuevo_estado:
            self.repo.rollback()  # libera el bloqueo de la fila
            return cita.to_dict()

        # Una cita cancelada ya devolvió su horario; revivirla podría duplicar la reserva
        if cita.estado == "cancelada":
            self.repo.rollback()
            raise HTTPException(
                status_code=409, detail="Una cita cancelada no puede cambiar de estado. Agende una nueva cita.",
            )

        if nuevo_estado == "cancelada":
            return self._confirmar_cancelacion(cita)

        cita.estado = nuevo_estado
        self.repo.commit()
        return cita.to_dict()
