"""
Dashboard de citas (ADR-0001): cada indicador contra un conjunto de citas
calculado a mano, datos nuevos de la cita (edad, cancelada_en, reagendamientos)
y el tiempo real por SSE.
"""

import asyncio
from datetime import date, datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient

from src.app import app
from src.config.database import get_db
from src.config.settings import settings
from src.models.cita import Cita
from src.routers import admin_citas, estadisticas
from src.services import scheduling_service
from src.services.cambios import Difusor, flujo_sse
from src.services.completar_edades import completar_edades
from src.services.estadisticas_service import EstadisticasCitasService
from src.services.scheduling_service import ZONA_HORARIA, SchedulingService, edad_en
from tests.conftest import BENEFICIARIO_ID, COTIZANTE_ID, SEDE_ID

AHORA = datetime(2027, 3, 20, 10, 0, tzinfo=ZONA_HORARIA)  # sábado 20/03/2027, 10:00 en Bogotá


@pytest.fixture
def reloj(monkeypatch):
    monkeypatch.setattr(scheduling_service, "ahora", lambda: AHORA)


def _utc(texto: str) -> datetime:
    """Timestamps de auditoría: se guardan en UTC sin zona."""
    return datetime.fromisoformat(texto)


def _cita(db, n: int, fecha: str, hora: str, estado: str, *, afiliado: int, esp: int = 1, sede: int = 1,
          medico: int = 1, canal: str = "web", edad: int | None = None, beneficiario: int | None = None,
          recordatorio: bool = False, reagendamientos: int = 0, creado: str = "2027-03-01T15:00:00",
          cancelada: str | None = None):
    db.add(Cita(
        afiliado_id=afiliado, beneficiario_id=beneficiario, medico_id=medico, especialidad_id=esp,
        sede_id=sede, horario_id=1000 + n, paciente_nombre=f"Paciente {beneficiario or afiliado}",
        medico_nombre=f"Médico {medico}", especialidad_nombre=f"Especialidad {esp}",
        sede_nombre=f"Sede {sede}", fecha=date.fromisoformat(fecha), hora_inicio=time.fromisoformat(hora),
        hora_fin=time.fromisoformat(hora), estado=estado, canal=canal, paciente_edad=edad,
        recordatorio_enviado_en=_utc("2027-03-01T00:00:00") if recordatorio else None,
        reagendamientos=reagendamientos, creado_en=_utc(creado),
        cancelada_en=_utc(cancelada) if cancelada else None,
    ))


@pytest.fixture
def marzo(db):
    """
    Marzo 2027 (7 citas) + una de febrero y una de abril fuera del periodo.
    Oportunidad = fecha de la cita − día (en Colombia) en que se agendó.
    """
    # Paciente 100: atendida y dos inasistencias (inasistencia repetida)
    _cita(db, 1, "2027-03-05", "08:00", "completada", afiliado=100, edad=30, recordatorio=True)        # oport. 4
    _cita(db, 2, "2027-03-06", "09:00", "no_asistio", afiliado=100, edad=30, recordatorio=True,
          medico=1, creado="2027-03-02T15:00:00")                                                       # oport. 4
    # Agendada el 07/03 a las 03:00 UTC = 06/03 22:00 en Colombia → oportunidad 1 (no 0)
    _cita(db, 3, "2027-03-07", "09:00", "no_asistio", afiliado=100, edad=70, sede=2, medico=2,
          canal="admin", creado="2027-03-07T03:00:00")
    # Beneficiario; cancelada 1 h antes (14:00 UTC = 09:00 Colombia, cita a las 10:00)
    _cita(db, 4, "2027-03-10", "10:00", "cancelada", afiliado=101, beneficiario=200, edad=10, esp=2,
          medico=3, cancelada="2027-03-10T14:00:00")
    # Futura, reagendada dos veces, sin edad
    _cita(db, 5, "2027-03-25", "11:00", "programada", afiliado=102, esp=2, sede=2, medico=3,
          reagendamientos=2, creado="2027-03-15T15:00:00")                                              # oport. 10
    # Ya pasó y nadie la marcó: calidad del dato
    _cita(db, 6, "2027-03-15", "08:00", "programada", afiliado=103, edad=50, creado="2027-03-10T15:00:00")  # oport. 5
    # Cancelada 8 días antes (20/03 07:00 en Colombia → 28/03 08:00)
    _cita(db, 7, "2027-03-28", "08:00", "cancelada", afiliado=104, cancelada="2027-03-20T12:00:00")
    # Fuera del periodo
    _cita(db, 8, "2027-02-10", "08:00", "completada", afiliado=300, edad=40)
    _cita(db, 9, "2027-04-02", "08:00", "completada", afiliado=105, edad=40)
    db.commit()


def _calcular(db, **filtros):
    return EstadisticasCitasService(db).calcular(date(2027, 3, 1), date(2027, 3, 31), **filtros)


# ── Indicadores ───────────────────────────────────────────────────────────────

def test_resumen(db, marzo, reloj):
    r = _calcular(db).resumen
    assert r.total == 7
    assert r.por_estado == {"completada": 1, "no_asistio": 2, "cancelada": 2, "programada": 2}
    assert r.pct_atendidas == 33.3 and r.pct_inasistencia == 66.7   # sobre 3 resueltas
    assert r.pct_cancelacion == 28.6                                 # 2 de 7
    assert r.pacientes_distintos == 3                                # 100, 102, 103 (sin canceladas)
    assert r.oportunidad_promedio_dias == 4.8                        # (4 + 4 + 1 + 10 + 5) / 5
    assert r.reagendamientos == 2
    assert r.pasadas_sin_resolver == 1


def test_por_mes_y_periodo(db, marzo, reloj):
    datos = _calcular(db)
    assert [(m.mes, m.total, m.no_asistio, m.canceladas) for m in datos.por_mes] == [("2027-03", 7, 2, 2)]
    assert (datos.periodo.desde, datos.periodo.hasta) == (date(2027, 3, 1), date(2027, 3, 31))


def test_desgloses(db, marzo, reloj):
    datos = _calcular(db)
    esp = {g.clave: g for g in datos.por_especialidad}
    assert (esp["1"].total, esp["1"].completadas, esp["1"].no_asistio, esp["1"].canceladas) == (5, 1, 2, 1)
    assert esp["1"].pct_inasistencia == 66.7 and esp["1"].nombre == "Especialidad 1"
    assert esp["2"].total == 2 and esp["2"].pct_inasistencia is None  # sin citas resueltas: no 0 %
    assert [g.clave for g in datos.por_especialidad] == ["1", "2"]    # de más a menos citas
    assert {g.nombre: g.total for g in datos.por_canal} == {"Web": 6, "Administración": 1}
    assert {g.clave: g.total for g in datos.por_tipo_paciente} == {"titular": 6, "beneficiario": 1}
    assert {g.clave: g.total for g in datos.por_sede} == {"1": 5, "2": 2}
    assert datos.por_medico[0].clave == "1" and datos.por_medico[0].total == 4


def test_edad_en_rangos_fijos(db, marzo, reloj):
    edades = [(g.clave, g.total) for g in _calcular(db).por_edad]
    assert edades == [("0-17", 1), ("18-29", 0), ("30-44", 2), ("45-59", 1), ("60+", 1), ("sin_dato", 2)]


def test_cancelaciones_por_anticipacion(db, marzo, reloj):
    rangos = {g.clave: g.total for g in _calcular(db).cancelacion_anticipacion}
    assert rangos == {"menos_24h": 1, "1_3_dias": 0, "mas_3_dias": 1}


def test_efecto_del_recordatorio(db, marzo, reloj):
    e = _calcular(db).efecto_recordatorio
    assert (e.con_recordatorio_resueltas, e.con_recordatorio_pct_inasistencia) == (2, 50.0)
    assert (e.sin_recordatorio_resueltas, e.sin_recordatorio_pct_inasistencia) == (1, 100.0)


def test_inasistencia_repetida_y_pacientes_recientes(db, marzo, reloj):
    datos = _calcular(db)
    assert [(p.paciente_id, p.inasistencias) for p in datos.inasistencia_repetida] == [(100, 2)]
    # Desde el 19/09/2026, sin canceladas y sin filtros: 100, 102, 103, 300 (feb) y 105 (abr)
    assert datos.pacientes_con_cita_ultimos_6_meses == 5


def test_demanda_por_dia_y_hora_empieza_en_lunes(db, marzo, reloj):
    celdas = {(c.dia, c.hora): c.total for c in _calcular(db).demanda_dia_hora}
    # 05/03/2027 es viernes (4 con lunes = 0)
    assert date(2027, 3, 5).weekday() == 4 and celdas[(4, 8)] >= 1
    assert sum(celdas.values()) == 7


def test_filtro_por_especialidad(db, marzo, reloj):
    datos = _calcular(db, especialidad_id=2)
    assert datos.resumen.total == 2 and datos.periodo.especialidad_id == 2


def test_periodo_por_defecto_es_el_mes_en_curso(db, marzo, reloj):
    datos = EstadisticasCitasService(db).calcular()
    assert (datos.periodo.desde, datos.periodo.hasta) == (date(2027, 3, 1), date(2027, 3, 31))


def test_sin_citas_no_inventa_porcentajes(db, reloj):
    r = _calcular(db).resumen
    assert r.total == 0 and r.pct_atendidas is None and r.oportunidad_promedio_dias is None


# ── API ───────────────────────────────────────────────────────────────────────

@pytest.fixture
def api(db):
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_endpoint_exige_admin(api):
    assert api.get("/api/admin/estadisticas/citas").status_code in (401, 403)


def test_endpoint_devuelve_el_contrato(api, marzo, reloj):
    app.dependency_overrides[admin_citas.require_admin] = lambda: {"sub": "1", "role": "admin"}
    r = api.get("/api/admin/estadisticas/citas", params={"desde": "2027-03-01", "hasta": "2027-03-31"})
    assert r.status_code == 200, r.text
    assert r.json()["resumen"]["total"] == 7 and "demanda_dia_hora" in r.json()


@pytest.mark.parametrize("params,mensaje", [
    ({"desde": "2027-03-31", "hasta": "2027-03-01"}, "La fecha 'hasta' debe ser igual o posterior a 'desde'"),
    ({"desde": "2026-01-01", "hasta": "2027-03-01"}, "El periodo no puede superar 366 días"),
])
def test_periodo_invalido_da_422(api, reloj, params, mensaje):
    app.dependency_overrides[admin_citas.require_admin] = lambda: {"sub": "1", "role": "admin"}
    r = api.get("/api/admin/estadisticas/citas", params=params)
    assert r.status_code == 422 and r.json()["detail"] == mensaje


# ── Datos nuevos en la cita ───────────────────────────────────────────────────

@pytest.mark.parametrize("nacimiento,fecha,edad", [
    ("1985-03-15", date(2027, 3, 14), 41),   # un día antes del cumpleaños
    ("1985-03-15", date(2027, 3, 15), 42),   # el día del cumpleaños
    (None, date(2027, 3, 15), None),
    ("no-es-fecha", date(2027, 3, 15), None),
    ("2030-01-01", date(2027, 3, 15), None),  # nacimiento futuro: dato inválido
])
def test_edad_en(nacimiento, fecha, edad):
    assert edad_en(nacimiento, fecha) == edad


def test_agendar_guarda_la_edad_del_paciente_el_dia_de_la_cita(db, medical, users, eventos):
    svc = SchedulingService(db)
    titular = svc.agendar(COTIZANTE_ID, {"horario_id": 100})
    beneficiario = svc.agendar(COTIZANTE_ID, {"horario_id": 101, "beneficiario_id": BENEFICIARIO_ID})
    fecha = db.get(Cita, titular["id"]).fecha
    assert db.get(Cita, titular["id"]).paciente_edad == edad_en("1985-03-15", fecha)
    assert db.get(Cita, beneficiario["id"]).paciente_edad == edad_en("2015-06-01", fecha)  # la del paciente


def test_cancelar_guarda_cuando_y_reagendar_cuenta(db, medical, users, eventos):
    svc = SchedulingService(db)
    cita = svc.agendar(COTIZANTE_ID, {"horario_id": 100})
    svc.reagendar(cita["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)
    svc.reagendar(cita["id"], {"horario_id": 102}, afiliado_id=COTIZANTE_ID)
    assert db.get(Cita, cita["id"]).reagendamientos == 2
    svc.cancelar(cita["id"], afiliado_id=COTIZANTE_ID)
    assert db.get(Cita, cita["id"]).cancelada_en is not None


def test_completar_edades_de_citas_anteriores(db, users, monkeypatch):
    _cita(db, 1, "2027-03-15", "08:00", "completada", afiliado=COTIZANTE_ID)
    _cita(db, 2, "2027-03-16", "08:00", "completada", afiliado=COTIZANTE_ID, beneficiario=BENEFICIARIO_ID)
    _cita(db, 3, "2027-03-17", "08:00", "completada", afiliado=999)  # no existe en user-service
    db.commit()
    llamadas = []
    original = users.get_user
    monkeypatch.setattr("src.clients.user_client.get_user", lambda uid: llamadas.append(uid) or original(uid))
    assert completar_edades(db) == 2
    edades = {c.id: c.paciente_edad for c in db.query(Cita).order_by(Cita.id)}
    assert list(edades.values()) == [42, 11, None]
    assert sorted(llamadas) == sorted({COTIZANTE_ID, BENEFICIARIO_ID, 999})  # una vez por paciente


def test_completar_edades_se_detiene_si_user_service_no_responde(db, monkeypatch):
    _cita(db, 1, "2027-03-15", "08:00", "completada", afiliado=COTIZANTE_ID)
    db.commit()
    monkeypatch.setattr("src.clients.user_client.get_user", lambda uid: (None, "Servicio no disponible"))
    assert completar_edades(db) == 0


# ── Tiempo real (SSE) ─────────────────────────────────────────────────────────

class FuenteFalsa:
    def __init__(self):
        self.valor = (5, "cita.created")
        self.consultas = 0

    def ultimo(self):
        self.consultas += 1
        return self.valor


def test_difusor_no_consulta_sin_navegadores_conectados():
    fuente = FuenteFalsa()
    difusor = Difusor(fuente, intervalo_s=1)
    assert asyncio.run(difusor.revisar()) is False and fuente.consultas == 0


def test_difusor_avisa_a_todos_y_junta_cambios_seguidos():
    async def escenario():
        fuente = FuenteFalsa()
        difusor = Difusor(fuente, intervalo_s=1)
        a, b = difusor.suscribir(), difusor.suscribir()
        assert await difusor.revisar() is False           # primera pasada: línea base, sin aviso
        fuente.valor = (6, "cita.cancelled")
        assert await difusor.revisar() is True
        fuente.valor = (7, "cita.created")
        await difusor.revisar()                           # segundo cambio antes de que lean
        assert a.qsize() == b.qsize() == 1                # un solo aviso pendiente por navegador
        assert (await a.get())["tipo"] == "cita.cancelled"
        assert await difusor.revisar() is False           # sin cambios nuevos
        difusor.desuscribir(a)
        difusor.desuscribir(b)
        assert difusor.conectados == 0
    asyncio.run(escenario())


def test_flujo_sse_conecta_avisa_late_y_termina():
    async def escenario():
        difusor = Difusor(FuenteFalsa(), intervalo_s=1)

        async def no_desconectado():
            return False

        mensajes = []
        async for mensaje in flujo_sse(difusor, no_desconectado, duracion_s=0.25, latido_s=0.05):
            mensajes.append(mensaje)
            if len(mensajes) == 1:
                next(iter(difusor._suscriptores)).put_nowait({"ultimo_evento": 9, "tipo": "cita.created"})
        assert difusor.conectados == 0                    # al terminar se desuscribe
        return mensajes

    mensajes = asyncio.run(escenario())
    assert mensajes[0].startswith("retry: 5000\nevent: conectado")
    assert mensajes[1] == 'event: cambio\ndata: {"ultimo_evento": 9, "tipo": "cita.created"}\n\n'
    assert ": latido\n\n" in mensajes
    assert mensajes[-1].startswith("event: fin")


def test_flujo_sse_termina_si_el_navegador_se_va():
    async def escenario():
        difusor = Difusor(FuenteFalsa(), intervalo_s=1)

        async def desconectado():
            return True

        mensajes = [m async for m in flujo_sse(difusor, desconectado, duracion_s=10, latido_s=1)]
        return mensajes, difusor.conectados

    mensajes, conectados = asyncio.run(escenario())
    assert len(mensajes) == 1 and conectados == 0


def test_endpoint_stream(api, monkeypatch):
    app.dependency_overrides[admin_citas.require_admin] = lambda: {"sub": "1", "role": "admin"}
    app.dependency_overrides[estadisticas.get_difusor] = lambda: Difusor(FuenteFalsa(), intervalo_s=1)
    monkeypatch.setattr(settings, "DASHBOARD_SSE_DURACION_S", 0.2)
    monkeypatch.setattr(settings, "DASHBOARD_SSE_LATIDO_S", 0.05)
    with api.stream("GET", "/api/admin/estadisticas/stream") as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        assert r.headers["x-accel-buffering"] == "no"
        cuerpo = "".join(r.iter_text())
    assert "event: conectado" in cuerpo and "event: fin" in cuerpo
