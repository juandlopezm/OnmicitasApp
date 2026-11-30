from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from src.config.database import get_db
from src.models.medico import Medico
from src.models.jornada_medico import JornadaMedico
from src.repositories.medico_repository import MedicoRepository
from src.repositories.catalogo_repository import EspecialidadRepository
from src.repositories.horario_repository import HorarioRepository
from src.routers._auth import require_admin
from src.schemas import JornadaCrear, MedicoActualizar, MedicoCrear

router = APIRouter(tags=["Médicos"])

_MSG_REGISTRO_DUPLICADO = "Ya existe un médico con ese registro médico"


@router.get("/api/medicos")
def listar(
    especialidad_id: int | None = Query(None),
    sede_id: int | None = Query(None),
    db: Session = Depends(get_db),
):
    repo = MedicoRepository(db)
    medicos = repo.list_all(especialidad_id=especialidad_id, activo=True)
    return [m.to_dict() for m in medicos]


@router.get("/api/medicos/{medico_id}")
def detalle(medico_id: int, db: Session = Depends(get_db)):
    medico = MedicoRepository(db).find_by_id(medico_id)
    if not medico:
        raise HTTPException(status_code=404, detail="Médico no encontrado")
    return medico.to_dict(include_jornadas=True)


@router.post("/api/admin/medicos", status_code=201)
def crear(body: MedicoCrear, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    esp = EspecialidadRepository(db).find_by_id(body.especialidad_id)
    if not esp:
        raise HTTPException(status_code=404, detail="Especialidad no encontrada")
    medico = Medico(
        nombres=body.nombres,
        apellidos=body.apellidos,
        registro_medico=body.registro_medico or None,
        especialidad_id=esp.id,
        especialidad_nombre=esp.nombre,
        activo=body.activo,
    )
    try:
        return MedicoRepository(db).save(medico).to_dict()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=_MSG_REGISTRO_DUPLICADO)


@router.put("/api/admin/medicos/{medico_id}")
def actualizar(medico_id: int, body: MedicoActualizar, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = MedicoRepository(db)
    medico = repo.find_by_id(medico_id)
    if not medico:
        raise HTTPException(status_code=404, detail="Médico no encontrado")
    cambios = body.model_dump(exclude_unset=True)
    especialidad_id = cambios.pop("especialidad_id", None)
    for campo, valor in cambios.items():
        if campo in ("nombres", "apellidos", "activo") and valor is None:
            continue  # columnas obligatorias: null no borra el valor
        if campo == "registro_medico" and valor == "":
            valor = None  # columna única: "" repetido chocaría entre médicos
        setattr(medico, campo, valor)
    if especialidad_id is not None:
        esp = EspecialidadRepository(db).find_by_id(especialidad_id)
        if not esp:
            raise HTTPException(status_code=404, detail="Especialidad no encontrada")
        medico.especialidad_id = esp.id
        medico.especialidad_nombre = esp.nombre
    try:
        repo.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=_MSG_REGISTRO_DUPLICADO)
    return medico.to_dict()


@router.delete("/api/admin/medicos/{medico_id}")
def eliminar(medico_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = MedicoRepository(db)
    medico = repo.find_by_id(medico_id)
    if not medico:
        raise HTTPException(status_code=404, detail="Médico no encontrado")
    horarios = HorarioRepository(db)
    if horarios.tiene_ocupados(medico_id):
        # Antes: 500 por la FK de horarios, o citas apuntando a un médico inexistente
        raise HTTPException(
            status_code=409,
            detail="El médico tiene citas asignadas. Desactívelo en lugar de eliminarlo.",
        )
    # Sin citas: sus horarios libres no sirven sin médico; se borran junto con él
    horarios.borrar_libres_de_medico(medico_id)
    repo.delete(medico)  # las jornadas se borran en cascada; hace commit de todo
    return {"mensaje": "Médico eliminado"}


@router.post("/api/admin/medicos/{medico_id}/jornadas", status_code=201)
def agregar_jornada(medico_id: int, body: JornadaCrear, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    # Tipos, rangos, inicio < fin y duración ≤ jornada: validados por JornadaCrear
    repo = MedicoRepository(db)
    if not repo.find_by_id(medico_id):
        raise HTTPException(status_code=404, detail="Médico no encontrado")
    if repo.existe_jornada_solapada(medico_id, body.dia_semana, body.hora_inicio, body.hora_fin):
        raise HTTPException(
            status_code=409,
            detail="El médico ya tiene una jornada ese día que se cruza con ese horario",
        )

    jornada = JornadaMedico(
        medico_id=medico_id,
        sede_id=body.sede_id,
        dia_semana=body.dia_semana,
        hora_inicio=body.hora_inicio,
        hora_fin=body.hora_fin,
        duracion_cita_min=body.duracion_cita_min,
    )
    return repo.save_jornada(jornada).to_dict()


@router.delete("/api/admin/medicos/{medico_id}/jornadas/{jornada_id}")
def eliminar_jornada(medico_id: int, jornada_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = MedicoRepository(db)
    jornada = repo.find_jornada(jornada_id)
    if not jornada or jornada.medico_id != medico_id:
        raise HTTPException(status_code=404, detail="Jornada no encontrada")
    repo.delete_jornada(jornada)
    return {"mensaje": "Jornada eliminada"}
