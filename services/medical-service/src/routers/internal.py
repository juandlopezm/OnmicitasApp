"""
Internal Router — horario lock/unlock used by appointment-service Saga.
Not exposed by Kong (net-internal only).
"""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from src.config.database import get_db
from src.repositories.horario_repository import HorarioRepository

router = APIRouter(tags=["Internal"])


@router.patch("/internal/horarios/{horario_id}/ocupar")
def ocupar(horario_id: int, db: Session = Depends(get_db)):
    """Atomically lock a horario slot (SELECT FOR UPDATE)."""
    repo = HorarioRepository(db)
    horario = repo.find_by_id_for_update(horario_id)
    if not horario:
        raise HTTPException(status_code=404, detail="Horario no encontrado")
    if horario.estado != "disponible":
        raise HTTPException(status_code=409, detail="El horario ya no está disponible")
    horario.estado = "ocupado"
    repo.commit()
    return horario.to_dict()


@router.patch("/internal/horarios/{horario_id}/liberar")
def liberar(horario_id: int, db: Session = Depends(get_db)):
    """
    Release a horario slot (cancel / reschedule / Saga compensation).

    Only 'ocupado' → 'disponible'. Releasing an already free slot is a no-op
    (idempotent retries); a 'bloqueado' slot is never reopened by this path.
    """
    repo = HorarioRepository(db)
    horario = repo.find_by_id_for_update(horario_id)
    if not horario:
        raise HTTPException(status_code=404, detail="Horario no encontrado")
    if horario.estado == "disponible":
        repo.rollback()  # release the row lock
        return horario.to_dict()
    if horario.estado != "ocupado":
        estado = horario.estado
        repo.rollback()
        raise HTTPException(
            status_code=409, detail=f"El horario está '{estado}' y no puede liberarse"
        )
    horario.estado = "disponible"
    repo.commit()
    return horario.to_dict()


@router.get("/internal/disponibilidad")
def disponibilidad_por_especialidad(
    especialidad_id: int = Query(..., ge=1),
    desde: date = Query(...),
    hasta: date = Query(...),
    desde_momento: datetime = Query(..., description="Hora local (sin zona): solo horarios que empiezan desde aquí"),
    medico_id: int | None = Query(None, ge=1),
    sede_id: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
):
    """
    Horarios libres de una especialidad (médicos activos), del más próximo al más
    lejano. Lo consulta el asignador de la lista de espera (ADR-0002); no pasa por Kong.
    """
    filas = HorarioRepository(db).libres_de_especialidad(
        especialidad_id, desde, hasta, desde_momento.replace(tzinfo=None), medico_id, sede_id,
    )
    return [
        {
            **horario.to_dict(),
            "medico_nombre": f"{medico.nombres} {medico.apellidos}".strip(),
            "especialidad_id": medico.especialidad_id,
            "especialidad_nombre": medico.especialidad_nombre,
        }
        for horario, medico in filas
    ]


@router.get("/internal/horarios/{horario_id}")
def get_horario(horario_id: int, db: Session = Depends(get_db)):
    horario = HorarioRepository(db).find_by_id(horario_id)
    if not horario:
        raise HTTPException(status_code=404, detail="Horario no encontrado")
    return horario.to_dict()
