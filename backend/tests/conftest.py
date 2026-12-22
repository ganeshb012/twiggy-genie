"""Shared pytest fixtures using an isolated temporary SQLite database."""

from collections.abc import Generator
from pathlib import Path
import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config import get_settings
from backend.app.database.base import Base
from backend.app.database.session import create_db_engine, get_db
from backend.app.main import create_app
from backend.app import models  # noqa: F401


@pytest.fixture(scope="session")
def test_jwt_secret() -> str:
    return secrets.token_urlsafe(48)


@pytest.fixture(autouse=True)
def configure_test_env(monkeypatch: pytest.MonkeyPatch, test_jwt_secret: str) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", test_jwt_secret)
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "60")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("SIMULATOR_ENABLED", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Provide a fresh SQLite database with foreign keys enabled per test."""
    db_file = tmp_path / "test_twiggy_genie.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _connection_record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient wired to the isolated test DB session."""
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
