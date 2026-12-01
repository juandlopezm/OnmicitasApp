"""GraphQL (read-only): every query resolves, and médicos load jornadas without N+1."""

from datetime import time

import pytest

# Se omite si strawberry no está instalado o no carga con la versión de pydantic presente
strawberry = pytest.importorskip("strawberry", exc_type=ImportError)

from sqlalchemy import event  # noqa: E402

from src.graphql import queries  # noqa: E402
from src.graphql.schema import schema  # noqa: E402
from src.models.especialidad import Especialidad  # noqa: E402
from src.models.jornada_medico import JornadaMedico  # noqa: E402
from src.models.medico import Medico  # noqa: E402
from src.models.sede import Sede  # noqa: E402


@pytest.fixture
def gql(db, medico, monkeypatch):
    monkeypatch.setattr(queries, "_db", lambda: db)

    def ejecutar(consulta: str) -> dict:
        r = schema.execute_sync(consulta)
        assert r.errors is None, r.errors
        return r.data

    return ejecutar


def test_especialidades_incluye_todos_los_campos(gql):
    data = gql("{ especialidades { id nombre duracionMin modalidad activa } }")
    assert data["especialidades"][0]["modalidad"] == "presencial"
    assert data["especialidades"][0]["duracionMin"] == 30


def test_especialidad_por_id(gql, medico):
    data = gql(f"{{ especialidad(id: {medico.especialidad_id}) {{ nombre modalidad }} }}")
    assert data["especialidad"]["nombre"] == "Medicina General"


def test_sedes_con_horario(gql, db):
    db.add(Sede(nombre="Sede Sur", hora_apertura=time(7, 0), hora_cierre=time(18, 0)))
    db.commit()
    sedes = {s["nombre"]: s for s in gql("{ sedes { nombre horaApertura horaCierre } }")["sedes"]}
    assert sedes["Sede Sur"]["horaApertura"] == "07:00:00"
    assert sedes["Sede Norte"]["horaApertura"] is None


def test_medicos_sin_n_mas_1(gql, db, medico):
    # 10 médicos más, cada uno con 2 jornadas
    for i in range(10):
        m = Medico(nombres=f"M{i}", apellidos="X", especialidad_id=medico.especialidad_id, activo=True)
        db.add(m)
        db.flush()
        for dia in (1, 2):
            db.add(JornadaMedico(medico_id=m.id, sede_id=medico.sede_id_prueba, dia_semana=dia,
                                 hora_inicio=time(8, 0), hora_fin=time(12, 0), duracion_cita_min=30))
    db.commit()
    db.expire_all()

    sentencias = []
    motor = db.get_bind()
    contar = lambda *a, **k: sentencias.append(1)  # noqa: E731
    event.listen(motor, "before_cursor_execute", contar)
    try:
        data = gql("{ medicos { id jornadas { diaSemana } } }")
    finally:
        event.remove(motor, "before_cursor_execute", contar)

    assert len(data["medicos"]) == 11
    assert sum(len(m["jornadas"]) for m in data["medicos"]) == 21
    assert len(sentencias) <= 2, f"{len(sentencias)} consultas SQL (N+1)"


def test_buscar_medicos_por_sede(gql, medico):
    data = gql(f"{{ buscarMedicos(sedeId: {medico.sede_id_prueba}) {{ nombres }} }}")
    assert [m["nombres"] for m in data["buscarMedicos"]] == ["Ana"]


# ── horariosDisponibles: misma regla que REST (desde mañana y ≥ 24 h) ─────────

@pytest.fixture
def reloj_bogota(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from src.services import availability_service
    # 9 de marzo de 2027, 20:30 en Bogotá
    momento = datetime(2027, 3, 9, 20, 30, tzinfo=ZoneInfo("America/Bogota"))
    monkeypatch.setattr(availability_service, "ahora_local", lambda: momento)


def _consulta_horarios(medico_id, fecha):
    return f'{{ horariosDisponibles(medicoId: {medico_id}, fecha: "{fecha}") {{ horaInicio }} }}'


def test_horarios_disponibles_solo_con_24h(gql, db, medico, reloj_bogota):
    from datetime import date
    from src.models.horario import Horario
    for hora in ("08:00", "20:00", "20:30", "21:00"):
        inicio = time.fromisoformat(hora)
        db.add(Horario(medico_id=medico.id, sede_id=medico.sede_id_prueba, fecha=date(2027, 3, 10),
                       hora_inicio=inicio, hora_fin=inicio, estado="disponible"))
    db.commit()
    data = gql(_consulta_horarios(medico.id, "2027-03-10"))
    # Antes devolvía los 4 (ni siquiera exigía "desde mañana")
    assert [h["horaInicio"] for h in data["horariosDisponibles"]] == ["20:30:00", "21:00:00"]


@pytest.mark.parametrize("fecha,mensaje", [
    ("2027-03-09", "Solo se pueden consultar horarios a partir de mañana."),
    ("09/03/2027", "La fecha debe tener el formato AAAA-MM-DD."),
])
def test_horarios_disponibles_fecha_no_valida(db, medico, reloj_bogota, monkeypatch, fecha, mensaje):
    monkeypatch.setattr(queries, "_db", lambda: db)
    r = schema.execute_sync(_consulta_horarios(medico.id, fecha))
    assert [e.message for e in r.errors] == [mensaje]
