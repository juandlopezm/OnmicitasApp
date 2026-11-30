"""
Optional pagination + text search for list endpoints.

Compatible: without "pagina"/"limite" the endpoint returns every row (as before);
the total always goes in the X-Total-Count header.
"""

from sqlalchemy import or_
from sqlalchemy.orm import Query

LIMITE_POR_DEFECTO = 20
LIMITE_MAXIMO = 200


def paginar(query: Query, pagina: int | None, limite: int | None) -> tuple[list, int]:
    total = query.order_by(None).count()
    if pagina is None and limite is None:
        return query.all(), total
    limite = limite or LIMITE_POR_DEFECTO
    pagina = pagina or 1
    return query.offset((pagina - 1) * limite).limit(limite).all(), total


def filtro_texto(texto: str | None, columnas: list) -> list:
    """
    Una condición por palabra: cada palabra debe aparecer en alguna de las columnas
    (igual que el buscador del frontend sobre "nombre apellido documento ...").
    """
    if not texto:
        return []
    condiciones = []
    for palabra in texto.split():
        patron = "%" + palabra.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        condiciones.append(or_(*[c.ilike(patron, escape="\\") for c in columnas]))
    return condiciones
