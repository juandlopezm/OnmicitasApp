"""
Fixtures for auth-service tests (in-memory SQLite, no Docker needed).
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
from src.models.user_credential import UserCredential
from src.routers import user_admin


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    for i, correo in ((1, "uno@example.com"), (2, "dos@example.com")):
        c = UserCredential(id=i, tipo_documento="CC", numero_documento=f"10{i}", correo=correo,
                           role="afiliado", user_id=i, activo=True)
        c.set_password("secreto123")
        session.add(c)
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[user_admin.require_admin] = lambda: {"sub": "1", "role": "admin"}
    yield TestClient(app)
    app.dependency_overrides.clear()
