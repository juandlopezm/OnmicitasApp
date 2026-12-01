"""
Asignador de la lista de espera (ADR-0002): busca cupos libres y los ofrece.

Corre cada LISTA_ESPERA_INTERVALO_S en UNA sola réplica (candado sobre la fila
de control con SKIP LOCKED). En cada vuelta, en una sola transacción:

  1. vence ofertas pasadas de tiempo y solicitudes cuyo rango terminó;
  2. cierra solicitudes de pacientes que ya agendaron por su cuenta;
  3. por especialidad con gente esperando, pide a medical-service los horarios
     libres (UNA llamada por especialidad, no por paciente) y reparte ofertas
     por prioridad y antigüedad, hasta N pendientes por horario;
  4. cada oferta registra el evento cita.cupo_ofrecido en el outbox.

Dependencias inyectadas (inversión de dependencias): el catálogo de cupos y el
reloj llegan por constructor; por defecto, medical-service y la hora de Bogotá.
"""

import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable, Protocol

from sqlalchemy.orm import Session

from src.clients import medical_client
from src.config.settings import settings
from src.models.lista_espera import TAREA_ASIGNADOR, OfertaCupo, SolicitudEspera
from src.repositories.lista_espera_repository import ListaEsperaRepository
from src.services import event_publisher
from src.services import scheduling_service as agenda
from src.services.scheduling_service import ZONA_HORARIA

logger = logging.getLogger(__name__)
# La oferta vence a más tardar este tiempo antes de que empiece la cita
MARGEN_ANTES_DE_LA_CITA = timedelta(minutes=15)


class CatalogoCupos(Protocol):
    """Lo que el asignador necesita de medical-service (el módulo medical_client lo cumple)."""

    def get_disponibilidad(self, especialidad_id: int, desde: date, hasta: date, desde_momento: datetime,
                           medico_id: int | None = None, sede_id: int | None = None) -> list[dict] | None: ...

    def get_sede(self, sede_id: int) -> dict | None: ...


@dataclass
class ResumenCiclo:
    ejecutado: bool
    ofertas_vencidas: int = 0
    solicitudes_vencidas: int = 0
    solicitudes_cerradas: int = 0
    ofertas_creadas: int = 0


def nuevo_token() -> tuple[str, str]:
    """(token para el enlace, su SHA-256 para la base). 256 bits aleatorios."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def utc_sin_zona(momento: datetime) -> datetime:
    """Los timestamps de auditoría se guardan en UTC sin zona."""
    return momento.astimezone(timezone.utc).replace(tzinfo=None)


def _hora(valor) -> time:
    return valor if isinstance(valor, time) else time.fromisoformat(valor)


class Asignador:
    def __init__(self, db: Session, catalogo: CatalogoCupos = medical_client,
                 reloj: Callable[[], datetime] = lambda: agenda.ahora()):
        self.db = db
        self.repo = ListaEsperaRepository(db)
        self.catalogo = catalogo
        self.reloj = reloj

    def ejecutar(self) -> ResumenCiclo:
        tarea = self.repo.tomar_tarea(TAREA_ASIGNADOR)
        if tarea is None:  # otra réplica está en su vuelta
            self.db.rollback()
            return ResumenCiclo(ejecutado=False)

        ahora = self.reloj()
        ahora_utc = utc_sin_zona(ahora)
        resumen = ResumenCiclo(
            ejecutado=True,
            ofertas_vencidas=self.repo.vencer_ofertas(ahora_utc),
            solicitudes_vencidas=self.repo.vencer_solicitudes(ahora.date()),
            solicitudes_cerradas=self.repo.cerrar_si_ya_tienen_cita(),
        )

        reservable_desde = ahora + timedelta(hours=settings.LISTA_ESPERA_ANTICIPACION_MIN_HORAS)
        sedes: dict[int, str] = {}  # caché de nombres de sede por vuelta
        for especialidad_id, desde, hasta in self.repo.especialidades_en_espera():
            candidatas = self.repo.candidatas(especialidad_id)
            if not candidatas:
                continue
            libres = self.catalogo.get_disponibilidad(
                especialidad_id, max(desde, reservable_desde.date()), hasta, reservable_desde,
            )
            if libres is None:
                logger.warning("[ListaEspera] medical-service no respondió para la especialidad %s; "
                               "se reintenta en la próxima vuelta", especialidad_id)
                continue
            resumen.ofertas_creadas += self._repartir(candidatas, libres, ahora, ahora_utc, sedes)

        tarea.ultima_ejecucion = ahora_utc
        self.db.commit()
        if resumen.ofertas_creadas or resumen.ofertas_vencidas or resumen.solicitudes_cerradas:
            logger.info("[ListaEspera] %s", resumen)
        return resumen

    def _repartir(self, candidatas: list[SolicitudEspera], libres: list[dict], ahora: datetime,
                  ahora_utc: datetime, sedes: dict[int, str]) -> int:
        """Horarios del más próximo al más lejano; para cada uno, candidatas en orden de atención."""
        horario_ids = [h["id"] for h in libres]
        pendientes = self.repo.pendientes_por_horario(horario_ids)
        ya_ofrecidos = self.repo.ya_ofrecidos([s.id for s in candidatas], horario_ids)
        con_oferta: set[int] = set()  # cada solicitud recibe como mucho una oferta por vuelta
        creadas = 0
        for horario in libres:
            cupos = settings.LISTA_ESPERA_OFERTAS_SIMULTANEAS - pendientes.get(horario["id"], 0)
            fecha = date.fromisoformat(horario["fecha"])
            for solicitud in candidatas:
                if cupos <= 0:
                    break
                if solicitud.id in con_oferta or (solicitud.id, horario["id"]) in ya_ofrecidos:
                    continue
                if not self._compatible(solicitud, horario, fecha):
                    continue
                self._ofrecer(solicitud, horario, fecha, ahora, ahora_utc, sedes)
                con_oferta.add(solicitud.id)
                cupos -= 1
                creadas += 1
        return creadas

    @staticmethod
    def _compatible(solicitud: SolicitudEspera, horario: dict, fecha: date) -> bool:
        return (
            solicitud.desde <= fecha <= solicitud.hasta
            and (solicitud.medico_id is None or solicitud.medico_id == horario["medico_id"])
            and (solicitud.sede_id is None or solicitud.sede_id == horario["sede_id"])
        )

    def _ofrecer(self, solicitud: SolicitudEspera, horario: dict, fecha: date, ahora: datetime,
                 ahora_utc: datetime, sedes: dict[int, str]) -> OfertaCupo:
        inicio = datetime.combine(fecha, _hora(horario["hora_inicio"]), tzinfo=ZONA_HORARIA)
        vence = min(ahora_utc + timedelta(minutes=settings.LISTA_ESPERA_MINUTOS_OFERTA),
                    utc_sin_zona(inicio - MARGEN_ANTES_DE_LA_CITA))
        token, token_hash = nuevo_token()
        oferta = OfertaCupo(
            solicitud_id=solicitud.id, horario_id=horario["id"], token_hash=token_hash,
            fecha=fecha, hora_inicio=_hora(horario["hora_inicio"]), hora_fin=_hora(horario["hora_fin"]),
            medico_id=horario["medico_id"], medico_nombre=horario.get("medico_nombre"),
            sede_id=horario["sede_id"], sede_nombre=self._sede(horario["sede_id"], sedes),
            enviada_en=ahora_utc, vence_en=vence,
        )
        self.db.add(oferta)
        self.db.flush()  # id de la oferta para el evento
        vence_local = vence.replace(tzinfo=timezone.utc).astimezone(ZONA_HORARIA)
        event_publisher.cita_cupo_ofrecido(self.db, {
            "id": oferta.id,
            "oferta_id": oferta.id,
            "solicitud_id": solicitud.id,
            "afiliado_id": solicitud.afiliado_id,        # se avisa al titular de la cuenta
            "beneficiario_id": solicitud.beneficiario_id,
            "paciente_nombre": solicitud.paciente_nombre,
            "especialidad_nombre": solicitud.especialidad_nombre,
            "medico_nombre": oferta.medico_nombre,
            "sede_nombre": oferta.sede_nombre,
            "fecha": str(fecha),
            "hora_inicio": str(oferta.hora_inicio),
            "hora_fin": str(oferta.hora_fin),
            "oferta_url": f"{settings.APP_PUBLIC_URL}/oferta/{token}",
            "oferta_vence_en": vence.isoformat() + "Z",
            "oferta_vence_hora": vence_local.strftime("%H:%M"),
        })
        return oferta

    def _sede(self, sede_id: int, cache: dict[int, str]) -> str:
        if sede_id not in cache:
            sede = self.catalogo.get_sede(sede_id)
            cache[sede_id] = (sede or {}).get("nombre") or ""
        return cache[sede_id]


def ejecutar_ciclo(db: Session) -> ResumenCiclo:
    """Punto de entrada de la tarea periódica (app.lifespan)."""
    return Asignador(db).ejecutar()
