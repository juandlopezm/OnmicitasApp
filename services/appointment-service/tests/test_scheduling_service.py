"""Unit tests for SchedulingService: ownership, active states and server-side snapshot data."""

import pytest
from fastapi import HTTPException

from src.models.cita import Cita
from src.repositories.cita_repository import CitaRepository
from src.services.scheduling_service import SchedulingService
from tests.conftest import (
    BENEFICIARIO_AJENO_ID,
    BENEFICIARIO_ID,
    COTIZANTE_ID,
    ESPECIALIDAD_ID,
    OTRO_COTIZANTE_ID,
)


def _agendar(db, afiliado_id=COTIZANTE_ID, admin=False, **body):
    body.setdefault("horario_id", 100)
    return SchedulingService(db).agendar(afiliado_id, body, admin=admin)


def _status(exc_info) -> int:
    return exc_info.value.status_code


# ── Agendar ───────────────────────────────────────────────────────────────────

def test_agendar_toma_especialidad_y_nombres_del_servidor(db, medical, users, eventos):
    cita = _agendar(
        db,
        especialidad_id=ESPECIALIDAD_ID,
        medico_nombre="Dr. Inventado",
        especialidad_nombre="Cardiología falsa",
        sede_nombre="Sede falsa",
    )

    assert cita["especialidad_id"] == ESPECIALIDAD_ID
    assert cita["medico_nombre"] == "Ana Pérez"
    assert cita["especialidad_nombre"] == "Medicina General"
    assert cita["sede_nombre"] == "Sede Norte"
    assert cita["paciente_nombre"] == "Carlos Ruiz"
    assert cita["hora_inicio"] == "08:00:00"
    assert medical.horarios[100]["estado"] == "ocupado"
    assert [rk for rk, _ in eventos] == ["cita.created"]


def test_agendar_sin_especialidad_en_body_usa_la_del_medico(db, medical, users, eventos):
    cita = _agendar(db)
    assert cita["especialidad_id"] == ESPECIALIDAD_ID


def test_agendar_rechaza_especialidad_que_no_corresponde_al_horario(db, medical, users, eventos):
    with pytest.raises(HTTPException) as exc:
        _agendar(db, especialidad_id=99)
    assert _status(exc) == 422
    assert medical.ocupaciones == []


def test_agendar_para_beneficiario_propio(db, medical, users, eventos):
    cita = _agendar(db, beneficiario_id=BENEFICIARIO_ID)
    assert cita["beneficiario_id"] == BENEFICIARIO_ID
    assert cita["paciente_nombre"] == "Sofía Ruiz"


@pytest.mark.parametrize("beneficiario_id", [BENEFICIARIO_AJENO_ID, OTRO_COTIZANTE_ID])
def test_agendar_rechaza_beneficiario_de_otro_afiliado(db, medical, users, eventos, beneficiario_id):
    with pytest.raises(HTTPException) as exc:
        _agendar(db, beneficiario_id=beneficiario_id)
    assert _status(exc) == 403
    assert medical.ocupaciones == []
    assert db.query(Cita).count() == 0


def test_admin_tampoco_puede_mezclar_beneficiario_ajeno(db, medical, users, eventos):
    with pytest.raises(HTTPException) as exc:
        _agendar(db, admin=True, beneficiario_id=BENEFICIARIO_AJENO_ID)
    assert _status(exc) == 403


def test_agendar_rechaza_afiliado_inactivo(db, medical, users, eventos):
    users.usuarios[COTIZANTE_ID]["estado"] = "inactivo"
    with pytest.raises(HTTPException) as exc:
        _agendar(db)
    assert _status(exc) == 403


def test_agendar_rechaza_beneficiario_inactivo(db, medical, users, eventos):
    users.usuarios[BENEFICIARIO_ID]["estado"] = "suspendido"
    with pytest.raises(HTTPException) as exc:
        _agendar(db, beneficiario_id=BENEFICIARIO_ID)
    assert _status(exc) == 422


def test_agendar_beneficiario_inexistente_da_404(db, medical, users, eventos):
    with pytest.raises(HTTPException) as exc:
        _agendar(db, beneficiario_id=999)
    assert _status(exc) == 404


def test_agendar_rechaza_medico_inactivo(db, medical, users, eventos):
    medical.medicos[10]["activo"] = False
    with pytest.raises(HTTPException) as exc:
        _agendar(db)
    assert _status(exc) == 409
    assert medical.ocupaciones == []


def test_agendar_duplicado_por_especialidad_usa_la_especialidad_real(db, medical, users, eventos):
    _agendar(db, horario_id=100)
    # Sin enviar especialidad_id (antes se usaba 0 y el control se saltaba)
    with pytest.raises(HTTPException) as exc:
        _agendar(db, horario_id=101)
    assert _status(exc) == 409
    assert medical.horarios[101]["estado"] == "disponible"


@pytest.mark.parametrize("body", [{}, {"horario_id": None}, {"horario_id": "abc"}, {"horario_id": True}])
def test_agendar_valida_horario_id(db, medical, users, eventos, body):
    with pytest.raises(HTTPException) as exc:
        SchedulingService(db).agendar(COTIZANTE_ID, body)
    assert _status(exc) == 422


# ── Cancelar ──────────────────────────────────────────────────────────────────

def test_cancelar_libera_horario_una_sola_vez(db, medical, users, eventos):
    cita = _agendar(db)
    svc = SchedulingService(db)

    resultado = svc.cancelar(cita["id"], afiliado_id=COTIZANTE_ID)
    assert resultado["estado"] == "cancelada"
    assert medical.liberaciones == [100]

    # Otro paciente toma el horario liberado
    medical.ocupar_horario(100)

    with pytest.raises(HTTPException) as exc:
        svc.cancelar(cita["id"], afiliado_id=COTIZANTE_ID)
    assert _status(exc) == 409
    assert medical.liberaciones == [100]  # no se liberó el horario del otro paciente
    assert medical.horarios[100]["estado"] == "ocupado"


def test_admin_no_puede_cancelar_cita_ya_cancelada(db, medical, users, eventos):
    cita = _agendar(db)
    svc = SchedulingService(db)
    svc.cancelar(cita["id"], admin=True)
    with pytest.raises(HTTPException) as exc:
        svc.cancelar(cita["id"], admin=True)
    assert _status(exc) == 409
    assert medical.liberaciones == [100]


def test_cancelar_cita_de_otro_afiliado_da_403(db, medical, users, eventos):
    cita = _agendar(db)
    with pytest.raises(HTTPException) as exc:
        SchedulingService(db).cancelar(cita["id"], afiliado_id=OTRO_COTIZANTE_ID)
    assert _status(exc) == 403
    assert medical.liberaciones == []


@pytest.mark.parametrize("estado", ["completada", "no_asistio"])
def test_no_se_cancela_cita_finalizada(db, medical, users, eventos, estado):
    cita = _agendar(db)
    SchedulingService(db).cambiar_estado(cita["id"], estado)
    with pytest.raises(HTTPException) as exc:
        SchedulingService(db).cancelar(cita["id"], afiliado_id=COTIZANTE_ID)
    assert _status(exc) == 409
    assert medical.liberaciones == []


# ── Reagendar ─────────────────────────────────────────────────────────────────

def test_reagendar_ocupa_nuevo_y_luego_libera_el_anterior(db, medical, users, eventos):
    cita = _agendar(db)
    resultado = SchedulingService(db).reagendar(cita["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)

    assert resultado["horario_id"] == 101
    assert resultado["hora_inicio"] == "08:30:00"
    assert medical.horarios[101]["estado"] == "ocupado"
    assert medical.horarios[100]["estado"] == "disponible"
    assert medical.liberaciones == [100]
    assert eventos[-1][0] == "cita.rescheduled"


def test_reagendar_cita_cancelada_da_409_y_no_toca_horarios(db, medical, users, eventos):
    cita = _agendar(db)
    svc = SchedulingService(db)
    svc.cancelar(cita["id"], afiliado_id=COTIZANTE_ID)
    medical.ocupar_horario(100)  # otro paciente toma el horario

    with pytest.raises(HTTPException) as exc:
        svc.reagendar(cita["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)
    assert _status(exc) == 409
    assert medical.horarios[101]["estado"] == "disponible"
    assert medical.horarios[100]["estado"] == "ocupado"
    assert medical.liberaciones == [100]


def test_reagendar_con_otro_medico_da_422(db, medical, users, eventos):
    cita = _agendar(db)
    with pytest.raises(HTTPException) as exc:
        SchedulingService(db).reagendar(cita["id"], {"horario_id": 200}, afiliado_id=COTIZANTE_ID)
    assert _status(exc) == 422
    assert medical.horarios[200]["estado"] == "disponible"


def test_reagendar_al_mismo_horario_da_422(db, medical, users, eventos):
    cita = _agendar(db)
    with pytest.raises(HTTPException) as exc:
        SchedulingService(db).reagendar(cita["id"], {"horario_id": 100}, afiliado_id=COTIZANTE_ID)
    assert _status(exc) == 422
    assert medical.liberaciones == []


def test_reagendar_si_falla_el_commit_conserva_el_horario_original(db, medical, users, eventos, monkeypatch):
    cita = _agendar(db)
    svc = SchedulingService(db)

    def _falla(self):
        raise RuntimeError("db caída")

    # La base falla al confirmar: se simula en el repositorio, donde ocurre el commit
    monkeypatch.setattr(CitaRepository, "commit", _falla)
    with pytest.raises(HTTPException) as exc:
        svc.reagendar(cita["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)
    assert _status(exc) == 500
    assert medical.horarios[100]["estado"] == "ocupado"  # el original sigue reservado
    assert medical.horarios[101]["estado"] == "disponible"  # el nuevo se compensó
    assert db.get(Cita, cita["id"]).horario_id == 100


# ── Cambio de estado (admin) ──────────────────────────────────────────────────

@pytest.mark.parametrize("estado", ["borrada", "", None, "CANCELADA"])
def test_cambiar_estado_rechaza_valores_invalidos(db, medical, users, eventos, estado):
    cita = _agendar(db)
    with pytest.raises(HTTPException) as exc:
        SchedulingService(db).cambiar_estado(cita["id"], estado)
    assert _status(exc) == 422


def test_cambiar_estado_a_cancelada_libera_horario(db, medical, users, eventos):
    cita = _agendar(db)
    resultado = SchedulingService(db).cambiar_estado(cita["id"], "cancelada")
    assert resultado["estado"] == "cancelada"
    assert medical.liberaciones == [100]
    assert eventos[-1][0] == "cita.cancelled"


def test_cita_cancelada_no_se_reactiva(db, medical, users, eventos):
    cita = _agendar(db)
    svc = SchedulingService(db)
    svc.cambiar_estado(cita["id"], "cancelada")
    with pytest.raises(HTTPException) as exc:
        svc.cambiar_estado(cita["id"], "programada")
    assert _status(exc) == 409
    assert db.get(Cita, cita["id"]).estado == "cancelada"


def test_cambiar_estado_a_completada_no_libera_horario(db, medical, users, eventos):
    cita = _agendar(db)
    resultado = SchedulingService(db).cambiar_estado(cita["id"], "completada")
    assert resultado["estado"] == "completada"
    assert medical.liberaciones == []


def test_cambiar_estado_cita_inexistente_da_404(db, medical, users, eventos):
    with pytest.raises(HTTPException) as exc:
        SchedulingService(db).cambiar_estado(12345, "confirmada")
    assert _status(exc) == 404


# ── Índices únicos (carrera entre réplicas) ───────────────────────────────────

def _cita_directa(db, **campos):
    """Inserts an active cita bypassing the service, as a concurrent replica would."""
    from datetime import date, time, timedelta
    datos = dict(
        afiliado_id=COTIZANTE_ID, beneficiario_id=None, medico_id=10,
        especialidad_id=ESPECIALIDAD_ID, sede_id=7, horario_id=999,
        fecha=date.today() + timedelta(days=10), hora_inicio=time(7, 0), hora_fin=time(7, 30),
        estado="programada",
    )
    datos.update(campos)
    db.add(Cita(**datos))
    db.commit()


def test_carrera_misma_especialidad_da_409_y_libera_horario(db, medical, users, eventos, monkeypatch):
    _cita_directa(db)
    # Simula que la otra réplica insertó justo después de nuestra verificación
    from src.repositories.cita_repository import CitaRepository
    monkeypatch.setattr(CitaRepository, "existe_cita_activa_para_especialidad", lambda *a, **k: False)

    with pytest.raises(HTTPException) as exc:
        _agendar(db, horario_id=100)
    assert _status(exc) == 409
    assert "especialidad" in exc.value.detail
    assert medical.horarios[100]["estado"] == "disponible"  # compensado
    assert eventos == []


def test_carrera_mismo_beneficiario_da_409(db, medical, users, eventos, monkeypatch):
    _cita_directa(db, beneficiario_id=BENEFICIARIO_ID)
    from src.repositories.cita_repository import CitaRepository
    monkeypatch.setattr(CitaRepository, "existe_cita_activa_para_especialidad", lambda *a, **k: False)

    with pytest.raises(HTTPException) as exc:
        _agendar(db, beneficiario_id=BENEFICIARIO_ID)
    assert _status(exc) == 409


def test_horario_con_cita_activa_no_se_asigna_dos_veces(db, medical, users, eventos):
    # Otra cita activa ya tiene el horario 100 (de otra especialidad / paciente)
    _cita_directa(db, afiliado_id=OTRO_COTIZANTE_ID, especialidad_id=6, horario_id=100)

    with pytest.raises(HTTPException) as exc:
        _agendar(db, horario_id=100)
    assert _status(exc) == 409
    assert "horario" in exc.value.detail.lower()


def test_citas_canceladas_no_bloquean_indices(db, medical, users, eventos):
    _cita_directa(db, horario_id=100, estado="cancelada")
    _cita_directa(db, horario_id=100, estado="cancelada")
    cita = _agendar(db, horario_id=100)
    assert cita["estado"] == "programada"


def test_reagendar_a_horario_ya_asignado_da_409_y_conserva_el_original(db, medical, users, eventos):
    cita = _agendar(db, horario_id=100)
    _cita_directa(db, afiliado_id=OTRO_COTIZANTE_ID, especialidad_id=6, horario_id=101)

    with pytest.raises(HTTPException) as exc:
        SchedulingService(db).reagendar(cita["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)
    assert _status(exc) == 409
    assert db.get(Cita, cita["id"]).horario_id == 100
    assert medical.horarios[100]["estado"] == "ocupado"


def test_indice_no_se_crea_si_hay_duplicados(db):
    from sqlalchemy import text
    from src.config.database import crear_indice_unico_seguro
    from src.models.cita import INDICES_UNICOS

    indice, consulta = INDICES_UNICOS[0]  # afiliado + especialidad
    engine = db.get_bind()
    indice.drop(bind=engine)
    _cita_directa(db, horario_id=998)
    _cita_directa(db, horario_id=999)  # mismo afiliado y especialidad, otro horario

    assert crear_indice_unico_seguro(engine, indice, consulta) is False

    db.execute(text("UPDATE citas SET estado = 'cancelada' WHERE id = (SELECT MAX(id) FROM citas)"))
    db.commit()
    assert crear_indice_unico_seguro(engine, indice, consulta) is True
