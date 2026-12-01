"""
Lista de espera (ADR-0002): solicitudes de pacientes y ofertas de cupos.

Las reglas que no pueden romperse están en la base (índices únicos), no solo en
el código, porque appointment-service corre con varias réplicas:
  - una solicitud ACTIVA por paciente y especialidad;
  - un horario nunca se ofrece dos veces a la misma solicitud;
  - una solicitud tiene como mucho UNA oferta pendiente.
"""

from datetime import datetime, timezone

from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, String, Time, text

from src.config.database import Base

ESTADOS_SOLICITUD = ("activa", "atendida", "cancelada", "vencida", "cerrada")
ESTADOS_OFERTA = ("pendiente", "aceptada", "rechazada", "vencida", "anulada")
PRIORIDADES = {0: "Normal", 1: "Alta", 2: "Urgente"}
TAREA_ASIGNADOR = "asignador_lista_espera"


def _ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


def _unico_si(nombre: str, *columnas: str, condicion: str) -> Index:
    where = text(condicion)
    return Index(nombre, *columnas, unique=True, postgresql_where=where, sqlite_where=where)


class SolicitudEspera(Base):
    __tablename__ = "solicitudes_espera"
    __table_args__ = (
        _unico_si("uq_espera_activa_titular", "afiliado_id", "especialidad_id",
                  condicion="estado = 'activa' AND beneficiario_id IS NULL"),
        _unico_si("uq_espera_activa_beneficiario", "beneficiario_id", "especialidad_id",
                  condicion="estado = 'activa' AND beneficiario_id IS NOT NULL"),
        # El asignador: activas de una especialidad, por prioridad y antigüedad
        Index("ix_espera_estado_especialidad", "estado", "especialidad_id", "prioridad", "creado_en"),
        Index("ix_espera_afiliado", "afiliado_id"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    afiliado_id = Column(Integer, nullable=False)          # titular de la cuenta (a quien se avisa)
    beneficiario_id = Column(Integer, nullable=True)       # paciente, si no es el titular
    paciente_nombre = Column(String(200))
    especialidad_id = Column(Integer, nullable=False)
    especialidad_nombre = Column(String(100))
    # Preferencias opcionales: si se indican, solo se ofrecen cupos que las cumplan
    medico_id = Column(Integer, nullable=True)
    medico_nombre = Column(String(200))
    sede_id = Column(Integer, nullable=True)
    sede_nombre = Column(String(100))
    desde = Column(Date, nullable=False)
    hasta = Column(Date, nullable=False)
    prioridad = Column(Integer, nullable=False, default=0)   # 0 normal, 1 alta, 2 urgente (solo admin)
    estado = Column(String(20), nullable=False, default="activa")
    motivo_cierre = Column(String(200))
    cita_id = Column(Integer, nullable=True)                 # cita creada al aceptar una oferta
    creado_por = Column(String(20), nullable=False, default="paciente")  # paciente | admin
    creado_en = Column(DateTime, nullable=False, default=_ahora_utc)
    actualizado_en = Column(DateTime, nullable=False, default=_ahora_utc, onupdate=_ahora_utc)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "afiliado_id": self.afiliado_id,
            "beneficiario_id": self.beneficiario_id,
            "paciente_nombre": self.paciente_nombre,
            "especialidad_id": self.especialidad_id,
            "especialidad_nombre": self.especialidad_nombre,
            "medico_id": self.medico_id,
            "medico_nombre": self.medico_nombre,
            "sede_id": self.sede_id,
            "sede_nombre": self.sede_nombre,
            "desde": str(self.desde),
            "hasta": str(self.hasta),
            "prioridad": self.prioridad,
            "estado": self.estado,
            "motivo_cierre": self.motivo_cierre,
            "cita_id": self.cita_id,
            "creado_por": self.creado_por,
            "creado_en": self.creado_en.isoformat() if self.creado_en else None,
        }


class OfertaCupo(Base):
    __tablename__ = "ofertas_cupo"
    __table_args__ = (
        Index("uq_oferta_solicitud_horario", "solicitud_id", "horario_id", unique=True),
        _unico_si("uq_oferta_pendiente_por_solicitud", "solicitud_id", condicion="estado = 'pendiente'"),
        Index("ix_oferta_horario_estado", "horario_id", "estado"),
        Index("ix_oferta_estado_vence", "estado", "vence_en"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    solicitud_id = Column(Integer, ForeignKey("solicitudes_espera.id"), nullable=False)
    horario_id = Column(Integer, nullable=False)
    # Solo el SHA-256 del token: quien lea la base no puede usar las ofertas
    token_hash = Column(String(64), nullable=False, unique=True)
    estado = Column(String(20), nullable=False, default="pendiente")
    # Snapshot del cupo ofrecido: la página de la oferta no depende de medical-service
    fecha = Column(Date, nullable=False)
    hora_inicio = Column(Time, nullable=False)
    hora_fin = Column(Time, nullable=False)
    medico_id = Column(Integer, nullable=False)
    medico_nombre = Column(String(200))
    sede_id = Column(Integer, nullable=False)
    sede_nombre = Column(String(100))
    enviada_en = Column(DateTime, nullable=False, default=_ahora_utc)
    vence_en = Column(DateTime, nullable=False)              # UTC
    respondida_en = Column(DateTime, nullable=True)
    cita_id = Column(Integer, nullable=True)


class TareaControl(Base):
    """
    Una fila por tarea periódica que debe correr en UNA sola réplica a la vez:
    quien logra `SELECT … FOR UPDATE SKIP LOCKED` sobre su fila la ejecuta; las
    demás réplicas la saltan en esa vuelta.
    """
    __tablename__ = "tareas_control"

    nombre = Column(String(50), primary_key=True)
    ultima_ejecucion = Column(DateTime, nullable=True)
