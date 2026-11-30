"""
Fixtures for user-service tests (in-memory SQLite, no Docker needed).
"""

import os

# Must be set before importing src.* (the engine is created at import time).
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.app import app
from src.config.database import Base, get_db
from src.models.afiliado import Afiliado
from src.routers import profile, registration, search

COTIZANTE_ID = 1


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    session.add(Afiliado(id=COTIZANTE_ID, tipo_documento="CC", numero_documento="1234567890",
                         nombres="Carlos", apellidos="Ruiz", tipo="cotizante", estado="activo"))
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def client(db):
    admin = lambda: {"sub": "1", "role": "admin"}  # noqa: E731
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[profile.require_afiliado] = lambda: {"sub": str(COTIZANTE_ID), "role": "afiliado"}
    app.dependency_overrides[registration.require_admin] = admin
    app.dependency_overrides[search.require_admin] = admin
    yield TestClient(app)
    app.dependency_overrides.clear()
