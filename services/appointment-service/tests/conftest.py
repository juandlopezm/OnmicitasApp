"""
Fixtures for appointment-service unit tests.

No Docker needed: the DB is in-memory SQLite and the calls to medical-service,
user-service and RabbitMQ are replaced with in-memory fakes.
"""

import os

# Must be set before importing src.* (the engine is created at import time).
os.environ.setdefault("DATABASE_URL", "sqlite://")

import json
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.config.database import Base
from src.models.cita import Cita  # noqa: F401  (registers the table)
from src.models.evento_pendiente import EventoPendiente  # (registers the outbox table)
from src.models import lista_espera  # noqa: F401  (registers the waiting-list tables)
from src.clients import medical_client, user_client

COTIZANTE_ID = 1
BENEFICIARIO_ID = 2
OTRO_COTIZANTE_ID = 3
BENEFICIARIO_AJENO_ID = 4

MEDICO_ID = 10
OTRO_MEDICO_ID = 11
ESPECIALIDAD_ID = 5
SEDE_ID = 7

# 5 días: cumple la anticipación (24 h) y los horizontes de agendar (30) y reagendar (7)
FECHA_FUTURA = (date.today() + timedelta(days=5)).isoformat()


class FakeMedical:
    """In-memory medical-service: horarios with state, plus médicos and sedes."""

    def __init__(self):
        self.horarios = {
            100: self._horario(100, MEDICO_ID, "08:00:00", "08:30:00"),
            101: self._horario(101, MEDICO_ID, "08:30:00", "09:00:00"),
            102: self._horario(102, MEDICO_ID, "09:00:00", "09:30:00"),
            200: self._horario(200, OTRO_MEDICO_ID, "08:00:00", "08:30:00"),
        }
        self.medicos = {
            MEDICO_ID: {
                "id": MEDICO_ID, "nombres": "Ana", "apellidos": "Pérez",
                "especialidad_id": ESPECIALIDAD_ID, "especialidad_nombre": "Medicina General",
                "activo": True,
            },
            OTRO_MEDICO_ID: {
                "id": OTRO_MEDICO_ID, "nombres": "Luis", "apellidos": "Gómez",
                "especialidad_id": 6, "especialidad_nombre": "Odontología", "activo": True,
            },
        }
        self.sedes = {SEDE_ID: {"id": SEDE_ID, "nombre": "Sede Norte"}}
        self.liberaciones: list[int] = []
        self.ocupaciones: list[int] = []

    @staticmethod
    def _horario(hid, medico_id, inicio, fin):
        return {
            "id": hid, "medico_id": medico_id, "sede_id": SEDE_ID, "fecha": FECHA_FUTURA,
            "hora_inicio": inicio, "hora_fin": fin, "estado": "disponible",
        }

    def get_horario(self, horario_id):
        h = self.horarios.get(horario_id)
        return dict(h) if h else None

    def get_medico(self, medico_id):
        m = self.medicos.get(medico_id)
        return dict(m) if m else None

    def get_sede(self, sede_id):
        s = self.sedes.get(sede_id)
        return dict(s) if s else None

    def ocupar_horario(self, horario_id):
        h = self.horarios.get(horario_id)
        if not h:
            return None, "Horario no disponible: Horario no encontrado"
        if h["estado"] != "disponible":
            return None, "Horario no disponible: El horario ya no está disponible"
        h["estado"] = "ocupado"
        self.ocupaciones.append(horario_id)
        return dict(h), None

    def liberar_horario(self, horario_id):
        self.liberaciones.append(horario_id)
        if horario_id in self.horarios:
            self.horarios[horario_id]["estado"] = "disponible"

    # ── Lista de espera ───────────────────────────────────────────────────────
    especialidades = {
        ESPECIALIDAD_ID: {"id": ESPECIALIDAD_ID, "nombre": "Medicina General", "activa": True},
        6: {"id": 6, "nombre": "Odontología", "activa": True},
    }
    caido = False  # True: simula medical-service sin responder

    def get_especialidad(self, especialidad_id):
        e = self.especialidades.get(especialidad_id)
        return dict(e) if e else None

    def get_disponibilidad(self, especialidad_id, desde, hasta, desde_momento, medico_id=None, sede_id=None):
        """Mismos filtros que GET /internal/disponibilidad de medical-service."""
        if self.caido:
            return None
        momento = desde_momento.replace(tzinfo=None)
        libres = []
        for h in self.horarios.values():
            medico = self.medicos[h["medico_id"]]
            fecha, inicio = date.fromisoformat(h["fecha"]), time.fromisoformat(h["hora_inicio"])
            if (h["estado"] == "disponible" and medico["activo"] and medico["especialidad_id"] == especialidad_id
                    and desde <= fecha <= hasta and datetime.combine(fecha, inicio) >= momento
                    and (medico_id is None or h["medico_id"] == medico_id)
                    and (sede_id is None or h["sede_id"] == sede_id)):
                libres.append({**h, "medico_nombre": f"{medico['nombres']} {medico['apellidos']}",
                               "especialidad_id": especialidad_id,
                               "especialidad_nombre": medico["especialidad_nombre"]})
        return sorted(libres, key=lambda h: (h["fecha"], h["hora_inicio"], h["id"]))


class FakeUsers:
    """Cumple el contrato DirectorioUsuarios (src/services/citas/puertos.py)."""
    USER_NOT_FOUND = user_client.USER_NOT_FOUND

    def __init__(self):
        self.usuarios = {
            COTIZANTE_ID: {"id": COTIZANTE_ID, "nombres": "Carlos", "apellidos": "Ruiz",
                           "tipo": "cotizante", "cotizante_id": None, "estado": "activo",
                           "fecha_nacimiento": "1985-03-15"},
            BENEFICIARIO_ID: {"id": BENEFICIARIO_ID, "nombres": "Sofía", "apellidos": "Ruiz",
                              "tipo": "beneficiario", "cotizante_id": COTIZANTE_ID, "estado": "activo",
                              "fecha_nacimiento": "2015-06-01"},
            OTRO_COTIZANTE_ID: {"id": OTRO_COTIZANTE_ID, "nombres": "Marta", "apellidos": "Díaz",
                                "tipo": "cotizante", "cotizante_id": None, "estado": "activo"},
            BENEFICIARIO_AJENO_ID: {"id": BENEFICIARIO_AJENO_ID, "nombres": "Pablo", "apellidos": "Díaz",
                                    "tipo": "beneficiario", "cotizante_id": OTRO_COTIZANTE_ID,
                                    "estado": "activo"},
        }

    def get_user(self, user_id):
        u = self.usuarios.get(user_id)
        if not u:
            return None, user_client.USER_NOT_FOUND
        return dict(u), None


@pytest.fixture
def medical(monkeypatch):
    fake = FakeMedical()
    for name in ("get_horario", "get_medico", "get_sede", "ocupar_horario", "liberar_horario",
                 "get_especialidad", "get_disponibilidad"):
        monkeypatch.setattr(medical_client, name, getattr(fake, name))
    return fake


@pytest.fixture
def users(monkeypatch):
    fake = FakeUsers()
    monkeypatch.setattr(user_client, "get_user", fake.get_user)
    return fake


@pytest.fixture
def eventos(db):
    """Events in the outbox table, as a list of (routing_key, cita) read on every access."""
    return EventosOutbox(db)


class EventosOutbox:
    def __init__(self, db):
        self.db = db

    def _filas(self) -> list[tuple[str, dict]]:
        filas = self.db.query(EventoPendiente).order_by(EventoPendiente.id).all()
        return [(e.routing_key, json.loads(e.payload)) for e in filas]

    def __iter__(self):
        return iter(self._filas())

    def __getitem__(self, i):
        return self._filas()[i]

    def __len__(self):
        return len(self._filas())

    def __eq__(self, otro):
        return self._filas() == list(otro)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
