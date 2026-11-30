from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from src.config.database import get_db
from src.models.sede import Sede
from src.repositories.catalogo_repository import SedeRepository
from src.repositories.horario_repository import HorarioRepository
from src.repositories.medico_repository import MedicoRepository
from src.routers._auth import require_admin
from src.schemas import SedeActualizar, SedeCrear

router = APIRouter(tags=["Sedes"])


@router.get("/api/sedes")
def listar(db: Session = Depends(get_db)):
    return [s.to_dict() for s in SedeRepository(db).list_all()]


@router.get("/api/sedes/{sede_id}")
def detalle(sede_id: int, db: Session = Depends(get_db)):
    sede = SedeRepository(db).find_by_id(sede_id)
    if not sede:
        raise HTTPException(status_code=404, detail="Sede no encontrada")
    return sede.to_dict()


@router.post("/api/admin/sedes", status_code=201)
def crear(body: SedeCrear, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    # Solo los campos de SedeCrear (antes se copiaba cualquier atributo del modelo, incluido "id")
    sede = Sede(**body.model_dump())
    return SedeRepository(db).save(sede).to_dict()


@router.put("/api/admin/sedes/{sede_id}")
def actualizar(sede_id: int, body: SedeActualizar, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = SedeRepository(db)
    sede = repo.find_by_id(sede_id)
    if not sede:
        raise HTTPException(status_code=404, detail="Sede no encontrada")
    for campo, valor in body.model_dump(exclude_unset=True).items():
        if campo in ("nombre", "activa") and valor is None:
            continue  # columnas obligatorias: null no borra el valor
        setattr(sede, campo, valor)  # hora_apertura/hora_cierre: "" o null → sin horario
    if sede.hora_apertura and sede.hora_cierre and sede.hora_apertura >= sede.hora_cierre:
        db.rollback()
        raise HTTPException(
            status_code=422, detail="La hora de apertura debe ser anterior a la hora de cierre"
        )
    repo.commit()
    return sede.to_dict()


@router.delete("/api/admin/sedes/{sede_id}")
def eliminar(sede_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = SedeRepository(db)
    sede = repo.find_by_id(sede_id)
    if not sede:
        raise HTTPException(status_code=404, detail="Sede no encontrada")
    # jornadas y horarios guardan sede_id sin FK: borrarla los dejaría huérfanos
    if MedicoRepository(db).sede_en_uso(sede_id) or HorarioRepository(db).sede_en_uso(sede_id):
        raise HTTPException(
            status_code=409,
            detail="La sede tiene jornadas u horarios asociados. Desactívela en lugar de eliminarla.",
        )
    repo.delete(sede)
    return {"mensaje": "Sede eliminada"}
