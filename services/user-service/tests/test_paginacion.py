"""GET /api/admin/afiliados: optional pagination, text search and X-Total-Count."""

import pytest

from src.models.afiliado import Afiliado


@pytest.fixture
def afiliados(db):
    # El conftest ya crea a "Carlos Ruiz" (CC 1234567890); se agregan 24 más
    for i in range(24):
        db.add(Afiliado(tipo_documento="CC", numero_documento=f"9{i:05d}",
                        nombres=["Ana", "Luis", "Sofía"][i % 3], apellidos=["Ruiz", "Díaz"][i % 2],
                        tipo="cotizante", estado="inactivo" if i % 6 == 0 else "activo"))
    db.commit()


def test_sin_parametros_devuelve_todo(client, afiliados):
    r = client.get("/api/admin/afiliados")
    assert len(r.json()) == 25 and r.headers["X-Total-Count"] == "25"


def test_paginas_sin_repetidos(client, afiliados):
    p1 = client.get("/api/admin/afiliados", params={"pagina": 1, "limite": 10}).json()
    p2 = client.get("/api/admin/afiliados", params={"pagina": 2, "limite": 10}).json()
    p3 = client.get("/api/admin/afiliados", params={"pagina": 3, "limite": 10}).json()
    assert (len(p1), len(p2), len(p3)) == (10, 10, 5)
    assert len({a["id"] for a in p1 + p2 + p3}) == 25


def test_busqueda_por_nombre_y_apellido(client, afiliados):
    r = client.get("/api/admin/afiliados", params={"q": "sofía díaz"})
    datos = r.json()
    assert datos and all(a["nombres"] == "Sofía" and a["apellidos"] == "Díaz" for a in datos)
    assert r.headers["X-Total-Count"] == str(len(datos))


def test_busqueda_por_documento(client, afiliados):
    datos = client.get("/api/admin/afiliados", params={"q": "1234567890"}).json()
    assert [a["nombres"] for a in datos] == ["Carlos"]


def test_filtro_estado_con_paginacion(client, afiliados):
    r = client.get("/api/admin/afiliados", params={"estado": "inactivo", "pagina": 1, "limite": 2})
    assert len(r.json()) == 2
    assert r.headers["X-Total-Count"] == "4"
