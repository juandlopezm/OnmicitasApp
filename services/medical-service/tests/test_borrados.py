"""Safe deletes: 409 instead of orphaned citas/jornadas or a 500 from a foreign key."""

from datetime import time

from src.models.horario import Horario
from src.models.jornada_medico import JornadaMedico
from src.models.medico import Medico
from src.models.sede import Sede
from tests.conftest import LUNES_ISO
from tests.test_api_validacion import client  # noqa: F401  (fixture)


def _horario(db, medico, estado, hora=8):
    from datetime import date
    h = Horario(medico_id=medico.id, sede_id=medico.sede_id_prueba, fecha=date.fromisoformat(LUNES_ISO),
                hora_inicio=time(hora, 0), hora_fin=time(hora, 30), estado=estado)
    db.add(h)
    db.commit()
    return h


def test_no_se_borra_horario_con_cita(client, db, medico):
    h = _horario(db, medico, "ocupado")
    r = client.delete(f"/api/admin/horarios/{h.id}")
    assert r.status_code == 409 and "Cancele la cita" in r.json()["detail"]
    assert db.get(Horario, h.id) is not None


def test_horario_libre_se_borra(client, db, medico):
    h = _horario(db, medico, "disponible")
    assert client.delete(f"/api/admin/horarios/{h.id}").status_code == 200


def test_medico_con_citas_no_se_borra(client, db, medico):
    _horario(db, medico, "ocupado")
    r = client.delete(f"/api/admin/medicos/{medico.id}")
    assert r.status_code == 409 and "Desactívelo" in r.json()["detail"]
    db.expire_all()
    assert db.get(Medico, medico.id) is not None


def test_medico_sin_citas_se_borra_con_sus_horarios_libres(client, db, medico):
    _horario(db, medico, "disponible", 8)
    _horario(db, medico, "bloqueado", 9)
    r = client.delete(f"/api/admin/medicos/{medico.id}")
    assert r.status_code == 200
    db.expire_all()
    assert db.get(Medico, medico.id) is None
    assert db.query(Horario).filter(Horario.medico_id == medico.id).count() == 0
    assert db.query(JornadaMedico).filter(JornadaMedico.medico_id == medico.id).count() == 0


def test_sede_en_uso_no_se_borra(client, db, medico):
    r = client.delete(f"/api/admin/sedes/{medico.sede_id_prueba}")  # la usa la jornada del fixture
    assert r.status_code == 409 and "Desactívela" in r.json()["detail"]
    assert db.get(Sede, medico.sede_id_prueba) is not None


def test_sede_sin_uso_se_borra(client, db):
    sede = Sede(nombre="Sede vacía")
    db.add(sede)
    db.commit()
    assert client.delete(f"/api/admin/sedes/{sede.id}").status_code == 200
