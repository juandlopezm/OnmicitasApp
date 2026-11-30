"""
Request bodies of appointment-service.

Extra fields are ignored (the frontend still sends medico_nombre, sede_nombre,
nueva_sede_id…; the server takes those values from medical-service).
"""

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

from src.models.cita import ESTADOS_VALIDOS


def _rechazar_bool(valor):
    # Pydantic convierte True→1 en modo laxo; un id booleano es un error del cliente
    if isinstance(valor, bool):
        raise ValueError("debe ser un número entero")
    return valor


Id = Annotated[int, BeforeValidator(_rechazar_bool), Field(gt=0)]

Canal = Literal["web", "admin", "whatsapp", "app_movil", "telefono"]
EstadoCita = Literal[tuple(sorted(ESTADOS_VALIDOS))]


class AgendarCita(BaseModel):
    horario_id: Id
    beneficiario_id: Id | None = None
    # Opcional: si llega, debe coincidir con la especialidad del médico del horario
    especialidad_id: Id | None = None
    canal: Canal = "web"
    notas: str | None = Field(None, max_length=500)


class AgendarCitaAdmin(AgendarCita):
    afiliado_id: Id


class Reagendar(BaseModel):
    horario_id: Id


class CambioEstado(BaseModel):
    estado: EstadoCita
