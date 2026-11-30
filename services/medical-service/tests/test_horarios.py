"""Tests: liberar only reopens occupied slots; no duplicate/overlapping horarios or jornadas."""

from datetime import date, time, timedelta

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src.config.database import crear_indice_unico_seguro
from src.models.horario import Horario
from src.models.jornada_medico import JornadaMedico
from src.routers import availability, doctors
from src.routers.internal import liberar, ocupar
from src.schemas import GenerarHorarios, HorarioCrear, JornadaCrear
from tests.conftest import ADMIN


# Los routers reciben modelos Pydantic; estos envoltorios aceptan dicts como el JSON del frontend
def generar(body: dict, admin, db):
    return availability.generar(GenerarHorarios(**body), admin, db)


def crear_horario(body: dict, admin, db):
    return availability.crear_horario(HorarioCrear(**body), admin, db)


def agregar_jornada(medico_id: int, body: dict, admin, db):
    return doctors.agregar_jornada(medico_id, JornadaCrear(**body), admin, db)


def _proximo_lunes() -> date:
    hoy = date.today()
    return hoy + timedelta(days=(7 - hoy.weekday()) or 7)


LUNES = _proximo_lunes()


def _horario(db, medico, estado="disponible", inicio=time(8, 0), fin=time(8, 30), fecha=LUNES):
    h = Horario(medico_id=medico.id, sede_id=medico.sede_id_prueba, fecha=fecha,
                hora_inicio=inicio, hora_fin=fin, estado=estado)
    db.add(h)
    db.commit()
    return h


def _generar(db, medico, desde=LUNES, hasta=LUNES):
    return generar({"medico_id": medico.id, "desde": desde.isoformat(), "hasta": hasta.isoformat()},
                   ADMIN, db)


# ── liberar ───────────────────────────────────────────────────────────────────

def test_liberar_horario_ocupado(db, medico):
    h = _horario(db, medico)
    ocupar(h.id, db)
    assert liberar(h.id, db)["estado"] == "disponible"


def test_liberar_horario_disponible_es_idempotente(db, medico):
    h = _horario(db, medico)
    assert liberar(h.id, db)["estado"] == "disponible"
    assert liberar(h.id, db)["estado"] == "disponible"


def test_liberar_no_reabre_horario_bloqueado(db, medico):
    h = _horario(db, medico, estado="bloqueado")
    with pytest.raises(HTTPException) as exc:
        liberar(h.id, db)
    assert exc.value.status_code == 409
    db.expire_all()
    assert db.get(Horario, h.id).estado == "bloqueado"


def test_liberar_horario_inexistente(db, medico):
    with pytest.raises(HTTPException) as exc:
        liberar(9999, db)
    assert exc.value.status_code == 404


# ── generar ───────────────────────────────────────────────────────────────────

def test_generar_dos_veces_no_duplica(db, medico):
    primera = _generar(db, medico)
    assert primera["generados"] == 4  # 08:00–10:00 cada 30 min
    assert primera["mensaje"].startswith("4 ")

    segunda = _generar(db, medico)
    assert segunda["generados"] == 0
    assert segunda["omitidos"] == 4
    assert segunda["mensaje"].startswith("0 ")
    assert db.query(Horario).count() == 4


def test_generar_omite_slots_que_se_cruzan_con_existentes(db, medico):
    _generar(db, medico)
    # Cambiar la duración: los nuevos slots de 20 min se cruzan con los de 30 min
    jornada = db.query(JornadaMedico).one()
    jornada.duracion_cita_min = 20
    jornada.hora_fin = time(11, 0)
    db.commit()

    resultado = _generar(db, medico)
    # Solo caben sin cruce los de 10:00–10:20, 10:20–10:40, 10:40–11:00
    assert resultado["generados"] == 3
    horarios = sorted((h.hora_inicio, h.hora_fin) for h in db.query(Horario).all())
    for (i1, f1), (i2, _) in zip(horarios, horarios[1:]):
        assert f1 <= i2, "hay horarios que se cruzan"


def test_generar_respeta_horarios_creados_a_mano(db, medico):
    _horario(db, medico, inicio=time(8, 15), fin=time(8, 45))
    resultado = _generar(db, medico)
    # 08:00 y 08:30 se cruzan con 08:15–08:45; quedan 09:00 y 09:30
    assert resultado["generados"] == 2
    assert resultado["omitidos"] == 2


@pytest.mark.parametrize("desde,hasta", [
    (LUNES, LUNES - timedelta(days=1)),
    (LUNES, LUNES + timedelta(days=400)),
])
def test_generar_valida_rango(db, medico, desde, hasta):
    with pytest.raises(HTTPException) as exc:
        _generar(db, medico, desde, hasta)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("body", [{}, {"medico_id": 1, "desde": "ayer", "hasta": "2026-01-01"}])
def test_generar_valida_body(db, medico, body):
    with pytest.raises(ValidationError):  # FastAPI lo responde como 422
        generar(body, ADMIN, db)


def test_jornada_legacy_con_duracion_cero_no_cuelga(db, medico):
    db.query(JornadaMedico).one().duracion_cita_min = 0
    db.commit()
    assert _generar(db, medico)["generados"] == 0


# ── índice único ──────────────────────────────────────────────────────────────

def test_indice_unico_impide_horarios_con_misma_hora_de_inicio(db, medico):
    _horario(db, medico)
    with pytest.raises(IntegrityError):
        _horario(db, medico, fin=time(8, 45))


def test_indice_no_se_crea_si_hay_duplicados(engine, db, medico):
    indice = next(i for i in Horario.__table__.indexes if i.name == "uq_horarios_medico_fecha_hora")
    consulta = ("SELECT COUNT(*) FROM (SELECT 1 FROM horarios GROUP BY medico_id, fecha, "
                "hora_inicio HAVING COUNT(*) > 1) d")
    indice.drop(bind=engine)
    _horario(db, medico)
    _horario(db, medico)  # duplicado: el índice ya no existe

    assert crear_indice_unico_seguro(engine, indice, consulta) is False

    db.execute(text("DELETE FROM horarios WHERE id = (SELECT MAX(id) FROM horarios)"))
    db.commit()
    assert crear_indice_unico_seguro(engine, indice, consulta) is True
    with pytest.raises(IntegrityError):
        _horario(db, medico)


# ── crear horario manual ──────────────────────────────────────────────────────

def _body_horario(medico, **extra):
    body = {"medico_id": medico.id, "sede_id": medico.sede_id_prueba, "fecha": LUNES.isoformat(),
            "hora_inicio": "08:00", "hora_fin": "08:30"}
    body.update(extra)
    return body


def test_crear_horario_que_se_cruza_da_409(db, medico):
    crear_horario(_body_horario(medico), ADMIN, db)
    with pytest.raises(HTTPException) as exc:
        crear_horario(_body_horario(medico, hora_inicio="08:15", hora_fin="08:45"), ADMIN, db)
    assert exc.value.status_code == 409


@pytest.mark.parametrize("extra", [
    {"estado": "ocupado"},
    {"hora_inicio": "09:00", "hora_fin": "08:00"},
    {"hora_inicio": "8 am"},
    {"fecha": None},
])
def test_crear_horario_valida_datos(db, medico, extra):
    with pytest.raises(ValidationError):  # FastAPI lo responde como 422
        crear_horario(_body_horario(medico, **extra), ADMIN, db)


def test_crear_horario_bloqueado(db, medico):
    assert crear_horario(_body_horario(medico, estado="bloqueado"), ADMIN, db)["estado"] == "bloqueado"


# ── jornadas ──────────────────────────────────────────────────────────────────

def _body_jornada(medico, **extra):
    body = {"sede_id": medico.sede_id_prueba, "dia_semana": 1, "hora_inicio": "08:00",
            "hora_fin": "12:00", "duracion_cita_min": 30}
    body.update(extra)
    return body


def test_agregar_jornada_valida(db, medico):
    j = agregar_jornada(medico.id, _body_jornada(medico), ADMIN, db)
    assert j["dia_semana"] == 1 and j["duracion_cita_min"] == 30


def test_agregar_jornada_sin_duracion_usa_30(db, medico):
    j = agregar_jornada(medico.id, _body_jornada(medico, duracion_cita_min=None), ADMIN, db)
    assert j["duracion_cita_min"] == 30


def test_agregar_jornada_que_se_cruza_da_409(db, medico):
    # La jornada del fixture es lunes (0) 08:00–10:00
    with pytest.raises(HTTPException) as exc:
        agregar_jornada(medico.id, _body_jornada(medico, dia_semana=0, hora_inicio="09:00"), ADMIN, db)
    assert exc.value.status_code == 409


def test_agregar_jornada_contigua_es_valida(db, medico):
    j = agregar_jornada(medico.id, _body_jornada(medico, dia_semana=0, hora_inicio="10:00"), ADMIN, db)
    assert j["hora_inicio"] == "10:00:00"


@pytest.mark.parametrize("extra", [
    {"duracion_cita_min": 0},
    {"duracion_cita_min": -15},
    {"duracion_cita_min": 300, "hora_fin": "09:00"},
    {"hora_inicio": "12:00", "hora_fin": "08:00"},
    {"dia_semana": 7},
    {"sede_id": None},
])
def test_agregar_jornada_valida_datos(db, medico, extra):
    with pytest.raises(ValidationError):  # FastAPI lo responde como 422
        agregar_jornada(medico.id, _body_jornada(medico, **extra), ADMIN, db)
