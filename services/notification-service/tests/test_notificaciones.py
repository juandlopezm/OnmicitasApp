"""notification-service: event → notification text, duplicates, ack/nack policy."""

import json
from types import SimpleNamespace

import pytest

from src.config.settings import settings
from src.consumer.notificaciones import Deduplicador, MensajeInvalido, leer_mensaje, texto_notificacion
from src.consumer.rabbitmq_consumer import Consumidor

CITA = {
    "id": 15, "paciente_nombre": "Carlos Ruiz", "medico_nombre": "Ana Pérez",
    "especialidad_nombre": "Medicina General", "sede_nombre": "Sede Norte",
    "fecha": "2027-03-10", "hora_inicio": "08:00:00", "estado": "programada",
}


def mensaje(tipo="cita.created", message_id="m-1", cita=CITA) -> bytes:
    # Mismo formato que publica el outbox de appointment-service
    return json.dumps({"id": message_id, "tipo": tipo, "ocurrido_en": "2027-03-01T10:00:00", "cita": cita}).encode()


# ── Texto de la notificación ──────────────────────────────────────────────────

def test_texto_cita_creada():
    assert texto_notificacion("cita.created", CITA) == (
        "Cita 15 programada para Carlos Ruiz el 10/03/2027 a las 08:00 "
        "con Ana Pérez (Medicina General) en Sede Norte."
    )


def test_texto_reagendada_y_cancelada():
    assert texto_notificacion("cita.rescheduled", CITA) == (
        "Cita 15 de Carlos Ruiz reprogramada para el 10/03/2027 a las 08:00 en Sede Norte."
    )
    assert texto_notificacion("cita.cancelled", CITA) == (
        "Cita 15 de Carlos Ruiz del 10/03/2027 a las 08:00 fue cancelada."
    )


def test_texto_con_datos_incompletos_no_falla():
    assert "programada para el paciente" in texto_notificacion("cita.created", {"id": 1})


def test_tipo_desconocido():
    with pytest.raises(MensajeInvalido):
        texto_notificacion("cita.borrada", CITA)


@pytest.mark.parametrize("cuerpo", [b"no es json", b"[1,2]", b'{"id": "x"}', b'{"cita": "texto"}', b"\xff\xfe"])
def test_mensajes_mal_formados(cuerpo):
    with pytest.raises(MensajeInvalido):
        leer_mensaje(cuerpo)


def test_deduplicador_recuerda_los_ultimos():
    d = Deduplicador(capacidad=2)
    for mid in ("a", "b", "c"):
        d.marcar(mid)
    assert not d.ya_procesado("a")  # el más viejo se olvida
    assert d.ya_procesado("b") and d.ya_procesado("c")
    assert not d.ya_procesado("")


# ── Política de ack / nack ────────────────────────────────────────────────────

class CanalFalso:
    def __init__(self):
        self.acks, self.nacks = [], []

    def basic_ack(self, delivery_tag):
        self.acks.append(delivery_tag)

    def basic_nack(self, delivery_tag, requeue):
        self.nacks.append((delivery_tag, requeue))


def entrega(tag=1, redelivered=False, routing_key="cita.created"):
    return SimpleNamespace(delivery_tag=tag, redelivered=redelivered, routing_key=routing_key)


@pytest.fixture
def consumidor():
    return Consumidor()


def test_mensaje_valido_se_notifica_y_confirma(consumidor):
    canal = CanalFalso()
    consumidor.al_recibir(canal, entrega(), None, mensaje())
    assert canal.acks == [1] and canal.nacks == []
    assert consumidor.procesados == 1
    assert consumidor.ultimas[-1].startswith("Cita 15 programada para Carlos Ruiz")


def test_duplicado_se_confirma_sin_notificar_dos_veces(consumidor):
    canal = CanalFalso()
    consumidor.al_recibir(canal, entrega(1), None, mensaje(message_id="m-9"))
    consumidor.al_recibir(canal, entrega(2), None, mensaje(message_id="m-9"))
    assert canal.acks == [1, 2]
    assert consumidor.procesados == 1 and consumidor.duplicados == 1
    assert len(consumidor.ultimas) == 1


def test_message_id_de_las_propiedades_si_falta_en_el_cuerpo(consumidor):
    canal = CanalFalso()
    cuerpo = json.dumps({"tipo": "cita.cancelled", "cita": CITA}).encode()
    props = SimpleNamespace(message_id="desde-props")
    consumidor.al_recibir(canal, entrega(1), props, cuerpo)
    consumidor.al_recibir(canal, entrega(2), props, cuerpo)
    assert consumidor.procesados == 1 and consumidor.duplicados == 1


def test_mensaje_invalido_se_rechaza_sin_reencolar(consumidor):
    canal = CanalFalso()
    consumidor.al_recibir(canal, entrega(), None, b"basura")
    assert canal.nacks == [(1, False)] and consumidor.rechazados == 1


def test_error_inesperado_se_reintenta_una_vez(consumidor, monkeypatch):
    def falla(texto):
        raise RuntimeError("fallo del canal de notificación")

    monkeypatch.setattr(consumidor, "_notificar", falla)
    canal = CanalFalso()
    consumidor.al_recibir(canal, entrega(1, redelivered=False), None, mensaje())
    consumidor.al_recibir(canal, entrega(2, redelivered=True), None, mensaje())
    assert canal.nacks == [(1, True), (2, False)]
    assert consumidor.procesados == 0 and consumidor.rechazados == 1


def test_mensaje_reintentado_tras_fallo_se_procesa(consumidor, monkeypatch):
    canal = CanalFalso()
    llamadas = {"n": 0}
    original = consumidor._notificar

    def falla_una_vez(texto):
        llamadas["n"] += 1
        if llamadas["n"] == 1:
            raise RuntimeError("temporal")
        original(texto)

    monkeypatch.setattr(consumidor, "_notificar", falla_una_vez)
    consumidor.al_recibir(canal, entrega(1), None, mensaje(message_id="m-r"))
    consumidor.al_recibir(canal, entrega(2, redelivered=True), None, mensaje(message_id="m-r"))
    assert canal.nacks == [(1, True)] and canal.acks == [2]
    assert consumidor.procesados == 1  # el primer intento fallido no lo marcó como procesado


def test_sin_rabbitmq_configurado(monkeypatch, consumidor):
    monkeypatch.setattr(settings, "RABBITMQ_URL", "")
    consumidor.iniciar()
    assert consumidor.estado == "sin configurar"


def test_health_expone_el_estado(monkeypatch):
    monkeypatch.setattr(settings, "RABBITMQ_URL", "")
    from fastapi.testclient import TestClient
    from src.app import app
    with TestClient(app) as c:
        datos = c.get("/api/health").json()
    assert datos["status"] == "ok" and datos["consumidor"] == "sin configurar"
