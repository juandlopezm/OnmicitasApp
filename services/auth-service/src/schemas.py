"""Request bodies of auth-service admin endpoints (login/register models live in their router)."""

from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field


def _vacio_a_none(valor):
    return None if valor == "" else valor


class CredencialActualizar(BaseModel):
    activo: bool | None = None
    # "" o null → sin correo
    correo: Annotated[
        Annotated[str, Field(max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")] | None,
        BeforeValidator(_vacio_a_none),
    ] = None
