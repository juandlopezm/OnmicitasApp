"""Transactional outbox: events committed with the cita, published later, never lost."""

import json

import pytest
from pika.exceptions import AMQPConnectionError, UnroutableError

from src.config.settings import settings
from src.models.evento_pendiente import EventoPendiente
from src.services import event_publisher
from src.repositories.cita_repository import CitaRepository
from src.services.scheduling_service import SchedulingService
from tests.conftest import COTIZANTE_ID


class CanalFalso:
    def __init__(self, fallar_en: int | None = None, error=None):
        self.publicados = []
        self.fallar_en = fallar_en  # índice (0-based) de la publicación que falla
        self.error = error or AMQPConnectionError("broker caído")

    def basic_publish(self, exchange, routing_key, body, properties, mandatory):
        if self.fallar_en is not None and len(self.publicados) == self.fallar_en:
            raise self.error
        self.publicados.append({
            "exchange": exchange, "routing_key": routing_key, "body": json.loads(body),
            "message_id": properties.message_id, "persistente": properties.delivery_mode == 2,
            "mandatory": mandatory,
        })


class ConexionFalsa:
    cerrada = False

    def close(self):
        self.cerrada = True


@pytest.fixture
def broker(monkeypatch):
    """RabbitMQ simulado; `broker.canal` se puede reemplazar para simular fallos."""
    monkeypatch.setattr(settings, "RABBITMQ_URL", "amqp://usuario:clave@rabbitmq:5672/")

    class Broker:
        canal = CanalFalso()
        conexion = ConexionFalsa()
        caido = False

    def abrir():
        if Broker.caido:
            raise AMQPConnectionError("connection refused")
        return Broker.conexion, Broker.canal

    monkeypatch.setattr(event_publisher, "_abrir_canal", abrir)
    return Broker


def _pendientes(db):
    db.expire_all()
    return db.query(EventoPendiente).filter(EventoPendiente.publicado_en.is_(None)).all()


def _agendar(db, horario_id=100):
    return SchedulingService(db).agendar(COTIZANTE_ID, {"horario_id": horario_id})


def test_agendar_deja_evento_pendiente_sin_tocar_rabbitmq(db, medical, users, broker):
    cita = _agendar(db)
    pendientes = _pendientes(db)
    assert [e.routing_key for e in pendientes] == ["cita.created"]
    assert json.loads(pendientes[0].payload)["id"] == cita["id"]
    assert broker.canal.publicados == []  # la petición ya no publica


def test_publicar_marca_como_publicado_y_formato_del_mensaje(db, medical, users, broker):
    cita = _agendar(db)
    evento = _pendientes(db)[0]

    assert event_publisher.publicar_pendientes(db) == 1
    msg = broker.canal.publicados[0]
    assert msg["exchange"] == "omnicitas.events" and msg["routing_key"] == "cita.created"
    assert msg["message_id"] == evento.message_id == msg["body"]["id"]
    assert msg["body"]["tipo"] == "cita.created" and msg["body"]["cita"]["id"] == cita["id"]
    assert msg["persistente"] and msg["mandatory"]
    assert broker.conexion.cerrada

    assert _pendientes(db) == []
    assert event_publisher.publicar_pendientes(db) == 0  # no se republica


def test_broker_caido_no_pierde_el_evento(db, medical, users, broker):
    _agendar(db)
    broker.caido = True
    assert event_publisher.publicar_pendientes(db) == 0
    [evento] = _pendientes(db)
    assert evento.intentos == 1 and "connection refused" in evento.ultimo_error

    broker.caido = False  # RabbitMQ vuelve
    assert event_publisher.publicar_pendientes(db) == 1
    assert _pendientes(db) == []


def test_fallo_a_mitad_de_lote_conserva_orden(db, medical, users, broker):
    c1 = _agendar(db, 100)
    SchedulingService(db).cancelar(c1["id"], afiliado_id=COTIZANTE_ID)   # evento 2
    _agendar(db, 101)                                                     # evento 3
    broker.canal = CanalFalso(fallar_en=1)

    assert event_publisher.publicar_pendientes(db) == 1
    pendientes = _pendientes(db)
    assert [e.routing_key for e in pendientes] == ["cita.cancelled", "cita.created"]
    assert pendientes[0].intentos == 1 and pendientes[1].intentos == 0

    broker.canal = CanalFalso()
    assert event_publisher.publicar_pendientes(db) == 2
    assert [m["routing_key"] for m in broker.canal.publicados] == ["cita.cancelled", "cita.created"]


def test_sin_cola_enlazada_queda_pendiente(db, medical, users, broker):
    _agendar(db)
    broker.canal = CanalFalso(fallar_en=0, error=UnroutableError([]))
    assert event_publisher.publicar_pendientes(db) == 0
    [evento] = _pendientes(db)
    assert "Sin cola enlazada" in evento.ultimo_error


def test_sin_rabbitmq_configurado_no_hace_nada(db, medical, users, monkeypatch):
    monkeypatch.setattr(settings, "RABBITMQ_URL", "")
    _agendar(db)
    assert event_publisher.publicar_pendientes(db) == 0
    assert len(_pendientes(db)) == 1  # se publicará cuando haya configuración


def test_reagendar_y_cancelar_registran_su_evento(db, medical, users, eventos):
    cita = _agendar(db)
    svc = SchedulingService(db)
    svc.reagendar(cita["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)
    svc.cancelar(cita["id"], afiliado_id=COTIZANTE_ID)
    assert [rk for rk, _ in eventos] == ["cita.created", "cita.rescheduled", "cita.cancelled"]
    assert eventos[1][1]["horario_id"] == 101       # snapshot con el horario nuevo
    assert eventos[2][1]["estado"] == "cancelada"


def test_si_falla_el_commit_no_queda_evento(db, medical, users, eventos, monkeypatch):
    cita = _agendar(db)
    svc = SchedulingService(db)

    def _falla(self):
        raise RuntimeError("db caída")

    # La base falla al confirmar: se simula en el repositorio, donde ocurre el commit
    monkeypatch.setattr(CitaRepository, "commit", _falla)
    with pytest.raises(Exception):
        svc.reagendar(cita["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)
    assert [rk for rk, _ in eventos] == ["cita.created"]  # el cita.rescheduled se revirtió
