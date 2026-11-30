from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from src.config.database import get_db
from src.models.especialidad import Especialidad
from src.repositories.catalogo_repository import EspecialidadRepository
from src.routers._auth import require_admin
from src.schemas import EspecialidadActualizar, EspecialidadCrear

router = APIRouter(tags=["Especialidades"])

_MSG_NOMBRE_DUPLICADO = "Ya existe una especialidad con ese nombre"


@router.get("/api/especialidades")
def listar(db: Session = Depends(get_db)):
    return [e.to_dict() for e in EspecialidadRepository(db).list_all()]


@router.get("/api/especialidades/{esp_id}")
def detalle(esp_id: int, db: Session = Depends(get_db)):
    repo = EspecialidadRepository(db)
    esp = repo.find_by_id(esp_id)
    if not esp:
        raise HTTPException(status_code=404, detail="Especialidad no encontrada")
    return esp.to_dict()


@router.post("/api/admin/especialidades", status_code=201)
def crear(body: EspecialidadCrear, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    # Solo los campos de EspecialidadCrear (antes se copiaba cualquier atributo, incluido "id")
    repo = EspecialidadRepository(db)
    try:
        return repo.save(Especialidad(**body.model_dump())).to_dict()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=_MSG_NOMBRE_DUPLICADO)


@router.put("/api/admin/especialidades/{esp_id}")
def actualizar(esp_id: int, body: EspecialidadActualizar, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = EspecialidadRepository(db)
    esp = repo.find_by_id(esp_id)
    if not esp:
        raise HTTPException(status_code=404, detail="Especialidad no encontrada")
    for campo, valor in body.model_dump(exclude_unset=True).items():
        if campo != "descripcion" and valor is None:
            continue  # columnas obligatorias: null no borra el valor
        setattr(esp, campo, valor)
    try:
        repo.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=_MSG_NOMBRE_DUPLICADO)
    return esp.to_dict()


@router.delete("/api/admin/especialidades/{esp_id}")
def eliminar(esp_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = EspecialidadRepository(db)
    esp = repo.find_by_id(esp_id)
    if not esp:
        raise HTTPException(status_code=404, detail="Especialidad no encontrada")
    try:
        repo.delete(esp)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="No se puede eliminar la especialidad porque tiene médicos asignados. "
                   "Reasigna o elimina los médicos primero.",
        )
    return {"mensaje": "Especialidad eliminada"}
