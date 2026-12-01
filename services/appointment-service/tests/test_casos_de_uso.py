"""
Casos de uso de citas con dependencias INYECTADAS (src/services/citas):
se les pasan dobles de medical-service y user-service por constructor, sin
parchar ningún módulo. Es lo que habilita partir SchedulingService.
"""

import pytest
from fastapi import HTTPException

from src.models.cita import Cita
from src.services.citas.agendar import AgendarCita
from src.services.citas.cambiar_estado import CambiarEstadoCita
from src.services.citas.cancelar import CancelarCita
from src.services.citas.reagendar import ReagendarCita
from src.services.scheduling_service import SchedulingService
from tests.conftest import COTIZANTE_ID, FakeMedical, FakeUsers


@pytest.fixture
def dependencias():
    """Dobles propios de esta prueba: los clientes HTTP reales nunca se tocan."""
    return FakeMedical(), FakeUsers()


def test_agendar_con_dependencias_inyectadas(db, eventos, dependencias):
    medico, usuarios = dependencias
    cita = AgendarCita(db, catalogo=medico, directorio=usuarios).ejecutar(COTIZANTE_ID, {"horario_id": 100})
    assert cita["estado"] == "programada" and medico.horarios[100]["estado"] == "ocupado"
    assert [tipo for tipo, _ in eventos] == ["cita.created"]


def test_saga_si_el_horario_no_se_puede_ocupar(db, dependencias):
    medico, usuarios = dependencias
    medico.horarios[100]["estado"] = "ocupado"   # otro lo tomó en medical-service
    with pytest.raises(HTTPException) as exc:
        AgendarCita(db, catalogo=medico, directorio=usuarios).ejecutar(COTIZANTE_ID, {"horario_id": 100})
    assert exc.value.status_code == 409 and db.query(Cita).count() == 0


def test_paciente_desconocido_en_el_directorio(db, dependencias):
    medico, usuarios = dependencias
    with pytest.raises(HTTPException) as exc:
        AgendarCita(db, catalogo=medico, directorio=usuarios).ejecutar(999, {"horario_id": 100})
    assert exc.value.status_code == 404 and medico.ocupaciones == []   # no se bloqueó nada


def test_ciclo_completo_con_cada_caso_de_uso(db, eventos, dependencias):
    medico, usuarios = dependencias
    cita = AgendarCita(db, medico, usuarios).ejecutar(COTIZANTE_ID, {"horario_id": 100})
    ReagendarCita(db, medico, usuarios).ejecutar(cita["id"], {"horario_id": 101}, afiliado_id=COTIZANTE_ID)
    assert medico.horarios[100]["estado"] == "disponible" and medico.horarios[101]["estado"] == "ocupado"
    CambiarEstadoCita(db, medico, usuarios).ejecutar(cita["id"], "confirmada")
    CancelarCita(db, medico, usuarios).ejecutar(cita["id"], afiliado_id=COTIZANTE_ID)
    assert medico.horarios[101]["estado"] == "disponible"
    assert [tipo for tipo, _ in eventos] == ["cita.created", "cita.rescheduled", "cita.cancelled"]


def test_la_fachada_entrega_sus_dependencias_a_los_casos_de_uso(db, eventos, dependencias):
    medico, usuarios = dependencias
    fachada = SchedulingService(db, catalogo=medico, directorio=usuarios)
    cita = fachada.agendar(COTIZANTE_ID, {"horario_id": 102})
    assert medico.ocupaciones == [102]                 # usó el catálogo inyectado, no el cliente HTTP
    assert fachada.cancelar(cita["id"], admin=True)["estado"] == "cancelada"
