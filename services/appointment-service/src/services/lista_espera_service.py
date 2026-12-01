"""Solicitudes de la lista de espera: anotarse, consultar, cancelar y priorizar (ADR-0002)."""

from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.clients import medical_client
from src.config.settings import settings
from src.models.lista_espera import OfertaCupo, SolicitudEspera
from src.repositories.lista_espera_repository import ListaEsperaRepository
from src.schemas_lista_espera import SolicitudCrear
from src.services import scheduling_service as agenda
from src.services.scheduling_service import validar_paciente


def _nombre(persona: dict) -> str:
    return f"{persona.get('nombres', '')} {persona.get('apellidos', '')}".strip()


class ListaEsperaService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ListaEsperaRepository(db)

    # ── Anotarse ──────────────────────────────────────────────────────────────

    def crear(self, afiliado_id: int, datos: SolicitudCrear, *, prioridad: int = 0,
              creado_por: str = "paciente") -> SolicitudEspera:
        hoy = agenda.ahora().date()
        if datos.desde < hoy:
            raise HTTPException(status_code=422, detail="La fecha 'desde' no puede ser anterior a hoy")
        limite = hoy + timedelta(days=settings.LISTA_ESPERA_DIAS_MAXIMOS)
        if datos.hasta > limite:
            raise HTTPException(
                status_code=422,
                detail=f"El rango puede llegar hasta {settings.LISTA_ESPERA_DIAS_MAXIMOS} días adelante",
            )

        afiliado, beneficiario = validar_paciente(afiliado_id, datos.beneficiario_id)

        especialidad = medical_client.get_especialidad(datos.especialidad_id)
        if especialidad is None:
            raise HTTPException(status_code=503, detail="No se pudo verificar la especialidad. Intente más tarde.")
        if especialidad.get("activa") is False:
            raise HTTPException(status_code=422, detail="La especialidad no está disponible")

        medico_nombre = None
        if datos.medico_id is not None:
            medico = medical_client.get_medico(datos.medico_id)
            if medico is None:
                raise HTTPException(status_code=503, detail="No se pudo verificar el médico. Intente más tarde.")
            if medico.get("especialidad_id") != datos.especialidad_id:
                raise HTTPException(status_code=422, detail="El médico elegido no atiende esa especialidad")
            if not medico.get("activo", True):
                raise HTTPException(status_code=422, detail="El médico elegido no está disponible")
            medico_nombre = _nombre(medico)

        sede_nombre = None
        if datos.sede_id is not None:
            sede = medical_client.get_sede(datos.sede_id)
            if sede is None:
                raise HTTPException(status_code=503, detail="No se pudo verificar la sede. Intente más tarde.")
            sede_nombre = sede.get("nombre")

        if self.repo.tiene_cita_activa(afiliado_id, datos.beneficiario_id, datos.especialidad_id):
            raise HTTPException(
                status_code=409,
                detail="Ya tiene una cita activa en esta especialidad: no necesita la lista de espera",
            )

        solicitud = SolicitudEspera(
            afiliado_id=afiliado_id,
            beneficiario_id=datos.beneficiario_id,
            paciente_nombre=_nombre(beneficiario or afiliado),
            especialidad_id=datos.especialidad_id,
            especialidad_nombre=especialidad.get("nombre"),
            medico_id=datos.medico_id,
            medico_nombre=medico_nombre,
            sede_id=datos.sede_id,
            sede_nombre=sede_nombre,
            desde=datos.desde,
            hasta=datos.hasta,
            prioridad=prioridad,
            creado_por=creado_por,
        )
        self.db.add(solicitud)
        try:
            self.db.commit()
        except IntegrityError:
            # Índice único: ya hay una solicitud activa de este paciente en la especialidad
            self.db.rollback()
            raise HTTPException(status_code=409, detail="Ya está en la lista de espera de esta especialidad")
        self.db.refresh(solicitud)
        return solicitud

    # ── Consultar ─────────────────────────────────────────────────────────────

    def de_afiliado(self, afiliado_id: int) -> list[SolicitudEspera]:
        return self.repo.de_afiliado(afiliado_id)

    def buscar(self, estado, especialidad_id, texto, pagina, limite) -> tuple[list[SolicitudEspera], int]:
        return self.repo.buscar(estado, especialidad_id, texto, pagina, limite)

    def ofertas_de(self, solicitud_id: int) -> list[OfertaCupo]:
        self._obtener(solicitud_id)
        return self.repo.ofertas_de(solicitud_id)

    # ── Cambios ───────────────────────────────────────────────────────────────

    def cancelar(self, solicitud_id: int, afiliado_id: int | None = None) -> SolicitudEspera:
        """afiliado_id = el paciente cancela la suya; None = lo hace el administrador."""
        solicitud = self._obtener(solicitud_id, afiliado_id, para_actualizar=True)
        self._exigir_activa(solicitud)
        solicitud.estado = "cancelada"
        solicitud.motivo_cierre = "Cancelada por el paciente" if afiliado_id else "Cancelada por el administrador"
        self.repo.anular_pendientes(solicitud_id=solicitud.id)
        self.db.commit()
        return solicitud

    def cambiar_prioridad(self, solicitud_id: int, prioridad: int) -> SolicitudEspera:
        solicitud = self._obtener(solicitud_id, para_actualizar=True)
        self._exigir_activa(solicitud)
        solicitud.prioridad = prioridad
        self.db.commit()
        return solicitud

    def _obtener(self, solicitud_id: int, afiliado_id: int | None = None,
                 para_actualizar: bool = False) -> SolicitudEspera:
        solicitud = self.repo.solicitud(solicitud_id, para_actualizar)
        # La de otro afiliado responde igual que una inexistente: no revela que existe
        if solicitud is None or (afiliado_id is not None and solicitud.afiliado_id != afiliado_id):
            self.db.rollback()
            raise HTTPException(status_code=404, detail="Solicitud no encontrada")
        return solicitud

    def _exigir_activa(self, solicitud: SolicitudEspera) -> None:
        if solicitud.estado != "activa":
            estado = solicitud.estado
            self.db.rollback()
            raise HTTPException(status_code=409, detail=f"La solicitud ya está {estado}")
