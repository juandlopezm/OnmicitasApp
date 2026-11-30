import logging

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from src.config.settings import settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    from src.models import all_models  # noqa: F401
    from sqlalchemy import text
    Base.metadata.create_all(bind=engine)
    # Idempotent column migrations (ADD COLUMN IF NOT EXISTS)
    with engine.begin() as conn:
        conn.execute(text(
            "ALTER TABLE especialidades ADD COLUMN IF NOT EXISTS duracion_min INTEGER NOT NULL DEFAULT 30"
        ))
        conn.execute(text(
            "ALTER TABLE especialidades ADD COLUMN IF NOT EXISTS modalidad VARCHAR(20) NOT NULL DEFAULT 'presencial'"
        ))
        conn.execute(text(
            "ALTER TABLE sedes ADD COLUMN IF NOT EXISTS hora_apertura TIME"
        ))
        conn.execute(text(
            "ALTER TABLE sedes ADD COLUMN IF NOT EXISTS hora_cierre TIME"
        ))

    # Unique index on existing DBs (create_all only adds indexes to new tables)
    from src.models.horario import Horario
    crear_indice_unico_seguro(
        engine,
        next(i for i in Horario.__table__.indexes if i.name == "uq_horarios_medico_fecha_hora"),
        """
        SELECT COUNT(*) FROM (
            SELECT 1 FROM horarios
            GROUP BY medico_id, fecha, hora_inicio
            HAVING COUNT(*) > 1
        ) duplicados
        """,
    )


def crear_indice_unico_seguro(engine, index, consulta_duplicados: str) -> bool:
    """
    Creates a unique index only if the table has no duplicate rows for it.

    With duplicates the index is skipped and a warning is logged (the service
    still starts); clean them up with db/migrations/unique_constraints.sql.
    Returns True if the index exists after the call.
    """
    try:
        with engine.begin() as conn:
            duplicados = conn.execute(text(consulta_duplicados)).scalar() or 0
            if duplicados:
                logger.warning(
                    "[init_db] Índice %s NO creado: hay %d grupos de filas duplicadas. "
                    "Ver db/migrations/unique_constraints.sql",
                    index.name, duplicados,
                )
                return False
            index.create(bind=conn, checkfirst=True)
            return True
    except Exception as exc:  # e.g. another replica creating it at the same time
        logger.warning("[init_db] No se pudo crear el índice %s: %s", index.name, exc)
        return False


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
