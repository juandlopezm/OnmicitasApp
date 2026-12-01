"""Columnas nuevas en bases existentes y completado de sus datos (init_db)."""

import json

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

from src.config.database import (
    COLUMNAS_NUEVAS,
    agregar_columnas_nuevas,
    completar_cancelada_en,
    reconstruir_reagendamientos,
)


def _base_vieja():
    """citas y eventos_pendientes como los dejó una versión anterior (sin las columnas nuevas)."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE citas (id INTEGER PRIMARY KEY, estado VARCHAR(20), actualizado_en TIMESTAMP)"
        ))
        conn.execute(text(
            "CREATE TABLE eventos_pendientes (id INTEGER PRIMARY KEY, routing_key VARCHAR(50), payload TEXT)"
        ))
    return engine


def test_agrega_todas_las_columnas_una_sola_vez():
    engine = _base_vieja()
    esperadas = [f"{tabla}.{columna}" for tabla, columna, _ in COLUMNAS_NUEVAS]
    assert agregar_columnas_nuevas(engine) == esperadas
    columnas = {c["name"] for c in inspect(engine).get_columns("citas")}
    assert {"recordatorio_enviado_en", "paciente_edad", "cancelada_en", "reagendamientos"} <= columnas
    assert agregar_columnas_nuevas(engine) == []  # idempotente


def test_reagendamientos_arranca_en_cero_en_filas_existentes():
    engine = _base_vieja()
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO citas (id, estado) VALUES (1, 'programada')"))
    agregar_columnas_nuevas(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT reagendamientos FROM citas")).scalar() == 0


def test_cancelada_en_se_completa_con_actualizado_en():
    engine = _base_vieja()
    agregar_columnas_nuevas(engine)
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO citas (id, estado, actualizado_en) VALUES "
            "(1, 'cancelada', '2027-03-01 10:00:00'), (2, 'programada', '2027-03-01 11:00:00')"
        ))
    assert completar_cancelada_en(engine) == 1
    assert completar_cancelada_en(engine) == 0  # idempotente
    with engine.connect() as conn:
        filas = dict(conn.execute(text("SELECT id, cancelada_en FROM citas")).all())
    assert str(filas[1]).startswith("2027-03-01 10:00") and filas[2] is None


def test_reagendamientos_se_reconstruyen_desde_el_outbox():
    engine = _base_vieja()
    agregar_columnas_nuevas(engine)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO citas (id, estado) VALUES (1, 'programada'), (2, 'programada')"))
        eventos = [("cita.rescheduled", 1), ("cita.rescheduled", 1), ("cita.created", 2), ("cita.rescheduled", 2)]
        for i, (tipo, cita_id) in enumerate(eventos, 1):
            conn.execute(text("INSERT INTO eventos_pendientes VALUES (:i, :t, :p)"),
                         {"i": i, "t": tipo, "p": json.dumps({"id": cita_id})})
        conn.execute(text("INSERT INTO eventos_pendientes VALUES (9, 'cita.rescheduled', 'no es json')"))
    assert reconstruir_reagendamientos(engine) == 2
    assert reconstruir_reagendamientos(engine) == 2  # asigna, no suma: repetir no duplica
    with engine.connect() as conn:
        assert dict(conn.execute(text("SELECT id, reagendamientos FROM citas")).all()) == {1: 2, 2: 1}
