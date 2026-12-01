"""
Base de los casos de uso de citas: dependencias inyectadas y las operaciones
que comparten (bloquear una cita para modificarla, exigir la anticipación del
paciente, confirmar una cancelación).

Solo las citas en un estado activo (ESTADOS_ACTIVOS) ocupan un horario: cancelar
y reagendar se rechazan en cualquier otro estado, así un horario nunca se libera
dos veces.
"""

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.clients import medical_client, user_client
from src.models.cita import ESTADOS_ACTIVOS, Cita
from src.repositories.cita_repository import CitaRepository
from src.services import event_publisher
from src.services.citas import reglas
from src.services.citas.puertos import CatalogoMedico, DirectorioUsuarios

MSG_HORARIO_TOMADO = "El horario seleccionado ya está asignado a otra cita"


def es_conflicto_de_horario(exc: IntegrityError) -> bool:
    """True si el índice único violado es el de horario_id (y no el de especialidad)."""
    return "horario" in str(exc.orig).lower()


class CasoDeUsoCita:
    def __init__(self, db: Session, catalogo: CatalogoMedico = medical_client,
                 directorio: DirectorioUsuarios = user_client):
        self.db = db
        self.repo = CitaRepository(db)
        self.catalogo = catalogo
        self.directorio = directorio

    def _cita_para_modificar(self, cita_id: int, afiliado_id: int | None, accion: str) -> Cita:
        """Carga la cita con bloqueo de fila y verifica dueño y estado activo."""
        cita = self.repo.find_by_id_for_update(cita_id)
        if not cita:
            raise HTTPException(status_code=404, detail="Cita no encontrada")

        if afiliado_id is not None and cita.afiliado_id != afiliado_id:
            self.repo.rollback()
            raise HTTPException(status_code=403, detail=f"No puedes {accion} una cita de otro afiliado")

        if cita.estado not in ESTADOS_ACTIVOS:
            estado = cita.estado
            self.repo.rollback()
            raise HTTPException(
                status_code=409, detail=f"No se puede {accion} una cita en estado '{estado}'"
            )
        return cita

    def _exigir_anticipacion(self, cita: Cita, accion: str) -> None:
        """CITAS_ANTICIPACION_HORAS sobre la cita actual (el administrador no la tiene)."""
        if reglas.inicio_cita(cita.fecha, cita.hora_inicio) - reglas.ahora() < reglas.anticipacion_minima():
            self.repo.rollback()
            raise HTTPException(
                status_code=422,
                detail=f"Solo se puede {accion} con al menos {reglas.texto_anticipacion()} de anticipación",
            )

    def _confirmar_cancelacion(self, cita: Cita) -> dict:
        cita.estado = "cancelada"
        cita.cancelada_en = datetime.now(timezone.utc)  # dashboard: con cuánta anticipación se cancela
        self.db.flush()
        # Outbox: el evento cita.cancelled se confirma JUNTO con el cambio
        event_publisher.cita_cancelled(self.db, cita.to_dict())
        self.repo.commit()

        # Liberar el horario (best-effort)
        self.catalogo.liberar_horario(cita.horario_id)
        return cita.to_dict()
