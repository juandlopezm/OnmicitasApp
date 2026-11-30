"""
Request bodies of medical-service (admin endpoints).

- Extra fields are ignored.
- *Actualizar models: every field is optional; routers apply only the fields
  that were sent (model_dump(exclude_unset=True)).
- Optional times/dates accept "" as "no value" (HTML inputs send empty strings).
"""

from datetime import date, time
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, model_validator


def _rechazar_bool(valor):
    # Pydantic convierte True→1 en modo laxo; un id booleano es un error del cliente
    if isinstance(valor, bool):
        raise ValueError("debe ser un número entero")
    return valor


def _vacio_a_none(valor):
    return None if valor == "" else valor


Id = Annotated[int, BeforeValidator(_rechazar_bool), Field(gt=0)]
HoraOpcional = Annotated[time | None, BeforeValidator(_vacio_a_none)]
Texto100 = Annotated[str, Field(min_length=1, max_length=100)]
Modalidad = Literal["presencial", "telemedicina", "ambas"]


def _validar_rango(inicio: time | None, fin: time | None) -> None:
    if inicio is not None and fin is not None and inicio >= fin:
        raise ValueError("La hora de inicio debe ser anterior a la hora de fin")


# ── Horarios ──────────────────────────────────────────────────────────────────

class HorarioCrear(BaseModel):
    medico_id: Id
    sede_id: Id
    fecha: date
    hora_inicio: time
    hora_fin: time
    # "ocupado" solo lo asigna la Saga de appointment-service
    estado: Literal["disponible", "bloqueado"] = "disponible"

    @model_validator(mode="after")
    def _rango(self):
        _validar_rango(self.hora_inicio, self.hora_fin)
        return self


class GenerarHorarios(BaseModel):
    medico_id: Id
    desde: date
    hasta: date


class DiaNoHabilCrear(BaseModel):
    fecha: date
    descripcion: str | None = Field(None, max_length=100)


# ── Médicos y jornadas ────────────────────────────────────────────────────────

class MedicoCrear(BaseModel):
    nombres: Texto100
    apellidos: Texto100
    registro_medico: str | None = Field(None, max_length=30)
    especialidad_id: Id
    activo: bool = True


class MedicoActualizar(BaseModel):
    nombres: Texto100 | None = None
    apellidos: Texto100 | None = None
    registro_medico: str | None = Field(None, max_length=30)
    especialidad_id: Id | None = None
    activo: bool | None = None


class JornadaCrear(BaseModel):
    sede_id: Id
    dia_semana: int = Field(ge=0, le=6)  # 0 = lunes … 6 = domingo
    hora_inicio: time
    hora_fin: time
    # "" o null → 30 (valor por defecto, igual que antes)
    duracion_cita_min: Annotated[int | None, BeforeValidator(_vacio_a_none)] = Field(None, ge=5, le=480)

    @model_validator(mode="after")
    def _rango_y_duracion(self):
        _validar_rango(self.hora_inicio, self.hora_fin)
        if self.duracion_cita_min is None:
            self.duracion_cita_min = 30
        minutos = (self.hora_fin.hour * 60 + self.hora_fin.minute) - (
            self.hora_inicio.hour * 60 + self.hora_inicio.minute
        )
        if self.duracion_cita_min > minutos:
            raise ValueError("La duración de la cita no puede ser mayor que la jornada")
        return self


# ── Sedes ─────────────────────────────────────────────────────────────────────

class SedeCrear(BaseModel):
    nombre: Texto100
    ciudad: str | None = Field(None, max_length=60)
    direccion: str | None = Field(None, max_length=150)
    activa: bool = True
    hora_apertura: HoraOpcional = None
    hora_cierre: HoraOpcional = None

    @model_validator(mode="after")
    def _rango(self):
        _validar_rango(self.hora_apertura, self.hora_cierre)
        return self


class SedeActualizar(BaseModel):
    nombre: Texto100 | None = None
    ciudad: str | None = Field(None, max_length=60)
    direccion: str | None = Field(None, max_length=150)
    activa: bool | None = None
    hora_apertura: HoraOpcional = None
    hora_cierre: HoraOpcional = None


# ── Especialidades ────────────────────────────────────────────────────────────

class EspecialidadCrear(BaseModel):
    nombre: Texto100
    descripcion: str | None = Field(None, max_length=255)
    activa: bool = True
    duracion_min: int = Field(30, ge=5, le=480)
    modalidad: Modalidad = "presencial"


class EspecialidadActualizar(BaseModel):
    nombre: Texto100 | None = None
    descripcion: str | None = Field(None, max_length=255)
    activa: bool | None = None
    duracion_min: int | None = Field(None, ge=5, le=480)
    modalidad: Modalidad | None = None
