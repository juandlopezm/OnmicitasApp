from collections import defaultdict
from datetime import date, time
from sqlalchemy import select
from sqlalchemy.orm import Session
from src.models.horario import Horario
from src.models.dia_no_habil import DiaNoHabil
from src.models.medico import Medico
from src.repositories.condiciones_horario import empieza_desde
from src.paginacion import paginar


class HorarioRepository:
    def __init__(self, db: Session):
        self.db = db

    def find_by_id(self, horario_id: int) -> Horario | None:
        return self.db.query(Horario).filter(Horario.id == horario_id).first()

    def find_by_id_for_update(self, horario_id: int) -> Horario | None:
        """SELECT FOR UPDATE — used by internal lock/unlock endpoints."""
        return (
            self.db.execute(
                select(Horario)
                .where(Horario.id == horario_id)
                .with_for_update()
            )
            .scalars()
            .first()
        )

    def get_disponibles(self, medico_id: int, fecha: date) -> list[Horario]:
        return (
            self.db.query(Horario)
            .filter(
                Horario.medico_id == medico_id,
                Horario.fecha == fecha,
                Horario.estado == "disponible",
            )
            .order_by(Horario.hora_inicio)
            .all()
        )

    def libres_de_especialidad(
        self,
        especialidad_id: int,
        desde: date,
        hasta: date,
        desde_momento,
        medico_id: int | None = None,
        sede_id: int | None = None,
        limite: int = 500,
    ) -> list[tuple[Horario, Medico]]:
        """
        Horarios disponibles de médicos activos de una especialidad, en [desde, hasta]
        y que empiezan en o después de `desde_momento` (hora local), del más próximo
        al más lejano. Lo usa la lista de espera de appointment-service.
        """
        consulta = (
            self.db.query(Horario, Medico)
            .join(Medico, Medico.id == Horario.medico_id)
            .filter(
                Horario.estado == "disponible",
                Medico.activo.is_(True),
                Medico.especialidad_id == especialidad_id,
                Horario.fecha >= desde,
                Horario.fecha <= hasta,
                empieza_desde(desde_momento),
            )
        )
        if medico_id is not None:
            consulta = consulta.filter(Horario.medico_id == medico_id)
        if sede_id is not None:
            consulta = consulta.filter(Horario.sede_id == sede_id)
        return consulta.order_by(Horario.fecha, Horario.hora_inicio, Horario.id).limit(limite).all()

    def list_all(
        self,
        medico_id: int | None = None,
        fecha: date | None = None,
        desde: date | None = None,
        hasta: date | None = None,
        estado: str | None = None,
        pagina: int | None = None,
        limite: int | None = None,
    ) -> list[Horario]:
        return self.buscar(medico_id, fecha, desde, hasta, estado, pagina, limite)[0]

    def buscar(
        self,
        medico_id: int | None = None,
        fecha: date | None = None,
        desde: date | None = None,
        hasta: date | None = None,
        estado: str | None = None,
        pagina: int | None = None,
        limite: int | None = None,
    ) -> tuple[list[Horario], int]:
        """Filtros + paginación opcional. Devuelve (horarios, total)."""
        q = self.db.query(Horario)
        if medico_id:
            q = q.filter(Horario.medico_id == medico_id)
        if fecha:
            q = q.filter(Horario.fecha == fecha)
        if desde:
            q = q.filter(Horario.fecha >= desde)
        if hasta:
            q = q.filter(Horario.fecha <= hasta)
        if estado:
            q = q.filter(Horario.estado == estado)
        return paginar(q.order_by(Horario.fecha, Horario.hora_inicio, Horario.id), pagina, limite)

    def existe_solapado(self, medico_id: int, fecha: date, inicio: time, fin: time) -> bool:
        """True si el médico ya tiene un horario ese día que se cruza con [inicio, fin)."""
        return (
            self.db.query(Horario.id)
            .filter(
                Horario.medico_id == medico_id,
                Horario.fecha == fecha,
                Horario.hora_inicio < fin,
                Horario.hora_fin > inicio,
            )
            .first()
            is not None
        )

    def intervalos_por_fecha(
        self, medico_id: int, desde: date, hasta: date
    ) -> dict[date, list[tuple[time, time]]]:
        """Intervalos (inicio, fin) ya existentes del médico, agrupados por fecha."""
        filas = (
            self.db.query(Horario.fecha, Horario.hora_inicio, Horario.hora_fin)
            .filter(
                Horario.medico_id == medico_id,
                Horario.fecha >= desde,
                Horario.fecha <= hasta,
            )
            .all()
        )
        resultado: dict[date, list[tuple[time, time]]] = defaultdict(list)
        for fecha, inicio, fin in filas:
            resultado[fecha].append((inicio, fin))
        return resultado

    def save(self, horario: Horario) -> Horario:
        self.db.add(horario)
        self.db.commit()
        self.db.refresh(horario)
        return horario

    def bulk_save(self, horarios: list[Horario]) -> int:
        self.db.add_all(horarios)
        self.db.commit()
        return len(horarios)

    def tiene_ocupados(self, medico_id: int) -> bool:
        """True si el médico tiene algún horario ocupado (es decir, con una cita)."""
        return (
            self.db.query(Horario.id)
            .filter(Horario.medico_id == medico_id, Horario.estado == "ocupado")
            .first()
            is not None
        )

    def borrar_libres_de_medico(self, medico_id: int) -> int:
        """Borra los horarios sin cita (disponible/bloqueado) del médico. No hace commit."""
        return (
            self.db.query(Horario)
            .filter(Horario.medico_id == medico_id, Horario.estado != "ocupado")
            .delete(synchronize_session=False)
        )

    def sede_en_uso(self, sede_id: int) -> bool:
        return self.db.query(Horario.id).filter(Horario.sede_id == sede_id).first() is not None

    def delete(self, horario: Horario) -> None:
        self.db.delete(horario)
        self.db.commit()

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    # Días no hábiles
    def get_dias_no_habiles(self) -> list[DiaNoHabil]:
        return self.db.query(DiaNoHabil).order_by(DiaNoHabil.fecha).all()

    def find_dia_no_habil(self, dia_id: int) -> DiaNoHabil | None:
        return self.db.query(DiaNoHabil).filter(DiaNoHabil.id == dia_id).first()

    def find_dia_no_habil_by_fecha(self, fecha: date) -> DiaNoHabil | None:
        return self.db.query(DiaNoHabil).filter(DiaNoHabil.fecha == fecha).first()

    def save_dia_no_habil(self, dia: DiaNoHabil) -> DiaNoHabil:
        self.db.add(dia)
        self.db.commit()
        self.db.refresh(dia)
        return dia

    def delete_dia_no_habil(self, dia: DiaNoHabil) -> None:
        self.db.delete(dia)
        self.db.commit()
