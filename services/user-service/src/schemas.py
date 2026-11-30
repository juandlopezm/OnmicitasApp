"""
Request bodies of user-service.

- Extra fields are ignored (the admin form also sends "correo", which lives in auth-service).
- *Actualizar models: every field is optional; only the fields sent are applied.
- Optional text/date fields accept "" as "no value" (HTML inputs send empty strings).
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field


def _rechazar_bool(valor):
    # Pydantic convierte True→1 en modo laxo; un id booleano es un error del cliente
    if isinstance(valor, bool):
        raise ValueError("debe ser un número entero")
    return valor


def _vacio_a_none(valor):
    return None if valor == "" else valor


Id = Annotated[int, BeforeValidator(_rechazar_bool), Field(gt=0)]
Texto100 = Annotated[str, Field(min_length=1, max_length=100)]
FechaOpcional = Annotated[date | None, BeforeValidator(_vacio_a_none)]
Genero = Annotated[Literal["M", "F", "O"] | None, BeforeValidator(_vacio_a_none)]


def _opcional(max_length: int):
    # El límite va dentro de la rama str: aplicado a "str | None" fallaría con null
    return Annotated[Annotated[str, Field(max_length=max_length)] | None, BeforeValidator(_vacio_a_none)]


TipoDocumento = Literal["CC", "TI", "PA", "CE"]
EstadoAfiliado = Literal["activo", "inactivo", "suspendido"]


class _DatosPersonales(BaseModel):
    """Campos que puede cambiar el propio afiliado (PUT /api/users/me)."""
    nombres: Texto100 | None = None
    apellidos: Texto100 | None = None
    genero: Genero = None
    fecha_nacimiento: FechaOpcional = None
    telefono: _opcional(20) = None
    departamento: _opcional(60) = None
    ciudad: _opcional(60) = None
    ips_medica: _opcional(120) = None


class PerfilActualizar(_DatosPersonales):
    """El afiliado NO puede cambiar su propio estado (antes podía reactivarse)."""


class AfiliadoActualizar(_DatosPersonales):
    """Admin: además de los datos personales puede cambiar el estado."""
    estado: EstadoAfiliado | None = None


class AfiliadoCrear(BaseModel):
    tipo_documento: TipoDocumento
    numero_documento: Annotated[str, Field(min_length=3, max_length=20)]
    nombres: Texto100
    apellidos: Texto100
    genero: Genero = None
    fecha_nacimiento: FechaOpcional = None
    telefono: _opcional(20) = None
    departamento: _opcional(60) = None
    ciudad: _opcional(60) = None
    ips_medica: _opcional(120) = None
    tipo: Literal["cotizante", "beneficiario"] = "cotizante"
    cotizante_id: Annotated[Id | None, BeforeValidator(_vacio_a_none)] = None
    estado: EstadoAfiliado = "activo"
