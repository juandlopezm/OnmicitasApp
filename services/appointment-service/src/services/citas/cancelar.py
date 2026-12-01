"""CancelarCita — cancela una cita activa y libera su horario."""

from src.services.citas.base import CasoDeUsoCita


class CancelarCita(CasoDeUsoCita):
    def ejecutar(self, cita_id: int, afiliado_id: int | None = None, admin: bool = False) -> dict:
        """
        afiliado_id: el paciente cancela la suya (se verifica que sea el dueño).
        admin=True: sin la anticipación mínima del paciente.
        """
        cita = self._cita_para_modificar(cita_id, afiliado_id, accion="cancelar")
        if not admin:
            self._exigir_anticipacion(cita, accion="cancelar")
        return self._confirmar_cancelacion(cita)
