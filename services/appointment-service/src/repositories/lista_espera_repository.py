"""Consultas de la lista de espera (ADR-0002). Sin reglas de negocio: eso está en los servicios."""

from datetime import date, datetime

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.orm import Session

from src.models.cita import ESTADOS_ACTIVOS, Cita
from src.models.lista_espera import OfertaCupo, SolicitudEspera, TareaControl
from src.paginacion import filtro_texto, paginar


def _misma_persona_con_cita_activa():
    """EXISTS: el paciente de la solicitud ya tiene una cita activa en esa especialidad."""
    return exists().where(
        Cita.especialidad_id == SolicitudEspera.especialidad_id,
        Cita.estado.in_(ESTADOS_ACTIVOS),
        or_(
            and_(SolicitudEspera.beneficiario_id.is_(None),
                 Cita.afiliado_id == SolicitudEspera.afiliado_id, Cita.beneficiario_id.is_(None)),
            and_(SolicitudEspera.beneficiario_id.isnot(None),
                 Cita.beneficiario_id == SolicitudEspera.beneficiario_id),
        ),
    )


class ListaEsperaRepository:
    def __init__(self, db: Session):
        self.db = db

    # ── Solicitudes ───────────────────────────────────────────────────────────

    def solicitud(self, solicitud_id: int, para_actualizar: bool = False) -> SolicitudEspera | None:
        consulta = self.db.query(SolicitudEspera).filter(SolicitudEspera.id == solicitud_id)
        return (consulta.with_for_update() if para_actualizar else consulta).first()

    def de_afiliado(self, afiliado_id: int) -> list[SolicitudEspera]:
        return (
            self.db.query(SolicitudEspera)
            .filter(SolicitudEspera.afiliado_id == afiliado_id)
            .order_by(SolicitudEspera.estado != "activa", SolicitudEspera.creado_en.desc())
            .all()
        )

    def buscar(self, estado: str | None, especialidad_id: int | None, texto: str | None,
               pagina: int | None, limite: int | None) -> tuple[list[SolicitudEspera], int]:
        consulta = self.db.query(SolicitudEspera)
        if estado:
            consulta = consulta.filter(SolicitudEspera.estado == estado)
        if especialidad_id:
            consulta = consulta.filter(SolicitudEspera.especialidad_id == especialidad_id)
        consulta = consulta.filter(*filtro_texto(texto, [SolicitudEspera.paciente_nombre]))
        # Primero las activas, por prioridad y antigüedad (el orden en que se atienden)
        consulta = consulta.order_by(
            SolicitudEspera.estado != "activa", SolicitudEspera.prioridad.desc(), SolicitudEspera.creado_en,
        )
        return paginar(consulta, pagina, limite)

    def tiene_cita_activa(self, afiliado_id: int, beneficiario_id: int | None, especialidad_id: int) -> bool:
        condicion = (
            Cita.beneficiario_id == beneficiario_id if beneficiario_id is not None
            else and_(Cita.afiliado_id == afiliado_id, Cita.beneficiario_id.is_(None))
        )
        return self.db.query(
            exists().where(condicion, Cita.especialidad_id == especialidad_id, Cita.estado.in_(ESTADOS_ACTIVOS))
        ).scalar()

    def vencer_solicitudes(self, hoy: date) -> int:
        """Activas cuyo rango ya terminó."""
        resultado = self.db.execute(
            update(SolicitudEspera)
            .where(SolicitudEspera.estado == "activa", SolicitudEspera.hasta < hoy)
            .values(estado="vencida", motivo_cierre="Terminó el rango de fechas sin cupo")
            .execution_options(synchronize_session=False)
        )
        return resultado.rowcount or 0

    def cerrar_si_ya_tienen_cita(self) -> int:
        """Activas cuyo paciente ya agendó por su cuenta en esa especialidad."""
        resultado = self.db.execute(
            update(SolicitudEspera)
            .where(SolicitudEspera.estado == "activa", _misma_persona_con_cita_activa())
            .values(estado="cerrada", motivo_cierre="El paciente ya tiene una cita activa en la especialidad")
            .execution_options(synchronize_session=False)
        )
        return resultado.rowcount or 0

    def especialidades_en_espera(self) -> list[tuple[int, date, date]]:
        """(especialidad, primera fecha pedida, última fecha pedida) con solicitudes activas."""
        return (
            self.db.query(SolicitudEspera.especialidad_id, func.min(SolicitudEspera.desde),
                          func.max(SolicitudEspera.hasta))
            .filter(SolicitudEspera.estado == "activa")
            .group_by(SolicitudEspera.especialidad_id)
            .all()
        )

    def candidatas(self, especialidad_id: int) -> list[SolicitudEspera]:
        """Activas de la especialidad SIN oferta pendiente, en el orden en que se atienden."""
        con_pendiente = select(OfertaCupo.solicitud_id).where(OfertaCupo.estado == "pendiente")
        return (
            self.db.query(SolicitudEspera)
            .filter(
                SolicitudEspera.estado == "activa",
                SolicitudEspera.especialidad_id == especialidad_id,
                SolicitudEspera.id.not_in(con_pendiente),
            )
            .order_by(SolicitudEspera.prioridad.desc(), SolicitudEspera.creado_en, SolicitudEspera.id)
            .all()
        )

    # ── Ofertas ───────────────────────────────────────────────────────────────

    def oferta_por_token(self, token_hash: str, para_actualizar: bool = False) -> OfertaCupo | None:
        consulta = self.db.query(OfertaCupo).filter(OfertaCupo.token_hash == token_hash)
        return (consulta.with_for_update() if para_actualizar else consulta).first()

    def ofertas_de(self, solicitud_id: int) -> list[OfertaCupo]:
        return (
            self.db.query(OfertaCupo).filter(OfertaCupo.solicitud_id == solicitud_id)
            .order_by(OfertaCupo.enviada_en.desc()).all()
        )

    def pendientes_por_horario(self, horario_ids: list[int]) -> dict[int, int]:
        if not horario_ids:
            return {}
        filas = (
            self.db.query(OfertaCupo.horario_id, func.count())
            .filter(OfertaCupo.estado == "pendiente", OfertaCupo.horario_id.in_(horario_ids))
            .group_by(OfertaCupo.horario_id).all()
        )
        return dict(filas)

    def ya_ofrecidos(self, solicitud_ids: list[int], horario_ids: list[int]) -> set[tuple[int, int]]:
        """Pares (solicitud, horario) ya ofrecidos alguna vez: no se repiten."""
        if not solicitud_ids or not horario_ids:
            return set()
        filas = (
            self.db.query(OfertaCupo.solicitud_id, OfertaCupo.horario_id)
            .filter(OfertaCupo.solicitud_id.in_(solicitud_ids), OfertaCupo.horario_id.in_(horario_ids))
            .all()
        )
        return {(s, h) for s, h in filas}

    def vencer_ofertas(self, ahora_utc: datetime) -> int:
        resultado = self.db.execute(
            update(OfertaCupo)
            .where(OfertaCupo.estado == "pendiente", OfertaCupo.vence_en <= ahora_utc)
            .values(estado="vencida")
            .execution_options(synchronize_session=False)
        )
        return resultado.rowcount or 0

    def anular_pendientes(self, *, horario_id: int | None = None, solicitud_id: int | None = None,
                          excepto_id: int | None = None) -> int:
        condiciones = [OfertaCupo.estado == "pendiente"]
        if horario_id is not None:
            condiciones.append(OfertaCupo.horario_id == horario_id)
        if solicitud_id is not None:
            condiciones.append(OfertaCupo.solicitud_id == solicitud_id)
        if excepto_id is not None:
            condiciones.append(OfertaCupo.id != excepto_id)
        resultado = self.db.execute(
            update(OfertaCupo).where(*condiciones).values(estado="anulada")
            .execution_options(synchronize_session=False)
        )
        return resultado.rowcount or 0

    # ── Control de réplica única ──────────────────────────────────────────────

    def tomar_tarea(self, nombre: str) -> TareaControl | None:
        """
        Bloquea la fila de control de la tarea sin esperar. None = otra réplica la
        está ejecutando (o la fila no existe): esta réplica salta la vuelta.
        """
        return (
            self.db.query(TareaControl).filter(TareaControl.nombre == nombre)
            .with_for_update(skip_locked=True).first()
        )
