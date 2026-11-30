"""
Helpers to read required fields from a JSON body and answer 422 (instead of
a KeyError/ValueError turning into a 500) when they are missing or malformed.
"""

from datetime import date, time
from fastapi import HTTPException


def _valor(body: dict, campo: str):
    valor = body.get(campo)
    if valor is None or valor == "":
        raise HTTPException(status_code=422, detail=f"El campo '{campo}' es obligatorio")
    return valor


def entero(body: dict, campo: str, minimo: int | None = None, maximo: int | None = None) -> int:
    valor = _valor(body, campo)
    if isinstance(valor, bool):
        raise HTTPException(status_code=422, detail=f"El campo '{campo}' debe ser numérico")
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"El campo '{campo}' debe ser numérico")
    if (minimo is not None and numero < minimo) or (maximo is not None and numero > maximo):
        rango = f"entre {minimo} y {maximo}" if maximo is not None else f"mayor o igual a {minimo}"
        raise HTTPException(status_code=422, detail=f"El campo '{campo}' debe estar {rango}")
    return numero


def hora(body: dict, campo: str) -> time:
    try:
        return time.fromisoformat(str(_valor(body, campo)))
    except ValueError:
        raise HTTPException(status_code=422, detail=f"El campo '{campo}' debe ser una hora HH:MM")


def fecha(body: dict, campo: str) -> date:
    try:
        return date.fromisoformat(str(_valor(body, campo)))
    except ValueError:
        raise HTTPException(status_code=422, detail=f"El campo '{campo}' debe ser una fecha AAAA-MM-DD")


def rango_horas(inicio: time, fin: time) -> None:
    if inicio >= fin:
        raise HTTPException(
            status_code=422, detail="La hora de inicio debe ser anterior a la hora de fin"
        )
