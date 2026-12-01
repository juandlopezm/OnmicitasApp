"""
SchedulingService — Saga pattern for appointment scheduling.

Saga steps (agendar):
  1. Validate afiliado (and beneficiario ownership) → user-service (Circuit Breaker)
  2. Get horario + médico + sede → medical-service (source of truth for
     especialidad and snapshot names; client-sent values are not trusted)
  3. Lock horario → medical-service PATCH /internal/horarios/{id}/ocupar (SELECT FOR UPDATE)
  4. INSERT cita
  5. If INSERT fails → compensate: liberar horario
  6. Publish cita.created to RabbitMQ (best-effort)

Only citas in an active state (ESTADOS_ACTIVOS) hold a horario; cancel and
reschedule are rejected for any other state so a horario is never released twice.
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi import HTTPException

from src.models.cita import Cita, ESTADOS_ACTIVOS, ESTADOS_VALIDOS
from src.repositories.cita_repository import CitaRepository
from src.clients import medical_client, user_client
from src.config.settings import settings
from src.services import event_publisher


def id_requerido(body: dict, campo: str) -> int:
    valor = id_opcional(body, campo)
    if valor is None:
        raise HTTPException(status_code=422, detail=f"El campo '{campo}' es obligatorio")
    return valor


def id_opcional(body: dict, campo: str) -> int | None:
    valor = body.get(campo)
    if valor is None or valor == "":
        return None
    if isinstance(valor, bool):
        raise HTTPException(status_code=422, detail=f"El campo '{campo}' debe ser numérico")
    try:
        return int(valor)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"El campo '{campo}' debe ser numérico")


# Horarios y citas guardan fecha/hora LOCAL (sin zona): se interpretan en esta zona.
ZONA_HORARIA = ZoneInfo(settings.TIMEZONE)


def anticipacion_minima() -> timedelta:
    """Anticipación mínima para agendar, cancelar o reagendar (CITAS_ANTICIPACION_HORAS)."""
    return timedelta(hours=settings.CITAS_ANTICIPACION_HORAS)


def texto_anticipacion() -> str:
    """'24 horas', '1 hora', '1.5 horas' — para los mensajes de error."""
    horas = settings.CITAS_ANTICIPACION_HORAS
    numero = f"{horas:g}"
    return f"{numero} hora" if horas == 1 else f"{numero} horas"


def ahora() -> datetime:
    return datetime.now(ZONA_HORARIA)


def edad_en(fecha_nacimiento, fecha: date) -> int | None:
    """Edad cumplida en `fecha`. Sin fecha de nacimiento (o inválida) → None."""
    try:
        nacimiento = (
            fecha_nacimiento if isinstance(fecha_nacimiento, date)
            else date.fromisoformat(str(fecha_nacimiento))
        )
    except (TypeError, ValueError):
        return None
    edad = fecha.year - nacimiento.year - ((fecha.month, fecha.day) < (nacimiento.month, nacimiento.day))
    return edad if 0 <= edad <= 130 else None


def obtener_usuario(user_id: int) -> dict:
    usuario, err = user_client.get_user(user_id)
    if err == user_client.USER_NOT_FOUND:
        raise HTTPException(status_code=404, detail=err)
    if err:
        raise HTTPException(status_code=503, detail=err)
    return usuario


def validar_paciente(afiliado_id: int, beneficiario_id: int | None) -> tuple[dict, dict | None]:
    """
    El titular debe estar activo y, si la cita es para un beneficiario, que sea
    suyo y esté activo. Lo usan agendar y la lista de espera (mismas reglas).
    Devuelve (afiliado, beneficiario o None).
    """
    afiliado = obtener_usuario(afiliado_id)
    if afiliado.get("estado", "activo") != "activo":
        raise HTTPException(status_code=403, detail="La cuenta del afiliado no está activa")

    beneficiario = None
    if beneficiario_id is not None:
        beneficiario = obtener_usuario(beneficiario_id)
        if beneficiario.get("tipo") != "beneficiario" or beneficiario.get("cotizante_id") != afiliado_id:
            raise HTTPException(status_code=403, detail="El beneficiario no está asociado a este afiliado")
        if beneficiario.get("estado", "activo") != "activo":
            raise HTTPException(status_code=422, detail="El beneficiario no está activo")
    return afiliado, beneficiario


def excede_horizonte(fecha: date, dias_maximos: int) -> bool:
    """True si la fecha está más allá de hoy + dias_maximos (hoy en hora de Bogotá)."""
    return fecha > ahora().date() + timedelta(days=dias_maximos)


def inicio_cita(fecha: date, hora_inicio: time) -> datetime:
    return datetime.combine(fecha, hora_inicio, tzinfo=ZONA_HORARIA)


def ventana_recordatorio() -> timedelta:
    """Con cuánta anticipación se envía el recordatorio (RECORDATORIO_HORAS_ANTES)."""
    return timedelta(hours=settings.RECORDATORIO_HORAS_ANTES)


def preparar_recordatorio(cita) -> None:
    """
    Al agendar o reagendar: si la cita ya está dentro de la ventana del
    recordatorio, se da por avisada (la confirmación acaba de llegar y no tiene
    sentido mandar las dos juntas); si no, queda pendiente para la tarea periódica.
    """
    inminente = inicio_cita(cita.fecha, cita.hora_inicio) - ahora() <= ventana_recordatorio()
    cita.recordatorio_enviado_en = datetime.now(timezone.utc) if inminente else None


_MSG_HORARIO_TOMADO = "El horario seleccionado ya está asignado a otra cita"


def _es_conflicto_de_horario(exc: IntegrityError) -> bool:
    """True if the violated unique index is the one on horario_id (vs. especialidad)."""
    return "horario" in str(exc.orig).lower()


def _hora(valor) -> time:
    return valor if isinstance(valor, time) else time.fromisoformat(valor)


class SchedulingService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = CitaRepository(db)

    # ── Agendar ───────────────────────────────────────────────────────────────

    def agendar(self, afiliado_id: int, body: dict, admin: bool = False) -> dict:
        horario_id = id_requerido(body, "horario_id")
        beneficiario_id = id_opcional(body, "beneficiario_id")
        especialidad_solicitada = id_opcional(body, "especialidad_id")

        # Step 1 — Validate afiliado and, if present, that the beneficiario is theirs
        afiliado, beneficiario = validar_paciente(afiliado_id, beneficiario_id)

        # Step 2 — Horario, médico y sede desde medical-service
        horario = medical_client.get_horario(horario_id)
        if not horario:
            raise HTTPException(
                status_code=503, detail="Servicio médico en mantenimiento. Intente más tarde."
            )

        medico = medical_client.get_medico(horario["medico_id"])
        if not medico:
            raise HTTPException(
                status_code=503,
                detail="No se pudo obtener la información del médico. Intente más tarde.",
            )
        if not medico.get("activo", True):
            raise HTTPException(
                status_code=409, detail="El médico no está disponible para agendar citas"
            )

        especialidad_id = medico["especialidad_id"]
        if especialidad_solicitada is not None and especialidad_solicitada != especialidad_id:
            raise HTTPException(
                status_code=422,
                detail="El horario seleccionado no corresponde a la especialidad elegida",
            )

        # Duplicate check: same patient + same specialty already active
        if self.repo.existe_cita_activa_para_especialidad(afiliado_id, especialidad_id, beneficiario_id):
            quien = "el beneficiario" if beneficiario_id else "usted"
            raise HTTPException(
                status_code=409,
                detail=f"Ya existe una cita activa para esta especialidad para {quien}. "
                       "Cancele la cita existente antes de agendar una nueva.",
            )

        # Advance check (CITAS_ANTICIPACION_HORAS; skip for admin)
        if not admin:
            inicio = inicio_cita(date.fromisoformat(horario["fecha"]), _hora(horario["hora_inicio"]))
            if inicio - ahora() < anticipacion_minima():
                raise HTTPException(
                    status_code=422,
                    detail=f"Las citas deben agendarse con al menos {texto_anticipacion()} de anticipación",
                )
            # Horizon (CITAS_DIAS_MAXIMOS_AGENDAR): before, only the date picker limited it
            dias = settings.CITAS_DIAS_MAXIMOS_AGENDAR
            if excede_horizonte(inicio.date(), dias):
                raise HTTPException(
                    status_code=422,
                    detail=f"Solo se pueden agendar citas hasta {dias} días adelante",
                )

        # Snapshot names come from medical-service, never from the request body
        sede = medical_client.get_sede(horario["sede_id"])
        medico_nombre = f"{medico.get('nombres', '')} {medico.get('apellidos', '')}".strip()
        especialidad_nombre = medico.get("especialidad_nombre") or ""
        sede_nombre = (sede or {}).get("nombre") or ""

        # Step 3 — Lock horario (Saga step)
        locked, err = medical_client.ocupar_horario(horario_id)
        if err:
            raise HTTPException(status_code=409, detail=err)

        # Step 4 — INSERT cita
        paciente = beneficiario or afiliado
        paciente_nombre = f"{paciente.get('nombres', '')} {paciente.get('apellidos', '')}".strip()
        fecha_cita = date.fromisoformat(horario["fecha"])

        try:
            cita = Cita(
                afiliado_id=afiliado_id,
                beneficiario_id=beneficiario_id,
                medico_id=horario["medico_id"],
                especialidad_id=especialidad_id,
                sede_id=horario["sede_id"],
                horario_id=horario_id,
                paciente_nombre=paciente_nombre,
                medico_nombre=medico_nombre,
                especialidad_nombre=especialidad_nombre,
                sede_nombre=sede_nombre,
                paciente_edad=edad_en(paciente.get("fecha_nacimiento"), fecha_cita),
                fecha=fecha_cita,
                hora_inicio=_hora(horario["hora_inicio"]),
                hora_fin=_hora(horario["hora_fin"]),
                estado="programada",
                canal=body.get("canal", "web"),
                notas=body.get("notas"),
            )
            preparar_recordatorio(cita)
            # Step 4b — Outbox: the cita.created event is committed WITH the cita
            self.db.add(cita)
            self.db.flush()  # assigns cita.id (and raises IntegrityError on a race)
            event_publisher.cita_created(self.db, cita.to_dict())
            self.repo.commit()
            self.db.refresh(cita)
        except IntegrityError as exc:
            # A concurrent request (another replica) won the race: unique index violated
            self.repo.rollback()
            medical_client.liberar_horario(horario_id)
            if _es_conflicto_de_horario(exc):
                raise HTTPException(status_code=409, detail=_MSG_HORARIO_TOMADO) from exc
            quien = "el beneficiario" if beneficiario_id else "usted"
            raise HTTPException(
                status_code=409,
                detail=f"Ya existe una cita activa para esta especialidad para {quien}.",
            ) from exc
        except Exception as exc:
            # Step 5 — Compensate: release horario
            self.repo.rollback()
            medical_client.liberar_horario(horario_id)
            raise HTTPException(status_code=500, detail="Error al registrar la cita") from exc

        # Step 6 — the background publisher sends the outbox event to RabbitMQ
        return cita.to_dict()

    # ── Cancelar ──────────────────────────────────────────────────────────────

    def cancelar(self, cita_id: int, afiliado_id: int | None = None, admin: bool = False) -> dict:
        cita = self._cita_para_modificar(cita_id, afiliado_id, accion="cancelar")
        if not admin:
            self._validar_anticipacion(cita, accion="cancelar")
        return self._cancelar(cita)

    # ── Reagendar ─────────────────────────────────────────────────────────────

    def reagendar(self, cita_id: int, body: dict, afiliado_id: int | None = None, admin: bool = False) -> dict:
        nuevo_horario_id = id_requerido(body, "horario_id")

        cita = self._cita_para_modificar(cita_id, afiliado_id, accion="reagendar")
        if not admin:
            self._validar_anticipacion(cita, accion="reagendar")

        if nuevo_horario_id == cita.horario_id:
            raise HTTPException(status_code=422, detail="Seleccione un horario distinto al actual")

        nuevo_horario = medical_client.get_horario(nuevo_horario_id)
        if not nuevo_horario:
            raise HTTPException(status_code=503, detail="No se pudo obtener el nuevo horario")

        # The cita keeps its médico/especialidad, so the new slot must be with the same médico
        if nuevo_horario["medico_id"] != cita.medico_id:
            raise HTTPException(
                status_code=422, detail="El nuevo horario debe ser con el mismo médico de la cita"
            )

        # Same advance rule as agendar, now for the NEW slot (before, only the current
        # cita was checked, so a patient could move it to a slot starting in 1 hour)
        if not admin:
            nuevo_inicio = inicio_cita(
                date.fromisoformat(nuevo_horario["fecha"]), _hora(nuevo_horario["hora_inicio"])
            )
            if nuevo_inicio - ahora() < anticipacion_minima():
                self.repo.rollback()  # release the cita row lock
                raise HTTPException(
                    status_code=422,
                    detail=f"El nuevo horario debe ser con al menos {texto_anticipacion()} de anticipación",
                )
            dias = settings.CITAS_DIAS_MAXIMOS_REAGENDAR
            if excede_horizonte(nuevo_inicio.date(), dias):
                self.repo.rollback()  # release the cita row lock
                raise HTTPException(
                    status_code=422,
                    detail=f"Solo se puede reagendar hasta {dias} días adelante",
                )

        # Lock new slot
        locked, err = medical_client.ocupar_horario(nuevo_horario_id)
        if err:
            raise HTTPException(status_code=409, detail=err)

        # Update cita first; the old slot is released only after the commit succeeds,
        # so a failure never leaves the patient without either slot.
        old_horario_id = cita.horario_id
        cita.horario_id = nuevo_horario_id
        cita.fecha = date.fromisoformat(nuevo_horario["fecha"])
        cita.hora_inicio = _hora(nuevo_horario["hora_inicio"])
        cita.hora_fin = _hora(nuevo_horario["hora_fin"])
        if nuevo_horario["sede_id"] != cita.sede_id:
            sede = medical_client.get_sede(nuevo_horario["sede_id"])
            cita.sede_nombre = (sede or {}).get("nombre") or ""
        cita.sede_id = nuevo_horario["sede_id"]
        cita.reagendamientos = (cita.reagendamientos or 0) + 1
        preparar_recordatorio(cita)  # nueva fecha → nuevo recordatorio (si aún no es inminente)
        try:
            self.db.flush()  # applies the update (and onupdate timestamps) before the snapshot
            # Outbox: the cita.rescheduled event is committed WITH the change
            event_publisher.cita_rescheduled(self.db, cita.to_dict())
            self.repo.commit()
        except Exception as exc:
            # Saga compensation: the cita still points to the old slot; free the new one
            self.repo.rollback()
            medical_client.liberar_horario(nuevo_horario_id)
            if isinstance(exc, IntegrityError):
                raise HTTPException(status_code=409, detail=_MSG_HORARIO_TOMADO) from exc
            raise HTTPException(status_code=500, detail="Error al reagendar la cita") from exc

        medical_client.liberar_horario(old_horario_id)
        return cita.to_dict()

    # ── Cambio de estado (admin) ──────────────────────────────────────────────

    def cambiar_estado(self, cita_id: int, nuevo_estado) -> dict:
        if nuevo_estado not in ESTADOS_VALIDOS:
            permitidos = ", ".join(sorted(ESTADOS_VALIDOS))
            raise HTTPException(
                status_code=422, detail=f"Estado inválido. Valores permitidos: {permitidos}"
            )

        cita = self.repo.find_by_id_for_update(cita_id)
        if not cita:
            raise HTTPException(status_code=404, detail="Cita no encontrada")

        if cita.estado == nuevo_estado:
            self.repo.rollback()  # release the row lock
            return cita.to_dict()

        # A cancelled cita already gave its horario back; reviving it could double-book.
        if cita.estado == "cancelada":
            self.repo.rollback()
            raise HTTPException(
                status_code=409,
                detail="Una cita cancelada no puede cambiar de estado. Agende una nueva cita.",
            )

        if nuevo_estado == "cancelada":
            return self._cancelar(cita)

        cita.estado = nuevo_estado
        self.repo.commit()
        return cita.to_dict()

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _cita_para_modificar(self, cita_id: int, afiliado_id: int | None, accion: str) -> Cita:
        """Loads the cita with a row lock and checks ownership and active state."""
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

    def _validar_anticipacion(self, cita: Cita, accion: str) -> None:
        if inicio_cita(cita.fecha, cita.hora_inicio) - ahora() < anticipacion_minima():
            self.repo.rollback()
            raise HTTPException(
                status_code=422,
                detail=f"Solo se puede {accion} con al menos {texto_anticipacion()} de anticipación",
            )

    def _cancelar(self, cita: Cita) -> dict:
        cita.estado = "cancelada"
        cita.cancelada_en = datetime.now(timezone.utc)  # dashboard: con cuánta anticipación se cancela
        self.db.flush()
        # Outbox: the cita.cancelled event is committed WITH the change
        event_publisher.cita_cancelled(self.db, cita.to_dict())
        self.repo.commit()

        # Release horario (best-effort)
        medical_client.liberar_horario(cita.horario_id)

        return cita.to_dict()
