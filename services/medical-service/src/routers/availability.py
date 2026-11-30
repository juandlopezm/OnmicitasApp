from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from src.paginacion import LIMITE_MAXIMO
from src.config.database import get_db
from src.repositories.medico_repository import MedicoRepository
from src.schemas import DiaNoHabilCrear, GenerarHorarios, HorarioCrear
from src.models.horario import Horario
from src.models.dia_no_habil import DiaNoHabil
from src.repositories.horario_repository import HorarioRepository
from src.services.availability_service import AvailabilityService
from src.services.slot_service import SlotService
from src.routers._auth import require_admin

router = APIRouter(tags=["Horarios"])


@router.get("/api/horarios/disponibles")
def disponibles(
    medico_id: int = Query(...),
    fecha: date = Query(...),
    db: Session = Depends(get_db),
):
    return AvailabilityService(db).get_disponibles(medico_id, fecha)


@router.get("/api/admin/horarios")
def listar_admin(
    response: Response,
    medico_id: int | None = Query(None),
    fecha: date | None = Query(None),
    desde: date | None = Query(None),
    hasta: date | None = Query(None),
    estado: str | None = Query(None),
    pagina: int | None = Query(None, ge=1),
    limite: int | None = Query(None, ge=1, le=LIMITE_MAXIMO),
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Sin "pagina"/"limite" devuelve todos (compatibilidad). Total en X-Total-Count."""
    horarios, total = HorarioRepository(db).buscar(
        medico_id=medico_id, fecha=fecha, desde=desde, hasta=hasta, estado=estado,
        pagina=pagina, limite=limite,
    )
    response.headers["X-Total-Count"] = str(total)
    return [h.to_dict() for h in horarios]


@router.post("/api/admin/horarios", status_code=201)
def crear_horario(body: HorarioCrear, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    # Tipos, inicio < fin y estado inicial: validados por HorarioCrear
    if not MedicoRepository(db).find_by_id(body.medico_id):
        raise HTTPException(status_code=404, detail="Médico no encontrado")

    repo = HorarioRepository(db)
    if repo.existe_solapado(body.medico_id, body.fecha, body.hora_inicio, body.hora_fin):
        raise HTTPException(
            status_code=409, detail="El médico ya tiene un horario que se cruza con ese rango"
        )
    horario = Horario(**body.model_dump())
    try:
        return repo.save(horario).to_dict()
    except IntegrityError:
        repo.rollback()
        raise HTTPException(
            status_code=409, detail="El médico ya tiene un horario que empieza a esa hora"
        )


@router.post("/api/admin/horarios/generar")
def generar(body: GenerarHorarios, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    generados, omitidos = SlotService(db).generar(body.medico_id, body.desde, body.hasta)
    # "mensaje" keeps the generated count as its first number (the frontend parses it)
    mensaje = f"{generados} horarios generados"
    if omitidos:
        mensaje += f"; {omitidos} omitidos porque ya existían o se cruzaban con otros"
    return {"mensaje": mensaje, "generados": generados, "omitidos": omitidos}


@router.delete("/api/admin/horarios/{horario_id}")
def eliminar_horario(horario_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = HorarioRepository(db)
    horario = repo.find_by_id(horario_id)
    if not horario:
        raise HTTPException(status_code=404, detail="Horario no encontrado")
    if horario.estado == "ocupado":
        # La cita seguiría apuntando a un horario inexistente
        raise HTTPException(
            status_code=409,
            detail="El horario tiene una cita asignada. Cancele la cita antes de eliminarlo.",
        )
    repo.delete(horario)
    return {"mensaje": "Horario eliminado"}


# Días no hábiles
@router.get("/api/admin/horarios/dias-no-habiles")
def listar_dias(db: Session = Depends(get_db)):
    return [d.to_dict() for d in HorarioRepository(db).get_dias_no_habiles()]


@router.post("/api/admin/horarios/dias-no-habiles", status_code=201)
def crear_dia(body: DiaNoHabilCrear, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = HorarioRepository(db)
    if repo.find_dia_no_habil_by_fecha(body.fecha):
        raise HTTPException(status_code=409, detail="La fecha ya está registrada como no hábil")
    dia = DiaNoHabil(fecha=body.fecha, descripcion=body.descripcion)
    return repo.save_dia_no_habil(dia).to_dict()


@router.delete("/api/admin/horarios/dias-no-habiles/{dia_id}")
def eliminar_dia(dia_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = HorarioRepository(db)
    dia = repo.find_dia_no_habil(dia_id)
    if not dia:
        raise HTTPException(status_code=404, detail="Día no hábil no encontrado")
    repo.delete_dia_no_habil(dia)
    return {"mensaje": "Día no hábil eliminado"}
