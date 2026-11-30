from sqlalchemy.orm import Session
from src.models.cita import Cita, ESTADOS_ACTIVOS
from src.paginacion import filtro_texto, paginar


class CitaRepository:
    def __init__(self, db: Session):
        self.db = db

    def find_by_id(self, cita_id: int) -> Cita | None:
        return self.db.query(Cita).filter(Cita.id == cita_id).first()

    def find_by_id_for_update(self, cita_id: int) -> Cita | None:
        """SELECT ... FOR UPDATE: evita que dos solicitudes simultáneas cambien la misma cita."""
        return self.db.query(Cita).filter(Cita.id == cita_id).with_for_update().first()

    def get_activas_afiliado(self, afiliado_id: int) -> list[Cita]:
        return (
            self.db.query(Cita)
            .filter(
                Cita.afiliado_id == afiliado_id,
                Cita.estado.in_(ESTADOS_ACTIVOS),
            )
            .order_by(Cita.fecha, Cita.hora_inicio)
            .all()
        )

    def get_historial_afiliado(self, afiliado_id: int) -> list[Cita]:
        return (
            self.db.query(Cita)
            .filter(Cita.afiliado_id == afiliado_id)
            .order_by(Cita.fecha.desc(), Cita.hora_inicio.desc())
            .all()
        )

    def list_all(
        self,
        estado: str | None = None,
        medico_id: int | None = None,
        desde=None,
        hasta=None,
    ) -> list[Cita]:
        return self.buscar(estado=estado, medico_id=medico_id, desde=desde, hasta=hasta)[0]

    def buscar(
        self,
        estado: str | None = None,
        medico_id: int | None = None,
        desde=None,
        hasta=None,
        texto: str | None = None,
        pagina: int | None = None,
        limite: int | None = None,
    ) -> tuple[list[Cita], int]:
        """Filtros + búsqueda por texto + paginación opcional. Devuelve (citas, total)."""
        q = self.db.query(Cita)
        if estado:
            q = q.filter(Cita.estado == estado)
        if medico_id:
            q = q.filter(Cita.medico_id == medico_id)
        if desde:
            q = q.filter(Cita.fecha >= desde)
        if hasta:
            q = q.filter(Cita.fecha <= hasta)
        # Mismos campos que buscaba la tabla del frontend
        q = q.filter(*filtro_texto(texto, [
            Cita.paciente_nombre, Cita.medico_nombre, Cita.especialidad_nombre, Cita.sede_nombre,
        ]))
        q = q.order_by(Cita.fecha.desc(), Cita.hora_inicio, Cita.id)
        return paginar(q, pagina, limite)

    def existe_cita_activa_para_especialidad(
        self,
        afiliado_id: int,
        especialidad_id: int,
        beneficiario_id: int | None = None,
    ) -> bool:
        """Retorna True si el paciente ya tiene una cita activa para esa especialidad."""
        q = self.db.query(Cita).filter(
            Cita.especialidad_id == especialidad_id,
            Cita.estado.in_(ESTADOS_ACTIVOS),
        )
        if beneficiario_id is not None:
            q = q.filter(Cita.beneficiario_id == beneficiario_id)
        else:
            q = q.filter(
                Cita.afiliado_id == afiliado_id,
                Cita.beneficiario_id.is_(None),
            )
        return q.first() is not None

    def save(self, cita: Cita) -> Cita:
        self.db.add(cita)
        self.db.commit()
        self.db.refresh(cita)
        return cita

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
