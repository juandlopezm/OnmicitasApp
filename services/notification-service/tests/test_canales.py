"""Canales de notificación: correo (SMTP), webhook, despachador, contacto y consumidor."""

import hashlib
import hmac
import json
import threading
import urllib.error
from email import message_from_bytes, policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from src.canales import construir_canales
from src.canales import correo as modulo_correo
from src.canales.base import Canal, Contacto, Notificacion
from src.canales.correo import CanalCorreo
from src.canales.despachador import Despachador
from src.canales.webhook import CanalWebhook
from src.clientes.usuarios import ContactoNoDisponible, obtener_contacto
from src.config.settings import Settings, settings
from src.consumer.notificaciones import construir_notificacion, texto_notificacion
from src.consumer.rabbitmq_consumer import Consumidor
from tests.test_notificaciones import CITA, CanalFalso, entrega, mensaje

CITA_CON_TITULAR = {**CITA, "afiliado_id": 1}
CONTACTO = Contacto(afiliado_id=1, nombre="Carlos Ruiz", correo="carlos@example.com", telefono="300 123 4567")


def config(**cambios):
    """Settings con los valores por defecto y los cambios indicados."""
    base = {k: getattr(Settings, k) for k in dir(Settings) if k.isupper()}
    base.update(cambios)
    return SimpleNamespace(**base)


def notificacion(contacto=CONTACTO, tipo="cita.created"):
    return construir_notificacion("evt-1", tipo, CITA_CON_TITULAR, contacto)


# ── Servidor HTTP local (webhook y user-service) ──────────────────────────────

class ServidorPrueba:
    """Registra cada solicitud y responde con lo que diga `respuestas` (código, cuerpo)."""

    def __init__(self):
        self.solicitudes = []
        self.respuestas = []  # se consumen en orden; vacío → 200 {}
        servidor = self

        class Manejador(BaseHTTPRequestHandler):
            def _responder(self):
                largo = int(self.headers.get("Content-Length") or 0)
                servidor.solicitudes.append({
                    "metodo": self.command, "ruta": self.path,
                    # HTTP no distingue mayúsculas en cabeceras (urllib envía "X-omnicitas-firma")
                    "cabeceras": {k.lower(): v for k, v in self.headers.items()},
                    "cuerpo": self.rfile.read(largo),
                })
                codigo, cuerpo = servidor.respuestas.pop(0) if servidor.respuestas else (200, {})
                datos = json.dumps(cuerpo).encode()
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            do_GET = do_POST = _responder

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def cerrar(self):
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def servidor():
    s = ServidorPrueba()
    yield s
    s.cerrar()


# ── Contacto: teléfono internacional ──────────────────────────────────────────

@pytest.mark.parametrize("telefono,esperado", [
    ("3001234567", "+573001234567"),
    ("300 123 4567", "+573001234567"),
    ("+57 300 123 4567", "+573001234567"),
    ("0057 3001234567", "+573001234567"),
    ("573001234567", "+573001234567"),
    ("(605) 571 2345", "+576055712345"),
    ("", None),
    ("sin número", None),
    (None, None),
])
def test_telefono_internacional(telefono, esperado):
    assert Contacto(telefono=telefono).telefono_internacional("57") == esperado


# ── Registro de canales ───────────────────────────────────────────────────────

def test_por_defecto_solo_log():
    canales, problemas = construir_canales(config())
    assert [c.nombre for c in canales] == ["log"] and problemas == {}


def test_canal_sin_configuracion_queda_fuera_y_se_informa():
    canales, problemas = construir_canales(config(CANALES="log, EMAIL ,webhook,sms,log"))
    assert [c.nombre for c in canales] == ["log"]
    assert problemas["email"] == "falta SMTP_HOST"
    assert problemas["webhook"] == "falta WEBHOOK_URL"
    assert problemas["sms"].startswith("canal desconocido")


@pytest.mark.parametrize("cambios,problema", [
    ({"SMTP_SEGURIDAD": "tls"}, "SMTP_SEGURIDAD debe ser una de"),
    ({"SMTP_USUARIO": "cuenta"}, "falta SMTP_CLAVE"),
])
def test_correo_mal_configurado(cambios, problema):
    _, problemas = construir_canales(config(CANALES="email", SMTP_HOST="smtp.x", **cambios))
    assert problema in problemas["email"]


def test_webhook_url_sin_esquema():
    _, problemas = construir_canales(config(CANALES="webhook", WEBHOOK_URL="n8n.local/hook"))
    assert "http://" in problemas["webhook"]


# ── Canal correo ──────────────────────────────────────────────────────────────

class SMTPFalso:
    instancias = []

    def __init__(self, host, puerto, timeout=None, context=None):
        self.host, self.puerto, self.ssl = host, puerto, context is not None
        self.pasos, self.mensajes = [], []
        SMTPFalso.instancias.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.pasos.append("quit")

    def starttls(self, context=None):
        self.pasos.append("starttls")

    def login(self, usuario, clave):
        self.pasos.append(f"login:{usuario}")

    def send_message(self, mensaje):
        self.pasos.append("send")
        self.mensajes.append(mensaje)


@pytest.fixture
def smtp(monkeypatch):
    SMTPFalso.instancias = []
    monkeypatch.setattr(modulo_correo.smtplib, "SMTP", SMTPFalso)
    monkeypatch.setattr(modulo_correo.smtplib, "SMTP_SSL", SMTPFalso)
    return SMTPFalso


def test_correo_starttls_con_login(smtp):
    canal = CanalCorreo(config(SMTP_HOST="smtp.gmail.com", SMTP_USUARIO="cuenta", SMTP_CLAVE="clave"))
    canal.enviar(notificacion())
    (conexion,) = smtp.instancias
    assert (conexion.host, conexion.puerto, conexion.ssl) == ("smtp.gmail.com", 587, False)
    assert conexion.pasos == ["starttls", "login:cuenta", "send", "quit"]


def test_correo_mailpit_sin_seguridad_ni_login(smtp):
    canal = CanalCorreo(config(SMTP_HOST="mailpit", SMTP_PUERTO=1025, SMTP_SEGURIDAD="ninguna"))
    canal.enviar(notificacion())
    assert smtp.instancias[0].pasos == ["send", "quit"]


def test_correo_ssl(smtp):
    CanalCorreo(config(SMTP_HOST="smtp.x", SMTP_PUERTO=465, SMTP_SEGURIDAD="ssl")).enviar(notificacion())
    assert smtp.instancias[0].ssl is True and "starttls" not in smtp.instancias[0].pasos


def test_contenido_del_correo(smtp):
    CanalCorreo(config(SMTP_HOST="mailpit", SMTP_SEGURIDAD="ninguna")).enviar(notificacion())
    # policy.default decodifica el asunto (va en RFC 2047 por la raya «—»)
    correo = message_from_bytes(smtp.instancias[0].mensajes[0].as_bytes(), policy=policy.default)
    assert correo["To"] == "Carlos Ruiz <carlos@example.com>"
    assert correo["Subject"] == "OmniCitas — Cita programada (10/03/2027 a las 08:00)"
    assert correo["Message-ID"] == "<evt-1@omnicitas>"  # mismo evento → mismo id
    partes = {p.get_content_type(): p.get_payload(decode=True).decode() for p in correo.walk()
              if not p.is_multipart()}
    assert partes["text/plain"].startswith("Cita 15 programada para Carlos Ruiz")
    assert "Hola Carlos Ruiz," in partes["text/html"] and "Sede Norte" in partes["text/html"]


def test_html_escapa_los_datos():
    cita = {**CITA_CON_TITULAR, "paciente_nombre": "<script>alert(1)</script>"}
    n = construir_notificacion("e", "cita.created", cita, Contacto(nombre="<b>x</b>"))
    assert "<script>" not in n.html and "&lt;script&gt;" in n.html
    assert "<b>x</b>" not in n.html


def test_correo_no_aplica_sin_direccion():
    canal = CanalCorreo(config(SMTP_HOST="mailpit"))
    assert canal.aplica(notificacion(Contacto(afiliado_id=1))) is False


# ── Canal webhook ─────────────────────────────────────────────────────────────

def test_webhook_envia_json_con_token_y_firma(servidor):
    canal = CanalWebhook(config(WEBHOOK_URL=servidor.url + "/hook", WEBHOOK_TOKEN="tok",
                                WEBHOOK_SECRETO="secreto"))
    canal.enviar(notificacion())
    (s,) = servidor.solicitudes
    assert s["metodo"] == "POST" and s["ruta"] == "/hook"
    datos = json.loads(s["cuerpo"])
    assert datos["evento"] == "cita.created" and datos["id"] == "evt-1"
    assert datos["mensaje"].startswith("Cita 15 programada")
    assert datos["destinatario"] == {
        "afiliado_id": 1, "nombre": "Carlos Ruiz", "correo": "carlos@example.com",
        "telefono": "300 123 4567", "telefono_internacional": "+573001234567",
    }
    assert datos["cita"]["sede_nombre"] == "Sede Norte"
    assert s["cabeceras"]["authorization"] == "Bearer tok"
    assert s["cabeceras"]["x-omnicitas-evento"] == "evt-1"
    esperada = hmac.new(b"secreto", s["cuerpo"], hashlib.sha256).hexdigest()
    assert s["cabeceras"]["x-omnicitas-firma"] == f"sha256={esperada}"


def test_webhook_sin_seguridad_no_manda_cabeceras(servidor):
    CanalWebhook(config(WEBHOOK_URL=servidor.url)).enviar(notificacion())
    cabeceras = servidor.solicitudes[0]["cabeceras"]
    assert "authorization" not in cabeceras and "x-omnicitas-firma" not in cabeceras


def test_webhook_error_del_receptor_lanza(servidor):
    servidor.respuestas = [(500, {"error": "caído"})]
    with pytest.raises(urllib.error.HTTPError):
        CanalWebhook(config(WEBHOOK_URL=servidor.url)).enviar(notificacion())


# ── Despachador ───────────────────────────────────────────────────────────────

class CanalPrueba(Canal):
    def __init__(self, nombre, fallos=0, requiere_correo=False):
        self.nombre, self.fallos, self.requiere_correo = nombre, fallos, requiere_correo
        self.entregadas = []

    def aplica(self, n):
        return bool(n.contacto.correo) or not self.requiere_correo

    def enviar(self, n):
        if self.fallos:
            self.fallos -= 1
            raise ConnectionError("servidor caído")
        self.entregadas.append(n.message_id)


def test_despachador_reintenta_y_entrega():
    esperas = []
    canal = CanalPrueba("email", fallos=2)
    d = Despachador([canal], intentos=3, dormir=esperas.append)
    assert d.enviar(notificacion()) == {"email": "enviado"}
    assert canal.entregadas == ["evt-1"] and esperas == [1.0, 2.0]
    assert d.resumen()["email"] == {"enviados": 1, "omitidos": 0, "fallidos": 0, "ultimo_error": None}


def test_un_canal_caido_no_afecta_a_los_demas():
    caido, webhook = CanalPrueba("email", fallos=99), CanalPrueba("webhook")
    d = Despachador([caido, webhook], intentos=2, dormir=lambda s: None)
    assert d.enviar(notificacion()) == {"email": "fallido", "webhook": "enviado"}
    assert webhook.entregadas == ["evt-1"]
    assert d.resumen()["email"]["fallidos"] == 1
    assert "servidor caído" in d.resumen()["email"]["ultimo_error"]


def test_canal_que_no_aplica_se_omite():
    canal = CanalPrueba("email", requiere_correo=True)
    d = Despachador([canal], dormir=lambda s: None)
    assert d.enviar(notificacion(Contacto(afiliado_id=1))) == {"email": "omitido"}
    assert canal.entregadas == [] and d.resumen()["email"]["omitidos"] == 1


# ── Contacto desde user-service ───────────────────────────────────────────────

def test_obtener_contacto(servidor):
    servidor.respuestas = [(200, {"id": 1, "nombres": "Carlos", "apellidos": "Ruiz",
                                  "correo": "carlos@example.com", "telefono": "3001234567"})]
    contacto = obtener_contacto(1, servidor.url)
    assert servidor.solicitudes[0]["ruta"] == "/internal/users/1"
    assert contacto == Contacto(afiliado_id=1, nombre="Carlos Ruiz",
                                correo="carlos@example.com", telefono="3001234567")


def test_afiliado_inexistente_da_contacto_vacio(servidor):
    servidor.respuestas = [(404, {"detail": "Usuario no encontrado"})]
    assert obtener_contacto(7, servidor.url) == Contacto(afiliado_id=7)


def test_user_service_caido_lanza_tras_reintentar(servidor):
    servidor.respuestas = [(503, {}), (503, {})]
    with pytest.raises(ContactoNoDisponible):
        obtener_contacto(1, servidor.url, dormir=lambda s: None)
    assert len(servidor.solicitudes) == 2


def test_sin_url_o_sin_afiliado():
    assert obtener_contacto(1, "") == Contacto(afiliado_id=1)
    assert obtener_contacto(None, "http://x") == Contacto()


# ── Consumidor de punta a punta (RabbitMQ simulado, HTTP real) ────────────────

@pytest.fixture
def consumidor_webhook(monkeypatch, servidor):
    monkeypatch.setattr(settings, "CANALES", "log,webhook")
    monkeypatch.setattr(settings, "WEBHOOK_URL", servidor.url + "/hook")
    monkeypatch.setattr(settings, "USER_SERVICE_URL", servidor.url)
    monkeypatch.setattr(settings, "INTENTOS", 1)
    return Consumidor()


def test_evento_llega_al_webhook_con_el_contacto_del_titular(consumidor_webhook, servidor):
    servidor.respuestas = [(200, {"nombres": "Carlos", "apellidos": "Ruiz",
                                  "correo": "carlos@example.com", "telefono": "3001234567"})]
    canal = CanalFalso()
    consumidor_webhook.al_recibir(canal, entrega(), None, mensaje(cita=CITA_CON_TITULAR))
    assert canal.acks == [1]
    usuario, hook = servidor.solicitudes
    assert usuario["ruta"] == "/internal/users/1" and hook["ruta"] == "/hook"
    assert json.loads(hook["cuerpo"])["destinatario"]["correo"] == "carlos@example.com"
    assert consumidor_webhook.despachador.resumen()["webhook"]["enviados"] == 1


def test_user_service_caido_igual_notifica_sin_contacto(consumidor_webhook, servidor, monkeypatch):
    monkeypatch.setattr("src.consumer.rabbitmq_consumer.obtener_contacto",
                        lambda *a, **k: (_ for _ in ()).throw(ContactoNoDisponible("caído")))
    canal = CanalFalso()
    consumidor_webhook.al_recibir(canal, entrega(), None, mensaje(cita=CITA_CON_TITULAR))
    assert canal.acks == [1] and consumidor_webhook.sin_contacto == 1
    destinatario = json.loads(servidor.solicitudes[0]["cuerpo"])["destinatario"]
    assert destinatario["afiliado_id"] == 1 and destinatario["correo"] is None


def test_webhook_caido_no_reencola_el_mensaje(consumidor_webhook, servidor):
    servidor.respuestas = [(200, {"correo": "c@example.com"}), (500, {})]
    canal = CanalFalso()
    consumidor_webhook.al_recibir(canal, entrega(), None, mensaje(cita=CITA_CON_TITULAR))
    # El fallo queda en /api/health; reencolar reenviaría también los canales que sí funcionaron
    assert canal.acks == [1] and canal.nacks == []
    assert consumidor_webhook.despachador.resumen()["webhook"]["fallidos"] == 1


def test_tipo_desconocido_se_rechaza_sin_consultar_user_service(consumidor_webhook, servidor):
    canal = CanalFalso()
    consumidor_webhook.al_recibir(canal, entrega(), None, mensaje(tipo="cita.borrada", cita=CITA_CON_TITULAR))
    assert canal.nacks == [(1, False)] and servidor.solicitudes == []


def test_texto_del_recordatorio():
    assert texto_notificacion("cita.reminder", CITA) == (
        "Recordatorio: Carlos Ruiz tiene cita el 10/03/2027 a las 08:00 con Ana Pérez "
        "en Sede Norte. Si no puede asistir, cancélela en OmniCitas para liberar el turno."
    )


def test_health_muestra_los_canales(monkeypatch):
    monkeypatch.setattr(settings, "RABBITMQ_URL", "")
    from fastapi.testclient import TestClient
    from src.app import app
    with TestClient(app) as c:
        datos = c.get("/api/health").json()
    assert "log" in datos["canales"] and datos["canales_desactivados"] == {}


# ── Lista de espera: oferta de cupo (ADR-0002) ────────────────────────────────

OFERTA = {
    **CITA_CON_TITULAR, "fecha": "2027-03-21", "hora_inicio": "16:00:00",
    "oferta_url": "https://omnicitas.co/oferta/tok123", "oferta_vence_hora": "10:30",
}


def test_texto_de_la_oferta_lleva_enlace_y_plazo():
    texto = texto_notificacion("cita.cupo_ofrecido", OFERTA)
    assert texto.startswith("Se liberó un cupo de Medicina General para Carlos Ruiz: el 21/03/2027 a las 16:00")
    assert "antes de las 10:30 en https://omnicitas.co/oferta/tok123" in texto


def test_correo_de_la_oferta_tiene_boton_y_va_al_titular(smtp):
    n = construir_notificacion("evt-9", "cita.cupo_ofrecido", OFERTA, CONTACTO)
    assert n.asunto.startswith("OmniCitas — Se liberó un cupo para usted")
    assert "href='https://omnicitas.co/oferta/tok123'" in n.html and "Tomar este cupo" in n.html
    CanalCorreo(config(SMTP_HOST="mailpit", SMTP_SEGURIDAD="ninguna")).enviar(n)
    assert smtp.instancias[0].mensajes[0]["To"] == "Carlos Ruiz <carlos@example.com>"


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", None, 123])
def test_boton_solo_con_enlaces_http(url):
    n = construir_notificacion("evt-9", "cita.cupo_ofrecido", {**OFERTA, "oferta_url": url}, CONTACTO)
    assert "<a href" not in n.html


def test_webhook_recibe_el_enlace_para_whatsapp(servidor):
    n = construir_notificacion("evt-9", "cita.cupo_ofrecido", OFERTA, CONTACTO)
    CanalWebhook(config(WEBHOOK_URL=servidor.url)).enviar(n)
    datos = json.loads(servidor.solicitudes[0]["cuerpo"])
    assert datos["evento"] == "cita.cupo_ofrecido"
    assert datos["cita"]["oferta_url"] == "https://omnicitas.co/oferta/tok123"
    assert datos["destinatario"]["telefono_internacional"] == "+573001234567"


def test_el_consumidor_acepta_el_evento_nuevo(monkeypatch):
    monkeypatch.setattr(settings, "USER_SERVICE_URL", "")
    consumidor = Consumidor()
    canal = CanalFalso()
    consumidor.al_recibir(canal, entrega(routing_key="cita.cupo_ofrecido"), None,
                          mensaje(tipo="cita.cupo_ofrecido", cita=OFERTA))
    assert canal.acks == [1] and consumidor.ultimas[-1].startswith("Se liberó un cupo")
