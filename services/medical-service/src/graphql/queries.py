import strawberry
from typing import Optional
from sqlalchemy.orm import Session
from src.graphql.types import MedicoType, EspecialidadType, SedeType, HorarioType, JornadaType
from src.repositories.medico_repository import MedicoRepository
from src.repositories.catalogo_repository import EspecialidadRepository, SedeRepository
from src.services.availability_service import AvailabilityService
from src.config.database import SessionLocal
from datetime import date


def _db() -> Session:
    return SessionLocal()


def _medico_to_type(m) -> MedicoType:
    return MedicoType(
        id=m.id,
        nombres=m.nombres,
        apellidos=m.apellidos,
        registro_medico=m.registro_medico,
        especialidad_id=m.especialidad_id,
        especialidad_nombre=m.especialidad_nombre,
        activo=m.activo,
        jornadas=[
            JornadaType(
                id=j.id,
                medico_id=j.medico_id,
                sede_id=j.sede_id,
                dia_semana=j.dia_semana,
                hora_inicio=str(j.hora_inicio),
                hora_fin=str(j.hora_fin),
                duracion_cita_min=j.duracion_cita_min,
            )
            for j in m.jornadas
        ],
    )


def _hora(valor) -> Optional[str]:
    return str(valor) if valor is not None else None


# Los tipos de Strawberry son dataclasses: TODOS sus campos son obligatorios al
# construirlos. Antes faltaban duracion_min/modalidad y hora_apertura/hora_cierre,
# y las consultas especialidades/especialidad/sedes fallaban siempre.
def _especialidad_to_type(e) -> EspecialidadType:
    return EspecialidadType(
        id=e.id,
        nombre=e.nombre,
        descripcion=e.descripcion,
        activa=e.activa,
        duracion_min=e.duracion_min,
        modalidad=e.modalidad,
    )


def _sede_to_type(s) -> SedeType:
    return SedeType(
        id=s.id,
        nombre=s.nombre,
        ciudad=s.ciudad,
        direccion=s.direccion,
        activa=s.activa,
        hora_apertura=_hora(s.hora_apertura),
        hora_cierre=_hora(s.hora_cierre),
    )


@strawberry.type
class Query:
    @strawberry.field
    def medicos(
        self,
        especialidad_id: Optional[int] = None,
        activo: Optional[bool] = None,
    ) -> list[MedicoType]:
        db = _db()
        try:
            repo = MedicoRepository(db)
            medicos = repo.list_all(especialidad_id=especialidad_id, activo=activo, con_jornadas=True)
            return [_medico_to_type(m) for m in medicos]
        finally:
            db.close()

    @strawberry.field
    def medico(self, id: int) -> Optional[MedicoType]:
        db = _db()
        try:
            m = MedicoRepository(db).find_by_id(id)
            return _medico_to_type(m) if m else None
        finally:
            db.close()

    @strawberry.field
    def especialidades(self) -> list[EspecialidadType]:
        db = _db()
        try:
            return [_especialidad_to_type(e) for e in EspecialidadRepository(db).list_all()]
        finally:
            db.close()

    @strawberry.field
    def especialidad(self, id: int) -> Optional[EspecialidadType]:
        db = _db()
        try:
            e = EspecialidadRepository(db).find_by_id(id)
            if not e:
                return None
            return _especialidad_to_type(e)
        finally:
            db.close()

    @strawberry.field
    def sedes(self) -> list[SedeType]:
        db = _db()
        try:
            return [_sede_to_type(s) for s in SedeRepository(db).list_all()]
        finally:
            db.close()

    @strawberry.field
    def horarios_disponibles(self, medico_id: int, fecha: str) -> list[HorarioType]:
        # Misma regla que REST /api/horarios/disponibles: sin fechas pasadas y solo los
        # que empiezan con ≥ CITAS_ANTICIPACION_HORAS de anticipación. FechaNoPermitida sale como
        # error de GraphQL con el mensaje en español.
        try:
            fecha_d = date.fromisoformat(fecha)
        except ValueError:
            raise ValueError("La fecha debe tener el formato AAAA-MM-DD.") from None
        db = _db()
        try:
            horarios = AvailabilityService(db).reservables(medico_id, fecha_d)
            return [
                HorarioType(
                    id=h.id,
                    medico_id=h.medico_id,
                    sede_id=h.sede_id,
                    fecha=str(h.fecha),
                    hora_inicio=str(h.hora_inicio),
                    hora_fin=str(h.hora_fin),
                    estado=h.estado,
                )
                for h in horarios
            ]
        finally:
            db.close()

    @strawberry.field
    def buscar_medicos(
        self,
        especialidad_id: Optional[int] = None,
        sede_id: Optional[int] = None,
    ) -> list[MedicoType]:
        db = _db()
        try:
            medicos = MedicoRepository(db).list_all(
                especialidad_id=especialidad_id, activo=True, con_jornadas=True
            )
            if sede_id is not None:
                medicos = [
                    m for m in medicos
                    if any(j.sede_id == sede_id for j in m.jornadas)
                ]
            return [_medico_to_type(m) for m in medicos]
        finally:
            db.close()
