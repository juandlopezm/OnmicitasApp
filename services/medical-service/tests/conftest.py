"""
Fixtures for medical-service unit tests (in-memory SQLite, no Docker needed).
"""

import os

# Must be set before importing src.* (the engine is created at import time).
os.environ.setdefault("DATABASE_URL", "sqlite://")

from datetime import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.config.database import Base
from src.models import all_models  # noqa: F401  (registers every table)
from src.models.especialidad import Especialidad
from src.models.jornada_medico import JornadaMedico
from src.models.medico import Medico
from src.models.sede import Sede

ADMIN = {"sub": "1", "role": "admin"}


def _proximo_lunes():
    from datetime import date, timedelta
    hoy = date.today()
    return hoy + timedelta(days=(7 - hoy.weekday()) or 7)


LUNES_ISO = _proximo_lunes().isoformat()  # la jornada del fixture "medico" es los lunes


@pytest.fixture
def engine():
    eng = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    session = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def medico(db) -> Medico:
    """Médico with one jornada: Mondays 08:00–10:00, 30-minute slots."""
    esp = Especialidad(nombre="Medicina General")
    sede = Sede(nombre="Sede Norte")
    db.add_all([esp, sede])
    db.flush()
    m = Medico(nombres="Ana", apellidos="Pérez", especialidad_id=esp.id,
               especialidad_nombre=esp.nombre, activo=True)
    db.add(m)
    db.flush()
    db.add(JornadaMedico(medico_id=m.id, sede_id=sede.id, dia_semana=0,
                         hora_inicio=time(8, 0), hora_fin=time(10, 0), duracion_cita_min=30))
    db.commit()
    m.sede_id_prueba = sede.id
    return m
