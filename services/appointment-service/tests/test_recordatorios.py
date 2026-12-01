"""Recordatorios: cita.reminder una sola vez, dentro de la ventana, en hora de Bogotá."""

from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

from src.config.database import agregar_columnas_nuevas
from src.config.settings import settings
from src.models.cita import Cita
from src.services import scheduling_service
from src.services.recordatorios import registrar_recordatorios
from src.services.scheduling_service import ZONA_HORARIA, SchedulingService
from tests.conftest import COTIZANTE_ID, ESPECIALIDAD_ID, MEDICO_ID, SEDE_ID

# Martes 9 de marzo de 2027, 10:00 en Bogotá
AHORA = datetime(2027, 3, 9, 10, 0, tzinfo=ZONA_HORARIA)
HOY, MANANA = AHORA.date(), AHORA.date() + timedelta(days=1)


def crear_cita(db, fecha: date, hora: str, estado="programada", horario_id=None, **extra) -> Cita:
    crear_cita.n = getattr(crear_cita, "n", 0) + 1
    cita = Cita(
        afiliado_id=COTIZANTE_ID, medico_id=MEDICO_ID, especialidad_id=ESPECIALIDAD_ID + crear_cita.n,
        sede_id=SEDE_ID, horario_id=horario_id or 1000 + crear_cita.n, paciente_nombre="Carlos Ruiz",
        fecha=fecha, hora_inicio=time.fromisoformat(hora), hora_fin=time.fromisoformat(hora),
        estado=estado, **extra,
    )
    db.add(cita)
    db.commit()
    return cita


def recordatorios_en_outbox(eventos):
    return [cita["id"] for tipo, cita in eventos if tipo == "cita.reminder"]


# ── Tarea periódica ───────────────────────────────────────────────────────────

def test_cita_dentro_de_las_24h_recibe_recordatorio(db, eventos):
    cita = crear_cita(db, MANANA, "09:00")
    assert registrar_recordatorios(db, AHORA) == 1
    assert recordatorios_en_outbox(eventos) == [cita.id]
    db.refresh(cita)
    assert cita.recordatorio_enviado_en is not None
    # El evento lleva la cita completa: notification-service necesita afiliado_id y los nombres
    tipo, datos = eventos[0]
    assert datos["afiliado_id"] == COTIZANTE_ID and datos["fecha"] == MANANA.isoformat()


def test_no_se_repite(db, eventos):
    crear_cita(db, MANANA, "09:00")
    registrar_recordatorios(db, AHORA)
    assert registrar_recordatorios(db, AHORA + timedelta(minutes=5)) == 0
    assert len(recordatorios_en_outbox(eventos)) == 1


def test_cita_fuera_de_la_ventana_espera_su_turno(db, eventos):
    cita = crear_cita(db, MANANA, "11:00")
    assert registrar_recordatorios(db, AHORA) == 0
    assert registrar_recordatorios(db, AHORA + timedelta(hours=1)) == 1
    assert recordatorios_en_outbox(eventos) == [cita.id]


def test_borde_exacto_de_la_ventana(db, eventos):
    crear_cita(db, MANANA, "10:00")   # justo 24 h después: entra
    crear_cita(db, MANANA, "10:01")   # un minuto más: todavía no
    assert registrar_recordatorios(db, AHORA) == 1


def test_citas_pasadas_o_inactivas_no_reciben_recordatorio(db, eventos):
    crear_cita(db, HOY, "08:00")                          # ya pasó (sigue "programada")
    crear_cita(db, MANANA, "09:00", estado="cancelada")
    crear_cita(db, MANANA, "09:00", estado="completada")
    crear_cita(db, MANANA, "09:00", estado="no_asistio")
    assert registrar_recordatorios(db, AHORA) == 0
    assert len(eventos) == 0


@pytest.mark.parametrize("estado", ["programada", "pendiente", "confirmada", "reagendada"])
def test_todos_los_estados_activos(db, eventos, estado):
    crear_cita(db, MANANA, "09:00", estado=estado)
    assert registrar_recordatorios(db, AHORA) == 1


def test_ventana_que_cruza_la_medianoche(db, eventos):
    noche = datetime(2027, 3, 9, 23, 30, tzinfo=ZONA_HORARIA)
    madrugada = crear_cita(db, MANANA, "01:00")
    tarde = crear_cita(db, MANANA, "23:00")
    crear_cita(db, MANANA, "23:45")  # fuera: 24 h y 15 min
    assert registrar_recordatorios(db, noche) == 2
    assert sorted(recordatorios_en_outbox(eventos)) == sorted([madrugada.id, tarde.id])


def test_anticipacion_configurable(db, eventos, monkeypatch):
    monkeypatch.setattr(settings, "RECORDATORIO_HORAS_ANTES", 48)
    crear_cita(db, HOY + timedelta(days=2), "09:00")
    assert registrar_recordatorios(db, AHORA) == 1


# ── Agendar y reagendar ───────────────────────────────────────────────────────

@pytest.fixture
def reloj(monkeypatch):
    monkeypatch.setattr(scheduling_service, "ahora", lambda: AHORA)


def test_cita_lejana_queda_pendiente_de_recordatorio(db, medical, users, eventos, reloj):
    medical.horarios[100]["fecha"] = (HOY + timedelta(days=10)).isoformat()
    cita = SchedulingService(db).agendar(COTIZANTE_ID, {"horario_id": 100})
    assert db.get(Cita, cita["id"]).recordatorio_enviado_en is None


def test_cita_inminente_no_recibe_confirmacion_y_recordatorio_juntos(db, medical, users, eventos, reloj):
    # El admin puede agendar con menos de 24 h: la confirmación ya hace de aviso
    medical.horarios[100]["fecha"] = MANANA.isoformat()   # mañana 08:00 → dentro de la ventana
    SchedulingService(db).agendar(COTIZANTE_ID, {"horario_id": 100}, admin=True)
    assert registrar_recordatorios(db, AHORA) == 0
    assert [tipo for tipo, _ in eventos] == ["cita.created"]


def test_reagendar_programa_un_recordatorio_para_la_nueva_fecha(db, medical, users, eventos, reloj):
    lejos = (HOY + timedelta(days=10)).isoformat()
    medical.horarios[100]["fecha"] = lejos
    medical.horarios[101]["fecha"] = lejos
    svc = SchedulingService(db)
    cita = svc.agendar(COTIZANTE_ID, {"horario_id": 100})
    db.get(Cita, cita["id"]).recordatorio_enviado_en = datetime(2027, 3, 1)  # ya recordada
    db.commit()

    svc.reagendar(cita["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)
    assert db.get(Cita, cita["id"]).recordatorio_enviado_en is None


# ── Bases existentes ──────────────────────────────────────────────────────────

def test_columna_se_agrega_en_bases_existentes():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE citas (id INTEGER PRIMARY KEY, estado VARCHAR(20))"))
        conn.execute(text("INSERT INTO citas (id, estado) VALUES (1, 'programada')"))
    assert agregar_columnas_nuevas(engine) == ["citas.recordatorio_enviado_en"]
    assert "recordatorio_enviado_en" in {c["name"] for c in inspect(engine).get_columns("citas")}
    assert agregar_columnas_nuevas(engine) == []
