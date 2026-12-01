"""Lectura de ids del cuerpo de una petición (422 en español si faltan o no son números)."""

from fastapi import HTTPException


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
