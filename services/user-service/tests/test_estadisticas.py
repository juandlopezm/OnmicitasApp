"""Dashboard de afiliados: cada indicador contra datos calculados a mano."""

from datetime import date, datetime

import pytest

from src.models.afiliado import Afiliado
from src.repositories.estadisticas_repository import hace_anios
from src.routers import estadisticas
from src.services.estadisticas_service import EstadisticasAfiliadosService, ultimos_meses

HOY = date(2027, 3, 20)


def _afiliado(db, n, *, estado="activo", tipo="cotizante", genero="M", nacimiento=None, ciudad=None,
              departamento=None, correo=None, telefono=None, creado="2027-03-05T12:00:00"):
    db.add(Afiliado(
        tipo_documento="CC", numero_documento=f"9{n:05d}", nombres=f"N{n}", apellidos="A",
        estado=estado, tipo=tipo, genero=genero, ciudad=ciudad, departamento=departamento,
        fecha_nacimiento=date.fromisoformat(nacimiento) if nacimiento else None,
        correo=correo, telefono=telefono, creado_en=datetime.fromisoformat(creado),
        cotizante_id=1 if tipo == "beneficiario" else None,
    ))


@pytest.fixture
def poblacion(db):
    """El conftest ya trae al afiliado 1 (Carlos, activo, sin fecha de nacimiento ni contacto)."""
    db.get(Afiliado, 1).creado_en = datetime(2024, 1, 1)  # fecha fija: la prueba no depende del día en que corre
    _afiliado(db, 2, nacimiento="2009-03-21", genero="F", ciudad="Bogotá", departamento="Cundinamarca",
              correo="a@x.co", telefono="3001", tipo="beneficiario")              # 17 años (cumple mañana)
    _afiliado(db, 3, nacimiento="2009-03-20", ciudad="Bogotá", departamento="Cundinamarca",
              correo="b@x.co")                                                    # 18 hoy
    _afiliado(db, 4, nacimiento="1997-03-20", genero="F", ciudad="Medellín", departamento="Antioquia",
              telefono="3002")                                                    # 30 hoy
    _afiliado(db, 5, nacimiento="1960-01-01", ciudad="Medellín", departamento="Antioquia",
              correo="  ", telefono="3003", creado="2026-05-10T12:00:00")         # 67; correo en blanco no cuenta
    _afiliado(db, 6, estado="inactivo", nacimiento="1990-01-01", correo="c@x.co",
              creado="2025-01-01T12:00:00")                                       # no entra en la demografía
    db.commit()


def _calcular(db):
    return EstadisticasAfiliadosService(db).calcular(HOY)


def test_totales_y_estados(db, poblacion):
    datos = _calcular(db)
    assert (datos.total, datos.activos) == (6, 5)
    assert {g.clave: g.total for g in datos.por_estado} == {"activo": 5, "inactivo": 1}


def test_demografia_solo_de_activos(db, poblacion):
    datos = _calcular(db)
    assert {g.clave: g.total for g in datos.por_tipo} == {"cotizante": 4, "beneficiario": 1}
    # Carlos (conftest) no tiene género registrado: aparece como "Sin dato", no se adivina
    assert {g.nombre: g.total for g in datos.por_genero} == {"Masculino": 2, "Femenino": 2, "Sin dato": 1}


def test_rangos_de_edad_respetan_el_cumpleanios(db, poblacion):
    edades = [(g.clave, g.total) for g in _calcular(db).por_edad]
    # 17 (cumple mañana) | 18 hoy | 30 hoy | 67 | Carlos sin fecha
    assert edades == [("0-17", 1), ("18-29", 1), ("30-44", 1), ("45-59", 0), ("60+", 1), ("sin_dato", 1)]


def test_ciudades(db, poblacion):
    ciudades = [(g.nombre, g.total) for g in _calcular(db).por_ciudad]
    assert ciudades[:2] == [("Bogotá, Cundinamarca", 2), ("Medellín, Antioquia", 2)]
    assert ("Sin dato", 1) in ciudades


def test_cobertura_de_contacto(db, poblacion):
    c = _calcular(db).cobertura
    assert (c.activos, c.con_correo, c.con_telefono, c.con_ambos) == (5, 2, 3, 1)
    assert (c.pct_correo, c.pct_telefono) == (40.0, 60.0)


def test_nuevos_por_mes_ultimos_12_con_ceros(db, poblacion):
    meses = _calcular(db).nuevos_por_mes
    assert len(meses) == 12 and meses[0].mes == "2026-04" and meses[-1].mes == "2027-03"
    conteo = {m.mes: m.total for m in meses}
    assert conteo["2026-05"] == 1 and conteo["2026-06"] == 0
    assert conteo["2027-03"] == 3  # 2, 3 y 4; los de 2024 y 2025 quedan fuera
    assert sum(conteo.values()) == 4


def test_hace_anios_en_bisiesto():
    assert hace_anios(date(2028, 2, 29), 18) == date(2010, 2, 28)
    assert ultimos_meses(date(2027, 1, 15), 3) == [(2026, 11), (2026, 12), (2027, 1)]


def test_sin_activos_no_inventa_porcentajes(db):
    db.query(Afiliado).delete()
    db.commit()
    c = _calcular(db).cobertura
    assert c.activos == 0 and c.pct_correo is None


def test_endpoint(client, poblacion):
    from src.app import app
    app.dependency_overrides[estadisticas.require_admin] = lambda: {"sub": "1", "role": "admin"}
    r = client.get("/api/admin/estadisticas/afiliados")
    assert r.status_code == 200, r.text
    assert r.json()["activos"] == 5 and len(r.json()["nuevos_por_mes"]) == 12


def test_endpoint_exige_admin(db):
    from fastapi.testclient import TestClient
    from src.app import app
    assert TestClient(app).get("/api/admin/estadisticas/afiliados").status_code in (401, 403)
