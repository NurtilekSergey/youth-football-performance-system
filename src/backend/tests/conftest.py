"""Test fixtures: an in-memory SQLite database replaces PostgreSQL for fast API tests.

The real PostgreSQL schema is created by Alembic migrations (checked in CI).
"""
import os

os.environ.setdefault("APP_SECRET_KEY", "test-secret-key-not-for-production")
os.environ.setdefault("BCRYPT_ROUNDS", "4")  # fast hashing in tests only

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.models import Role, Team, User


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = Session()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture()
def client(db_session):
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def make_user(db, email: str, role: Role, password: str = "password123") -> User:
    user = User(email=email, role=role.value, password_hash=hash_password(password))
    db.add(user)
    db.commit()
    return user


def login(client, email: str, password: str = "password123") -> dict:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture()
def world(db_session, client):
    """Admin, analyst, two coaches and two teams: coach_x owns team X, coach_y owns team Y."""
    make_user(db_session, "admin@example.com", Role.ADMIN)
    make_user(db_session, "analyst@example.com", Role.ANALYST)
    coach_x = make_user(db_session, "coach.x@example.com", Role.COACH)
    coach_y = make_user(db_session, "coach.y@example.com", Role.COACH)
    team_x = Team(name="Team X", age_group="U14", season="2026", coaches=[coach_x])
    team_y = Team(name="Team Y", age_group="U14", season="2026", coaches=[coach_y])
    db_session.add_all([team_x, team_y])
    db_session.commit()
    return {
        "team_x": team_x,
        "team_y": team_y,
        "admin": login(client, "admin@example.com"),
        "analyst": login(client, "analyst@example.com"),
        "coach_x": login(client, "coach.x@example.com"),
        "coach_y": login(client, "coach.y@example.com"),
    }
