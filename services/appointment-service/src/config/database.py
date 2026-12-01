import json
import logging
from collections import Counter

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
    from src.models.lista_espera import TAREA_ASIGNADOR, TareaControl  # lista de espera (ADR-0002)
    Base.metadata.create_all(bind=engine)
    registrar_tarea(engine, TareaControl, TAREA_ASIGNADOR)
    agregadas = agregar_columnas_nuevas(engine)
    completar_cancelada_en(engine)
    if "citas.reagendamientos" in agregadas:
        reconstruir_reagendamientos(engine)
    # Unique indexes on existing DBs (create_all only adds indexes to new tables)
    for indice, consulta_duplicados in INDICES_UNICOS:
        crear_indice_unico_seguro(engine, indice, consulta_duplicados)


# Columnas agregadas después de la primera versión: create_all no las crea en
# tablas que ya existen. (tabla, columna, tipo SQL)
COLUMNAS_NUEVAS = (
    ("citas", "recordatorio_enviado_en", "TIMESTAMP"),
    ("citas", "paciente_edad", "INTEGER"),
    ("citas", "cancelada_en", "TIMESTAMP"),
    ("citas", "reagendamientos", "INTEGER NOT NULL DEFAULT 0"),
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


def registrar_tarea(engine, modelo, nombre: str) -> None:
    """Crea la fila de control de una tarea de réplica única si no existe (idempotente)."""
    with sessionmaker(bind=engine)() as db:
        if db.get(modelo, nombre) is None:
            db.add(modelo(nombre=nombre))
            try:
                db.commit()
            except Exception:  # otra réplica la creó al mismo tiempo
                db.rollback()


def completar_cancelada_en(engine) -> int:
    """
    Citas canceladas antes de existir cancelada_en: se usa actualizado_en como
    mejor aproximación (era la última modificación). Idempotente.
    """
    with engine.begin() as conn:
        resultado = conn.execute(text(
            "UPDATE citas SET cancelada_en = actualizado_en "
            "WHERE estado = 'cancelada' AND cancelada_en IS NULL"
        ))
        return resultado.rowcount or 0


def reconstruir_reagendamientos(engine) -> int:
    """
    Al crear citas.reagendamientos, cuenta los reagendamientos pasados a partir
    del outbox (cada uno dejó un evento cita.rescheduled con el id de la cita).
    Solo se ejecuta cuando la columna se acaba de agregar; asigna (no suma), así
    que repetirlo da el mismo resultado. Devuelve cuántas citas actualizó.
    """
    with engine.begin() as conn:
        payloads = conn.execute(text(
            "SELECT payload FROM eventos_pendientes WHERE routing_key = 'cita.rescheduled'"
        )).scalars()
        conteo = Counter()
        for payload in payloads:
            try:
                conteo[int(json.loads(payload)["id"])] += 1
            except (ValueError, KeyError, TypeError):
                continue
        for cita_id, veces in conteo.items():
            conn.execute(
                text("UPDATE citas SET reagendamientos = :veces WHERE id = :id"),
                {"veces": veces, "id": cita_id},
            )
    if conteo:
        logger.info("[init_db] reagendamientos reconstruidos para %d cita(s) desde el outbox", len(conteo))
    return len(conteo)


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
