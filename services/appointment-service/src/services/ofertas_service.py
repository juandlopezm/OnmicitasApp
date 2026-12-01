"""
Ofertas de cupo (ADR-0002): ver, aceptar y rechazar con el enlace de un solo uso.

Aceptar:
  - bloquea la oferta (FOR UPDATE) y verifica que siga pendiente y a tiempo;
  - marca oferta "aceptada" y solicitud "atendida" en la MISMA sesión en que
    SchedulingService.agendar crea la cita: la cita, su evento cita.created y el
    cambio de la oferta se confirman juntos o no se confirma nada;
  - es idempotente: aceptar dos veces la misma oferta devuelve la misma cita.
Si la Saga falla, se decide con el estado real (no con el texto del error):
  - el paciente ya tiene cita activa en la especialidad → se cierra la solicitud;
  - el cupo lo tomó otro → se anula esta oferta (la solicitud sigue esperando);
  - medical-service no responde → la oferta queda pendiente para reintentar.
"""

import logging
from datetime import datetime, timezone
from typing import Callable

from fastapi import HTTPException
from sqlalchemy.orm import Session

from src.models.lista_espera import OfertaCupo, SolicitudEspera
from src.repositories.lista_espera_repository import ListaEsperaRepository
from src.schemas_lista_espera import CupoAceptado, OfertaPublica
from src.services.asignador import hash_token
from src.services.scheduling_service import SchedulingService

logger = logging.getLogger(__name__)

MENSAJES_NO_PENDIENTE = {
    "rechazada": "Ya rechazaste esta oferta.",
    "vencida": "Esta oferta venció. Seguimos buscando un cupo para ti.",
    "anulada": "Este cupo ya no está disponible. Seguimos buscando otro para ti.",
}


def _ahora_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class OfertasService:
    def __init__(self, db: Session, reloj: Callable[[], datetime] = _ahora_utc):
        """reloj: ahora en UTC sin zona (inyectable para pruebas)."""
        self.db = db
        self.repo = ListaEsperaRepository(db)
        self.reloj = reloj

    # ── Ver ───────────────────────────────────────────────────────────────────

    def ver(self, token: str) -> OfertaPublica:
        oferta = self._oferta(token)
        solicitud = self.db.get(SolicitudEspera, oferta.solicitud_id)
        estado = oferta.estado
        if estado == "pendiente" and self.reloj() >= oferta.vence_en:
            estado = "vencida"  # el asignador la marcará en su próxima vuelta
        primer_nombre = (solicitud.paciente_nombre or "").split(" ")[0] or "Paciente"
        return OfertaPublica(
            estado=estado, paciente=primer_nombre, especialidad=solicitud.especialidad_nombre,
            medico=oferta.medico_nombre, sede=oferta.sede_nombre, fecha=oferta.fecha,
            hora_inicio=oferta.hora_inicio.strftime("%H:%M"), vence_en=oferta.vence_en,
            cita_id=oferta.cita_id,
        )

    # ── Aceptar ───────────────────────────────────────────────────────────────

    def aceptar(self, token: str) -> CupoAceptado:
        oferta = self._oferta(token, para_actualizar=True)
        if oferta.estado == "aceptada":  # doble clic / reintento: misma respuesta
            self.db.rollback()
            return self._resumen(oferta)
        self._exigir_pendiente(oferta)

        solicitud = self.repo.solicitud(oferta.solicitud_id, para_actualizar=True)
        if solicitud.estado != "activa":
            oferta.estado = "anulada"
            self.db.commit()
            raise HTTPException(status_code=409, detail="Tu solicitud en la lista de espera ya no está activa.")

        oferta.estado, oferta.respondida_en = "aceptada", self.reloj()
        solicitud.estado, solicitud.motivo_cierre = "atendida", "Aceptó un cupo ofrecido"
        self.db.flush()

        try:
            # La oferta ya aplicó su propia anticipación (LISTA_ESPERA_ANTICIPACION_MIN_HORAS):
            # se agenda sin las reglas de anticipación y horizonte del paciente.
            cita = SchedulingService(self.db).agendar(
                solicitud.afiliado_id,
                {"horario_id": oferta.horario_id, "beneficiario_id": solicitud.beneficiario_id,
                 "especialidad_id": solicitud.especialidad_id, "canal": "lista_espera"},
                admin=True,
            )
        except HTTPException as error:
            self.db.rollback()  # la oferta y la solicitud vuelven a como estaban
            self._despues_de_fallar(oferta.id, error)
            raise

        oferta.cita_id = solicitud.cita_id = cita["id"]
        # Las demás personas a las que se ofreció este cupo ya no pueden tomarlo
        self.repo.anular_pendientes(horario_id=oferta.horario_id, excepto_id=oferta.id)
        self.db.commit()
        return self._resumen(oferta)

    def _despues_de_fallar(self, oferta_id: int, error: HTTPException) -> None:
        """Decide qué pasó con el estado real y deja la oferta / solicitud coherentes."""
        if error.status_code >= 500:
            return  # servicio caído: la oferta sigue pendiente para reintentar
        oferta = self.db.get(OfertaCupo, oferta_id)
        solicitud = self.db.get(SolicitudEspera, oferta.solicitud_id)
        if self.repo.tiene_cita_activa(solicitud.afiliado_id, solicitud.beneficiario_id, solicitud.especialidad_id):
            solicitud.estado = "cerrada"
            solicitud.motivo_cierre = "El paciente ya tiene una cita activa en la especialidad"
            self.repo.anular_pendientes(solicitud_id=solicitud.id)
        else:
            oferta.estado = "anulada"  # el cupo lo tomó otra persona
        self.db.commit()
        if error.status_code == 409 and solicitud.estado == "activa":
            error.detail = "Otra persona tomó este cupo primero. Seguimos buscando otro para ti."

    # ── Rechazar ──────────────────────────────────────────────────────────────

    def rechazar(self, token: str) -> None:
        oferta = self._oferta(token, para_actualizar=True)
        if oferta.estado == "rechazada":  # idempotente
            self.db.rollback()
            return
        self._exigir_pendiente(oferta)
        oferta.estado, oferta.respondida_en = "rechazada", self.reloj()
        self.db.commit()  # la solicitud sigue activa: se le ofrecerán otros cupos

    # ── Apoyo ─────────────────────────────────────────────────────────────────

    def _oferta(self, token: str, para_actualizar: bool = False) -> OfertaCupo:
        oferta = self.repo.oferta_por_token(hash_token(token), para_actualizar)
        if oferta is None:
            raise HTTPException(status_code=404, detail="La oferta no existe o el enlace no es válido.")
        return oferta

    def _exigir_pendiente(self, oferta: OfertaCupo) -> None:
        if oferta.estado == "pendiente" and self.reloj() >= oferta.vence_en:
            oferta.estado = "vencida"
            self.db.commit()
        if oferta.estado != "pendiente":
            estado = oferta.estado
            self.db.rollback()
            detalle = MENSAJES_NO_PENDIENTE.get(estado, "Esta oferta ya no está disponible.")
            raise HTTPException(status_code=409, detail=detalle)

    @staticmethod
    def _resumen(oferta: OfertaCupo) -> CupoAceptado:
        return CupoAceptado(
            cita_id=oferta.cita_id, fecha=oferta.fecha, hora_inicio=oferta.hora_inicio.strftime("%H:%M"),
            medico=oferta.medico_nombre, sede=oferta.sede_nombre,
        )
