"""
Request bodies of user-service.

- Extra fields are ignored.
- "correo" is the contact address for notifications (the login e-mail lives in auth-service).
- *Actualizar models: every field is optional; only the fields sent are applied.
- Optional text/date fields accept "" as "no value" (HTML inputs send empty strings).
"""

import re
from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field

from src.config.settings import settings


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


def _no_futura(valor: date | None) -> date | None:
    # "Hoy" en hora de Colombia, como el resto del backend
    if valor is not None and valor > datetime.now(ZoneInfo(settings.TIMEZONE)).date():
        raise ValueError("no puede ser una fecha futura")
    return valor


FechaNacimiento = Annotated[FechaOpcional, AfterValidator(_no_futura)]
Genero = Annotated[Literal["M", "F", "O"] | None, BeforeValidator(_vacio_a_none)]


def _opcional(max_length: int):
    # El límite va dentro de la rama str: aplicado a "str | None" fallaría con null
    return Annotated[Annotated[str, Field(max_length=max_length)] | None, BeforeValidator(_vacio_a_none)]


_PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalizar_correo(valor):
    """' Ana@Mail.com ' → 'ana@mail.com'; '' o null → None; formato inválido → 422."""
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ValueError("debe ser texto")
    valor = valor.strip().lower()
    if not valor:
        return None
    if len(valor) > 120 or not _PATRON_CORREO.match(valor):
        raise ValueError("debe ser un correo electrónico válido")
    return valor


Correo = Annotated[str | None, BeforeValidator(_normalizar_correo)]

TipoDocumento = Literal["CC", "TI", "PA", "CE"]
EstadoAfiliado = Literal["activo", "inactivo", "suspendido"]


class _DatosPersonales(BaseModel):
    """Campos que puede cambiar el propio afiliado (PUT /api/users/me)."""
    nombres: Texto100 | None = None
    apellidos: Texto100 | None = None
    genero: Genero = None
    fecha_nacimiento: FechaNacimiento = None
    telefono: _opcional(20) = None
    correo: Correo = None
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
    fecha_nacimiento: FechaNacimiento = None
    telefono: _opcional(20) = None
    correo: Correo = None
    departamento: _opcional(60) = None
    ciudad: _opcional(60) = None
    ips_medica: _opcional(120) = None
    tipo: Literal["cotizante", "beneficiario"] = "cotizante"
    cotizante_id: Annotated[Id | None, BeforeValidator(_vacio_a_none)] = None
    estado: EstadoAfiliado = "activo"
