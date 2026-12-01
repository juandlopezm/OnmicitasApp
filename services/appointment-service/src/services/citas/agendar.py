"""
AgendarCita — Saga de creación de una cita.

  1. Validar al titular (y que el beneficiario sea suyo)       → user-service
  2. Horario, médico y sede                                     → medical-service
     (fuente de la especialidad y de los nombres; lo que envía el cliente no se usa)
  3. Bloquear el horario   PATCH /internal/horarios/{id}/ocupar (SELECT FOR UPDATE)
  4. INSERT de la cita + evento cita.created en el outbox, en la misma transacción
  5. Si el INSERT falla → compensar: liberar el horario
  6. El publicador del outbox lleva el evento a RabbitMQ
"""

from datetime import date

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from src.config.settings import settings
from src.models.cita import Cita
from src.services import event_publisher
from src.services.citas import reglas
from src.services.citas.base import MSG_HORARIO_TOMADO, CasoDeUsoCita, es_conflicto_de_horario
from src.services.citas.entrada import id_opcional, id_requerido
from src.services.citas.pacientes import validar_paciente


def _nombre(persona: dict) -> str:
    return f"{persona.get('nombres', '')} {persona.get('apellidos', '')}".strip()


class AgendarCita(CasoDeUsoCita):
    def ejecutar(self, afiliado_id: int, body: dict, admin: bool = False) -> dict:
        """
        admin=True: sin la anticipación ni el horizonte del paciente (agenda el
        administrador, o una oferta de la lista de espera con su propia regla).
        """
        horario_id = id_requerido(body, "horario_id")
        beneficiario_id = id_opcional(body, "beneficiario_id")
        especialidad_solicitada = id_opcional(body, "especialidad_id")

        # Paso 1 — titular activo y, si aplica, beneficiario suyo
        afiliado, beneficiario = validar_paciente(afiliado_id, beneficiario_id, self.directorio)

        # Paso 2 — horario, médico y sede desde medical-service
        horario = self.catalogo.get_horario(horario_id)
        if not horario:
            raise HTTPException(status_code=503, detail="Servicio médico en mantenimiento. Intente más tarde.")

        medico = self.catalogo.get_medico(horario["medico_id"])
        if not medico:
            raise HTTPException(
                status_code=503, detail="No se pudo obtener la información del médico. Intente más tarde.",
            )
        if not medico.get("activo", True):
            raise HTTPException(status_code=409, detail="El médico no está disponible para agendar citas")

        especialidad_id = medico["especialidad_id"]
        if especialidad_solicitada is not None and especialidad_solicitada != especialidad_id:
            raise HTTPException(
                status_code=422, detail="El horario seleccionado no corresponde a la especialidad elegida",
            )

        # Mismo paciente + misma especialidad ya activa
        if self.repo.existe_cita_activa_para_especialidad(afiliado_id, especialidad_id, beneficiario_id):
            quien = "el beneficiario" if beneficiario_id else "usted"
            raise HTTPException(
                status_code=409,
                detail=f"Ya existe una cita activa para esta especialidad para {quien}. "
                       "Cancele la cita existente antes de agendar una nueva.",
            )

        if not admin:
            self._exigir_reglas_del_paciente(horario)

        # Los nombres del snapshot salen de medical-service, nunca del cuerpo de la petición
        sede = self.catalogo.get_sede(horario["sede_id"])

        # Paso 3 — bloquear el horario (Saga)
        _, err = self.catalogo.ocupar_horario(horario_id)
        if err:
            raise HTTPException(status_code=409, detail=err)

        # Paso 4 — INSERT de la cita
        paciente = beneficiario or afiliado
        fecha_cita = date.fromisoformat(horario["fecha"])
        try:
            cita = Cita(
                afiliado_id=afiliado_id,
                beneficiario_id=beneficiario_id,
                medico_id=horario["medico_id"],
                especialidad_id=especialidad_id,
                sede_id=horario["sede_id"],
                horario_id=horario_id,
                paciente_nombre=_nombre(paciente),
                medico_nombre=_nombre(medico),
                especialidad_nombre=medico.get("especialidad_nombre") or "",
                sede_nombre=(sede or {}).get("nombre") or "",
                paciente_edad=reglas.edad_en(paciente.get("fecha_nacimiento"), fecha_cita),
                fecha=fecha_cita,
                hora_inicio=reglas.hora(horario["hora_inicio"]),
                hora_fin=reglas.hora(horario["hora_fin"]),
                estado="programada",
                canal=body.get("canal", "web"),
                notas=body.get("notas"),
            )
            reglas.preparar_recordatorio(cita)
            # Paso 4b — outbox: el evento cita.created se confirma JUNTO con la cita
            self.db.add(cita)
            self.db.flush()  # asigna cita.id (y lanza IntegrityError si otra réplica ganó la carrera)
            event_publisher.cita_created(self.db, cita.to_dict())
            self.repo.commit()
            self.db.refresh(cita)
        except IntegrityError as exc:
            # Otra petición (u otra réplica) ganó la carrera: índice único violado
            self.repo.rollback()
            self.catalogo.liberar_horario(horario_id)
            if es_conflicto_de_horario(exc):
                raise HTTPException(status_code=409, detail=MSG_HORARIO_TOMADO) from exc
            quien = "el beneficiario" if beneficiario_id else "usted"
            raise HTTPException(
                status_code=409, detail=f"Ya existe una cita activa para esta especialidad para {quien}.",
            ) from exc
        except Exception as exc:
            # Paso 5 — compensar: liberar el horario
            self.repo.rollback()
            self.catalogo.liberar_horario(horario_id)
            raise HTTPException(status_code=500, detail="Error al registrar la cita") from exc

        # Paso 6 — el publicador del outbox envía el evento a RabbitMQ
        return cita.to_dict()

    def _exigir_reglas_del_paciente(self, horario: dict) -> None:
        """CITAS_ANTICIPACION_HORAS y CITAS_DIAS_MAXIMOS_AGENDAR sobre el horario elegido."""
        inicio = reglas.inicio_cita(date.fromisoformat(horario["fecha"]), reglas.hora(horario["hora_inicio"]))
        if inicio - reglas.ahora() < reglas.anticipacion_minima():
            raise HTTPException(
                status_code=422,
                detail=f"Las citas deben agendarse con al menos {reglas.texto_anticipacion()} de anticipación",
            )
        dias = settings.CITAS_DIAS_MAXIMOS_AGENDAR
        if reglas.excede_horizonte(inicio.date(), dias):
            raise HTTPException(status_code=422, detail=f"Solo se pueden agendar citas hasta {dias} días adelante")
