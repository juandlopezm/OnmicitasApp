from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from src.config.settings import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    from src.models import afiliado  # noqa: F401 — registers models
    Base.metadata.create_all(bind=engine)
    agregar_columnas_nuevas(engine)


# Columnas agregadas después de la primera versión: create_all no las crea en
# tablas que ya existen. (tabla, columna, tipo SQL)
COLUMNAS_NUEVAS = (
    ("afiliados", "correo", "VARCHAR(120)"),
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


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
