"""
Errores de validación de FastAPI/Pydantic → 422 con "detail" en español y como texto.

FastAPI responde por defecto {"detail": [{"loc": ..., "msg": ..., "type": ...}]}; el
frontend muestra "detail" como texto, así que una lista aparecería como
"[object Object]". Aquí se arma un mensaje legible, p. ej.
"El campo 'horario_id' es obligatorio".
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

_MENSAJES = {
    "missing": "es obligatorio",
    "int_parsing": "debe ser un número entero",
    "int_type": "debe ser un número entero",
    "int_from_float": "debe ser un número entero",
    "float_parsing": "debe ser un número",
    "float_type": "debe ser un número",
    "bool_parsing": "debe ser verdadero o falso",
    "bool_type": "debe ser verdadero o falso",
    "string_type": "debe ser texto",
    "string_too_short": "debe tener al menos {min_length} caracteres",
    "string_too_long": "no puede tener más de {max_length} caracteres",
    "greater_than": "debe ser mayor que {gt}",
    "greater_than_equal": "debe ser mayor o igual a {ge}",
    "less_than": "debe ser menor que {lt}",
    "less_than_equal": "debe ser menor o igual a {le}",
    "date_parsing": "debe ser una fecha AAAA-MM-DD",
    "date_from_datetime_parsing": "debe ser una fecha AAAA-MM-DD",
    "date_type": "debe ser una fecha AAAA-MM-DD",
    "time_parsing": "debe ser una hora HH:MM",
    "time_type": "debe ser una hora HH:MM",
    "literal_error": "debe ser uno de: {expected}",
    "enum": "debe ser uno de: {expected}",
}

_PREFIJOS = {"body", "query", "path", "header"}


def _mensaje(error: dict) -> str:
    tipo = error.get("type", "")
    ctx = error.get("ctx") or {}
    campo = ".".join(str(p) for p in error.get("loc", ()) if p not in _PREFIJOS)

    if tipo in ("json_invalid", "model_attributes_type", "dict_type") and not campo:
        return "El cuerpo de la solicitud debe ser un objeto JSON válido"
    if tipo == "value_error":
        # Validadores propios: el mensaje ya viene en español
        texto = str(ctx.get("error", error.get("msg", "")))
        return f"El campo '{campo}': {texto}" if campo else texto

    plantilla = _MENSAJES.get(tipo)
    try:
        texto = plantilla.format(**ctx) if plantilla else error.get("msg", "no es válido")
    except (KeyError, IndexError):
        texto = error.get("msg", "no es válido")
    return f"El campo '{campo}' {texto}" if campo else texto


async def _manejador(_: Request, exc: RequestValidationError) -> JSONResponse:
    mensajes = list(dict.fromkeys(_mensaje(e) for e in exc.errors()))  # sin repetidos
    return JSONResponse(status_code=422, content={"detail": "; ".join(mensajes)})


def registrar(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, _manejador)
