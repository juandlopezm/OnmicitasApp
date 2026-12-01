import logging

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from src.config.settings import settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    from src.models.cita import INDICES_UNICOS
    from src.models.evento_pendiente import EventoPendiente  # noqa: F401  (tabla outbox)
    Base.metadata.create_all(bind=engine)
    agregar_columnas_nuevas(engine)
    # Unique indexes on existing DBs (create_all only adds indexes to new tables)
    for indice, consulta_duplicados in INDICES_UNICOS:
        crear_indice_unico_seguro(engine, indice, consulta_duplicados)


# Columnas agregadas después de la primera versión: create_all no las crea en
# tablas que ya existen. (tabla, columna, tipo SQL)
COLUMNAS_NUEVAS = (
    ("citas", "recordatorio_enviado_en", "TIMESTAMP"),
)


def agregar_columnas_nuevas(engine) -> list[str]:
    """Adds the missing columns. Idempotent. Returns the columns added."""
    inspector = inspect(engine)
    # Postgres: IF NOT EXISTS evita el error si dos réplicas arrancan a la vez
    si_no_existe = "IF NOT EXISTS " if engine.dialect.name == "postgresql" else ""
    agregadas = []
    for tabla, columna, tipo in COLUMNAS_NUEVAS:
        existentes = {c["name"] for c in inspector.get_columns(tabla)}
        if columna not in existentes:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {tabla} ADD COLUMN {si_no_existe}{columna} {tipo}"))
            agregadas.append(f"{tabla}.{columna}")
    return agregadas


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
