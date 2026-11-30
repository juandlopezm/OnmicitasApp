from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from src.config.database import get_db
from src.repositories.medico_repository import MedicoRepository
from src.services import validacion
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
    medico_id: int | None = Query(None),
    fecha: date | None = Query(None),
    desde: date | None = Query(None),
    hasta: date | None = Query(None),
    estado: str | None = Query(None),
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return [h.to_dict() for h in HorarioRepository(db).list_all(
        medico_id=medico_id, fecha=fecha, desde=desde, hasta=hasta, estado=estado
    )]


@router.post("/api/admin/horarios", status_code=201)
def crear_horario(body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    medico_id = validacion.entero(body, "medico_id")
    sede_id = validacion.entero(body, "sede_id")
    fecha = validacion.fecha(body, "fecha")
    hora_inicio = validacion.hora(body, "hora_inicio")
    hora_fin = validacion.hora(body, "hora_fin")
    validacion.rango_horas(hora_inicio, hora_fin)
    estado = body.get("estado") or "disponible"
    if estado not in Horario.ESTADOS_CREACION:
        raise HTTPException(
            status_code=422,
            detail="El estado inicial debe ser 'disponible' o 'bloqueado'",
        )
    if not MedicoRepository(db).find_by_id(medico_id):
        raise HTTPException(status_code=404, detail="Médico no encontrado")

    repo = HorarioRepository(db)
    if repo.existe_solapado(medico_id, fecha, hora_inicio, hora_fin):
        raise HTTPException(
            status_code=409, detail="El médico ya tiene un horario que se cruza con ese rango"
        )
    horario = Horario(
        medico_id=medico_id,
        sede_id=sede_id,
        fecha=fecha,
        hora_inicio=hora_inicio,
        hora_fin=hora_fin,
        estado=estado,
    )
    try:
        return repo.save(horario).to_dict()
    except IntegrityError:
        repo.rollback()
        raise HTTPException(
            status_code=409, detail="El médico ya tiene un horario que empieza a esa hora"
        )


@router.post("/api/admin/horarios/generar")
def generar(body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    medico_id = validacion.entero(body, "medico_id")
    desde = validacion.fecha(body, "desde")
    hasta = validacion.fecha(body, "hasta")
    generados, omitidos = SlotService(db).generar(medico_id, desde, hasta)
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
    repo.delete(horario)
    return {"mensaje": "Horario eliminado"}


# Días no hábiles
@router.get("/api/admin/horarios/dias-no-habiles")
def listar_dias(db: Session = Depends(get_db)):
    return [d.to_dict() for d in HorarioRepository(db).get_dias_no_habiles()]


@router.post("/api/admin/horarios/dias-no-habiles", status_code=201)
def crear_dia(body: dict, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = HorarioRepository(db)
    fecha = date.fromisoformat(body["fecha"])
    if repo.find_dia_no_habil_by_fecha(fecha):
        raise HTTPException(status_code=409, detail="La fecha ya está registrada como no hábil")
    dia = DiaNoHabil(fecha=fecha, descripcion=body.get("descripcion"))
    return repo.save_dia_no_habil(dia).to_dict()


@router.delete("/api/admin/horarios/dias-no-habiles/{dia_id}")
def eliminar_dia(dia_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    repo = HorarioRepository(db)
    dia = repo.find_dia_no_habil(dia_id)
    if not dia:
        raise HTTPException(status_code=404, detail="Día no hábil no encontrado")
    repo.delete_dia_no_habil(dia)
    return {"mensaje": "Día no hábil eliminado"}
