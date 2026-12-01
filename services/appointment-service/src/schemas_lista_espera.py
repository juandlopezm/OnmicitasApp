"""Contratos de la lista de espera (ADR-0002)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, model_validator

from src.schemas import Id

Prioridad = Literal[0, 1, 2]  # normal, alta, urgente


# ── Entradas ──────────────────────────────────────────────────────────────────

class SolicitudCrear(BaseModel):
    """El paciente se anota. Médico y sede son preferencias opcionales."""
    especialidad_id: Id
    beneficiario_id: Id | None = None
    medico_id: Id | None = None
    sede_id: Id | None = None
    desde: date
    hasta: date

    @model_validator(mode="after")
    def _rango(self):
        if self.hasta < self.desde:
            raise ValueError("la fecha 'hasta' debe ser igual o posterior a 'desde'")
        return self


class SolicitudCrearAdmin(SolicitudCrear):
    """El administrador anota a un afiliado y puede darle prioridad."""
    afiliado_id: Id
    prioridad: Prioridad = 0


class CambioPrioridad(BaseModel):
    prioridad: Prioridad


# ── Salidas ───────────────────────────────────────────────────────────────────

class Solicitud(BaseModel):
    id: int
    afiliado_id: int
    beneficiario_id: int | None
    paciente_nombre: str | None
    especialidad_id: int
    especialidad_nombre: str | None
    medico_id: int | None
    medico_nombre: str | None
    sede_id: int | None
    sede_nombre: str | None
    desde: date
    hasta: date
    prioridad: int
    estado: str
    motivo_cierre: str | None
    cita_id: int | None
    creado_por: str
    creado_en: datetime | None


class OfertaResumen(BaseModel):
    """Historial de ofertas de una solicitud (vista del administrador)."""
    id: int
    horario_id: int
    estado: str
    fecha: date
    hora_inicio: str
    medico_nombre: str | None
    sede_nombre: str | None
    enviada_en: datetime
    vence_en: datetime
    respondida_en: datetime | None
    cita_id: int | None


class OfertaPublica(BaseModel):
    """
    Lo que ve quien abre el enlace: datos del cupo y el primer nombre del
    paciente. Nunca documento, correo, teléfono ni otras citas.
    """
    estado: Literal["pendiente", "aceptada", "rechazada", "vencida", "anulada"]
    paciente: str
    especialidad: str | None
    medico: str | None
    sede: str | None
    fecha: date
    hora_inicio: str
    vence_en: datetime  # UTC
    cita_id: int | None = None


class CupoAceptado(BaseModel):
    cita_id: int
    fecha: date
    hora_inicio: str
    medico: str | None
    sede: str | None
