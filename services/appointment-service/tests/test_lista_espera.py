"""
Lista de espera (ADR-0002): solicitudes, asignador, ofertas y API.

Reloj fijo: sábado 20/03/2027 10:00 en Bogotá. Los horarios del FakeMedical se
mueven al 21/03 (22–23 h después: menos que CITAS_ANTICIPACION_HORAS, que es
justo el caso que la lista de espera debe poder ofrecer).
"""

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.app import app
from src.config.database import get_db
from src.config.settings import settings
from src.models.cita import Cita
from src.models.evento_pendiente import EventoPendiente
from src.models.lista_espera import TAREA_ASIGNADOR, OfertaCupo, SolicitudEspera, TareaControl
from src.routers import admin_citas, management
from src.schemas_lista_espera import SolicitudCrear
from src.services import event_publisher
from src.services.citas import reglas
from src.services.asignador import Asignador, hash_token
from src.services.lista_espera_service import ListaEsperaService
from src.services.ofertas_service import OfertasService
from src.services.citas.reglas import ZONA_HORARIA
from src.services.scheduling_service import SchedulingService
from tests.conftest import (
    BENEFICIARIO_AJENO_ID, BENEFICIARIO_ID, COTIZANTE_ID, ESPECIALIDAD_ID, MEDICO_ID, OTRO_COTIZANTE_ID,
)

AHORA = datetime(2027, 3, 20, 10, 0, tzinfo=ZONA_HORARIA)
AHORA_UTC = AHORA.astimezone(timezone.utc).replace(tzinfo=None)
MANANA = "2027-03-21"


@pytest.fixture
def entorno(db, medical, users, monkeypatch):
    """Reloj fijo, horarios de mañana y la fila de control del asignador."""
    monkeypatch.setattr(reglas, "ahora", lambda: AHORA)
    for h in medical.horarios.values():
        h["fecha"] = MANANA
    db.add(TareaControl(nombre=TAREA_ASIGNADOR))
    db.commit()
    return medical


def anotar(db, afiliado=COTIZANTE_ID, beneficiario=None, especialidad=ESPECIALIDAD_ID, prioridad=0, **extra):
    datos = SolicitudCrear(especialidad_id=especialidad, beneficiario_id=beneficiario,
                           desde=date(2027, 3, 20), hasta=date(2027, 3, 31), **extra)
    return ListaEsperaService(db).crear(afiliado, datos, prioridad=prioridad)


def asignar(db, medical):
    # Dependencias inyectadas: el catálogo falso y el reloj, sin parchar módulos
    return Asignador(db, catalogo=medical, reloj=lambda: AHORA).ejecutar()


def ofertas_enviadas(db) -> list[dict]:
    filas = db.query(EventoPendiente).filter_by(routing_key="cita.cupo_ofrecido").order_by(EventoPendiente.id)
    return [json.loads(e.payload) for e in filas]


def token_de(evento: dict) -> str:
    return evento["oferta_url"].rsplit("/", 1)[1]


def ofertas_service(db, minutos_despues=0):
    return OfertasService(db, reloj=lambda: AHORA_UTC + timedelta(minutes=minutos_despues))


def _status(exc_info) -> int:
    return exc_info.value.status_code


# ── Solicitudes ───────────────────────────────────────────────────────────────

def test_paciente_se_anota_con_datos_del_servidor(db, entorno):
    s = anotar(db, beneficiario=BENEFICIARIO_ID, medico_id=MEDICO_ID)
    assert (s.estado, s.prioridad, s.creado_por) == ("activa", 0, "paciente")
    assert s.paciente_nombre == "Sofía Ruiz"            # el beneficiario, no el titular
    assert (s.especialidad_nombre, s.medico_nombre) == ("Medicina General", "Ana Pérez")


@pytest.mark.parametrize("desde,hasta,mensaje", [
    (date(2027, 3, 19), date(2027, 3, 25), "La fecha 'desde' no puede ser anterior a hoy"),
    (date(2027, 3, 20), date(2027, 5, 20), "El rango puede llegar hasta 60 días adelante"),
])
def test_rango_invalido(db, entorno, desde, hasta, mensaje):
    with pytest.raises(HTTPException) as exc:
        ListaEsperaService(db).crear(COTIZANTE_ID, SolicitudCrear(
            especialidad_id=ESPECIALIDAD_ID, desde=desde, hasta=hasta))
    assert _status(exc) == 422 and exc.value.detail == mensaje


def test_no_se_anota_quien_ya_tiene_cita_en_la_especialidad(db, entorno):
    SchedulingService(db).agendar(COTIZANTE_ID, {"horario_id": 100}, admin=True)
    with pytest.raises(HTTPException) as exc:
        anotar(db)
    assert _status(exc) == 409 and "Ya tiene una cita activa" in exc.value.detail


def test_una_sola_solicitud_activa_por_paciente_y_especialidad(db, entorno):
    anotar(db)
    with pytest.raises(HTTPException) as exc:
        anotar(db)
    assert _status(exc) == 409 and exc.value.detail == "Ya está en la lista de espera de esta especialidad"
    anotar(db, especialidad=6)                           # otra especialidad sí
    anotar(db, beneficiario=BENEFICIARIO_ID)             # su beneficiario también


def test_mismas_reglas_de_paciente_que_al_agendar(db, entorno):
    with pytest.raises(HTTPException) as exc:
        anotar(db, beneficiario=BENEFICIARIO_AJENO_ID)
    assert _status(exc) == 403


def test_medico_de_otra_especialidad(db, entorno):
    with pytest.raises(HTTPException) as exc:
        anotar(db, medico_id=11)                         # Luis Gómez es de Odontología
    assert _status(exc) == 422 and "no atiende esa especialidad" in exc.value.detail


def test_cancelar_propia_ajena_y_ya_cancelada(db, entorno):
    s = anotar(db)
    servicio = ListaEsperaService(db)
    with pytest.raises(HTTPException) as exc:
        servicio.cancelar(s.id, afiliado_id=OTRO_COTIZANTE_ID)
    assert _status(exc) == 404                           # la ajena "no existe" para él
    assert servicio.cancelar(s.id, afiliado_id=COTIZANTE_ID).estado == "cancelada"
    with pytest.raises(HTTPException) as exc:
        servicio.cancelar(s.id, afiliado_id=COTIZANTE_ID)
    assert _status(exc) == 409


# ── Asignador ─────────────────────────────────────────────────────────────────

def test_ofrece_por_prioridad_y_antiguedad_hasta_n_por_horario(db, entorno):
    a = anotar(db, afiliado=COTIZANTE_ID)
    b = anotar(db, afiliado=COTIZANTE_ID, beneficiario=BENEFICIARIO_ID)
    c = anotar(db, afiliado=OTRO_COTIZANTE_ID)
    urgente = anotar(db, afiliado=OTRO_COTIZANTE_ID, beneficiario=BENEFICIARIO_AJENO_ID, prioridad=2)

    resumen = asignar(db, entorno)
    assert resumen.ejecutado and resumen.ofertas_creadas == 4
    ofertas = {o.solicitud_id: o for o in db.query(OfertaCupo)}
    # El primer horario (08:00) va a los 3 primeros en orden de atención; el 4.º recibe el siguiente
    assert {s: ofertas[s].horario_id for s in (urgente.id, a.id, b.id)} == {urgente.id: 100, a.id: 100, b.id: 100}
    assert ofertas[c.id].horario_id == 101
    assert all(o.estado == "pendiente" for o in ofertas.values())


def test_el_evento_lleva_el_enlace_y_en_la_base_solo_queda_el_hash(db, entorno):
    s = anotar(db)
    asignar(db, entorno)
    (evento,) = ofertas_enviadas(db)
    assert evento["oferta_url"].startswith(f"{settings.APP_PUBLIC_URL}/oferta/")
    assert evento["afiliado_id"] == COTIZANTE_ID and evento["especialidad_nombre"] == "Medicina General"
    oferta = db.query(OfertaCupo).one()
    assert oferta.token_hash == hash_token(token_de(evento)) and token_de(evento) not in oferta.token_hash
    assert oferta.solicitud_id == s.id and oferta.sede_nombre == "Sede Norte"


def test_vence_a_los_30_min_o_antes_de_la_cita(db, entorno):
    anotar(db)
    asignar(db, entorno)
    oferta = db.query(OfertaCupo).one()
    assert oferta.vence_en == AHORA_UTC + timedelta(minutes=30)


def test_respeta_preferencias_de_medico_y_rango(db, entorno):
    anotar(db, medico_id=MEDICO_ID)
    s2 = ListaEsperaService(db).crear(OTRO_COTIZANTE_ID, SolicitudCrear(
        especialidad_id=ESPECIALIDAD_ID, desde=date(2027, 3, 25), hasta=date(2027, 3, 31)))
    asignar(db, entorno)
    ofrecidas = {o.solicitud_id for o in db.query(OfertaCupo)}
    assert s2.id not in ofrecidas                        # los cupos del 21 están fuera de su rango


def test_no_ofrece_cupos_antes_de_la_anticipacion_minima(db, entorno):
    for h in entorno.horarios.values():
        h["fecha"] = "2027-03-20"                        # hoy 08:00–09:30: ya pasaron o faltan < 2 h
    anotar(db)
    assert asignar(db, entorno).ofertas_creadas == 0


def test_no_repite_ofertas_y_completa_hasta_n(db, entorno, monkeypatch):
    monkeypatch.setattr(settings, "LISTA_ESPERA_OFERTAS_SIMULTANEAS", 1)
    a = anotar(db)
    b = anotar(db, beneficiario=BENEFICIARIO_ID)
    asignar(db, entorno)
    # Con N = 1: a recibe 08:00, b recibe 08:30 (08:00 ya tiene su oferta pendiente)
    assert {o.solicitud_id: o.horario_id for o in db.query(OfertaCupo)} == {a.id: 100, b.id: 101}
    assert asignar(db, entorno).ofertas_creadas == 0     # nadie recibe una segunda pendiente


def test_vence_ofertas_y_solicitudes_y_cierra_las_que_ya_tienen_cita(db, entorno):
    vieja = anotar(db, afiliado=OTRO_COTIZANTE_ID)
    vieja.hasta = date(2027, 3, 19)                      # su rango ya terminó
    con_cita = anotar(db, especialidad=6)
    db.commit()
    SchedulingService(db).agendar(COTIZANTE_ID, {"horario_id": 200}, admin=True)  # agenda Odontología por su cuenta
    anotar(db)

    primera = asignar(db, entorno)
    assert (primera.solicitudes_vencidas, primera.solicitudes_cerradas, primera.ofertas_creadas) == (1, 1, 1)
    db.expire_all()
    assert db.get(SolicitudEspera, vieja.id).estado == "vencida"
    assert db.get(SolicitudEspera, con_cita.id).estado == "cerrada"

    oferta = db.query(OfertaCupo).one()
    oferta.vence_en = AHORA_UTC - timedelta(minutes=1)   # nadie respondió a tiempo
    db.commit()
    assert asignar(db, entorno).ofertas_vencidas == 1


def test_solo_una_replica_por_vuelta(db, entorno):
    db.query(TareaControl).delete()                       # sin fila de control = otra réplica la tiene
    db.commit()
    anotar(db)
    assert asignar(db, entorno).ejecutado is False and db.query(OfertaCupo).count() == 0


def test_medical_caido_no_detiene_la_vuelta(db, entorno):
    anotar(db)
    entorno.caido = True
    resumen = asignar(db, entorno)
    assert resumen.ejecutado and resumen.ofertas_creadas == 0


# ── Ofertas ───────────────────────────────────────────────────────────────────

@pytest.fixture
def con_oferta(db, entorno):
    anotar(db, beneficiario=BENEFICIARIO_ID)
    anotar(db, afiliado=OTRO_COTIZANTE_ID)               # recibe el mismo cupo (N = 3)
    asignar(db, entorno)
    return [token_de(e) for e in ofertas_enviadas(db)]


def test_ver_muestra_solo_datos_minimos(db, con_oferta):
    vista = ofertas_service(db).ver(con_oferta[0])
    assert (vista.estado, vista.paciente, vista.especialidad) == ("pendiente", "Sofía", "Medicina General")
    assert (vista.fecha, vista.hora_inicio) == (date(2027, 3, 21), "08:00")
    assert ofertas_service(db, minutos_despues=31).ver(con_oferta[0]).estado == "vencida"


def test_aceptar_crea_la_cita_y_anula_las_demas_ofertas_del_cupo(db, entorno, con_oferta):
    aceptado = ofertas_service(db).aceptar(con_oferta[0])
    cita = db.get(Cita, aceptado.cita_id)
    # 22 h antes de la cita: el paciente no podría agendarla; la oferta sí
    assert (cita.canal, cita.beneficiario_id, cita.horario_id) == ("lista_espera", BENEFICIARIO_ID, 100)
    assert entorno.horarios[100]["estado"] == "ocupado"
    estados = {o.solicitud_id: o.estado for o in db.query(OfertaCupo)}
    assert sorted(estados.values()) == ["aceptada", "anulada"]
    solicitud = db.query(SolicitudEspera).filter_by(beneficiario_id=BENEFICIARIO_ID).one()
    assert (solicitud.estado, solicitud.cita_id) == ("atendida", cita.id)
    assert db.query(EventoPendiente).filter_by(routing_key="cita.created").count() == 1


def test_aceptar_dos_veces_devuelve_la_misma_cita(db, con_oferta):
    primera = ofertas_service(db).aceptar(con_oferta[0])
    segunda = ofertas_service(db).aceptar(con_oferta[0])
    assert primera == segunda and db.query(Cita).count() == 1


def test_la_otra_persona_ya_no_puede_tomar_el_cupo(db, con_oferta):
    ofertas_service(db).aceptar(con_oferta[0])
    with pytest.raises(HTTPException) as exc:
        ofertas_service(db).aceptar(con_oferta[1])
    assert _status(exc) == 409 and "ya no está disponible" in exc.value.detail


def test_cupo_tomado_por_fuera_anula_la_oferta_y_la_solicitud_sigue(db, entorno, con_oferta):
    entorno.ocupar_horario(100)                          # alguien lo tomó desde la web
    with pytest.raises(HTTPException) as exc:
        ofertas_service(db).aceptar(con_oferta[0])
    assert _status(exc) == 409 and exc.value.detail.startswith("Otra persona tomó este cupo primero")
    oferta = db.query(OfertaCupo).filter_by(token_hash=hash_token(con_oferta[0])).one()
    assert oferta.estado == "anulada" and db.get(SolicitudEspera, oferta.solicitud_id).estado == "activa"


def test_si_ya_agendo_por_su_cuenta_se_cierra_la_solicitud(db, entorno, con_oferta):
    SchedulingService(db).agendar(COTIZANTE_ID, {"horario_id": 102, "beneficiario_id": BENEFICIARIO_ID}, admin=True)
    with pytest.raises(HTTPException):
        ofertas_service(db).aceptar(con_oferta[0])
    solicitud = db.query(SolicitudEspera).filter_by(beneficiario_id=BENEFICIARIO_ID).one()
    assert solicitud.estado == "cerrada"


def test_si_medical_no_responde_la_oferta_sigue_pendiente(db, entorno, con_oferta, monkeypatch):
    monkeypatch.setattr("src.clients.medical_client.get_horario", lambda hid: None)
    with pytest.raises(HTTPException) as exc:
        ofertas_service(db).aceptar(con_oferta[0])
    assert _status(exc) == 503
    assert db.query(OfertaCupo).filter_by(token_hash=hash_token(con_oferta[0])).one().estado == "pendiente"


def test_oferta_vencida_no_se_puede_aceptar(db, con_oferta):
    with pytest.raises(HTTPException) as exc:
        ofertas_service(db, minutos_despues=31).aceptar(con_oferta[0])
    assert _status(exc) == 409 and "venció" in exc.value.detail


def test_rechazar_deja_la_solicitud_activa_y_es_idempotente(db, con_oferta):
    ofertas_service(db).rechazar(con_oferta[0])
    ofertas_service(db).rechazar(con_oferta[0])
    oferta = db.query(OfertaCupo).filter_by(token_hash=hash_token(con_oferta[0])).one()
    assert oferta.estado == "rechazada" and db.get(SolicitudEspera, oferta.solicitud_id).estado == "activa"


def test_enlace_invalido(db, con_oferta):
    with pytest.raises(HTTPException) as exc:
        ofertas_service(db).ver("no-es-un-token")
    assert _status(exc) == 404


# ── Outbox: el enlace no queda guardado después de publicar ───────────────────

def test_al_publicar_se_borra_el_enlace_de_la_copia_guardada(db, con_oferta, monkeypatch):
    publicados = []

    class Canal:
        def basic_publish(self, exchange, routing_key, body, properties, mandatory):
            publicados.append(json.loads(body))

    class Conexion:
        def close(self):
            pass

    monkeypatch.setattr(settings, "RABBITMQ_URL", "amqp://x")
    monkeypatch.setattr(event_publisher, "_abrir_canal", lambda: (Conexion(), Canal()))
    event_publisher.publicar_pendientes(db)
    enviados = [m["cita"]["oferta_url"] for m in publicados if m["tipo"] == "cita.cupo_ofrecido"]
    assert len(enviados) == 2 and all("/oferta/" in url for url in enviados)   # al broker va completo
    assert all(e["oferta_url"] == "[enviado]" for e in ofertas_enviadas(db))     # en la base, ya no


# ── API ───────────────────────────────────────────────────────────────────────

@pytest.fixture
def api(db, entorno):
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_api_paciente(api):
    app.dependency_overrides[management.require_afiliado] = lambda: {"sub": str(COTIZANTE_ID), "role": "afiliado"}
    r = api.post("/api/lista-espera", json={"especialidad_id": ESPECIALIDAD_ID, "desde": "2027-03-20",
                                            "hasta": "2027-03-31"})
    assert r.status_code == 201, r.text
    assert [s["id"] for s in api.get("/api/lista-espera").json()] == [r.json()["id"]]
    assert api.delete(f"/api/lista-espera/{r.json()['id']}").json()["estado"] == "cancelada"


def test_api_rango_al_reves_da_422_en_espanol(api):
    app.dependency_overrides[management.require_afiliado] = lambda: {"sub": str(COTIZANTE_ID), "role": "afiliado"}
    r = api.post("/api/lista-espera", json={"especialidad_id": ESPECIALIDAD_ID, "desde": "2027-03-25",
                                            "hasta": "2027-03-20"})
    assert r.status_code == 422 and "posterior a 'desde'" in r.json()["detail"]


def test_api_admin(api, db):
    app.dependency_overrides[admin_citas.require_admin] = lambda: {"sub": "1", "role": "admin"}
    r = api.post("/api/admin/lista-espera", json={"afiliado_id": OTRO_COTIZANTE_ID, "prioridad": 1,
                                                  "especialidad_id": ESPECIALIDAD_ID,
                                                  "desde": "2027-03-20", "hasta": "2027-03-31"})
    assert r.status_code == 201 and r.json()["creado_por"] == "admin"
    sid = r.json()["id"]
    assert api.put(f"/api/admin/lista-espera/{sid}/prioridad", json={"prioridad": 2}).json()["prioridad"] == 2
    lista = api.get("/api/admin/lista-espera", params={"estado": "activa", "pagina": 1, "limite": 10})
    assert lista.headers["X-Total-Count"] == "1"
    assert api.get(f"/api/admin/lista-espera/{sid}/ofertas").json() == []


def test_api_oferta_publica_sin_sesion(api, db, entorno):
    anotar(db)
    asignar(db, entorno)
    token = token_de(ofertas_enviadas(db)[0])
    assert api.get(f"/api/ofertas-cupo/{token}").json()["paciente"] == "Carlos"
    assert api.post(f"/api/ofertas-cupo/{token}/rechazar").status_code == 204
    assert api.post(f"/api/ofertas-cupo/{token}/aceptar").status_code == 409
