"""Database models, following the draft ER diagram (diagrams/src/04-data-model.mmd).

Player data concern minors: only a pseudonym is stored, never a real name (NFR-03).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from enum import Enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Role(str, Enum):
    ADMIN = "admin"
    ANALYST = "analyst"
    COACH = "coach"


team_coach = Table(
    "team_coach",
    Base.metadata,
    Column("team_id", Uuid, ForeignKey("team.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", Uuid, ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "app_user"
    __table_args__ = (CheckConstraint("role in ('admin', 'analyst', 'coach')", name="ck_user_role"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    teams: Mapped[list[Team]] = relationship(secondary=team_coach, back_populates="coaches")


class Team(Base):
    __tablename__ = "team"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    age_group: Mapped[str] = mapped_column(String(16))  # e.g. U14
    season: Mapped[str] = mapped_column(String(16))  # e.g. 2026
    archived: Mapped[bool] = mapped_column(Boolean, default=False)

    coaches: Mapped[list[User]] = relationship(secondary=team_coach, back_populates="teams")
    players: Mapped[list[Player]] = relationship(back_populates="team")


class Player(Base):
    __tablename__ = "player"
    __table_args__ = (CheckConstraint("position in ('GK', 'DF', 'MF', 'FW')", name="ck_player_position"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("team.id", ondelete="RESTRICT"), index=True)
    pseudonym: Mapped[str] = mapped_column(String(32))
    birth_date: Mapped[date] = mapped_column(Date)
    position: Mapped[str | None] = mapped_column(String(2))
    dominant_foot: Mapped[str | None] = mapped_column(String(8))
    consent: Mapped[bool] = mapped_column(Boolean)

    team: Mapped[Team] = relationship(back_populates="players")
    test_results: Mapped[list[TestResult]] = relationship(back_populates="player", cascade="all, delete-orphan")


class Anthropometry(Base):
    __tablename__ = "anthropometry"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    player_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"), index=True)
    measured_on: Mapped[date] = mapped_column(Date)
    height_cm: Mapped[float] = mapped_column(Float)
    weight_kg: Mapped[float] = mapped_column(Float)
    sitting_height_cm: Mapped[float | None] = mapped_column(Float)
    percent_predicted_adult_height: Mapped[float | None] = mapped_column(Float)
    maturity_band: Mapped[str] = mapped_column(String(16), default="not_estimable")


class TestResult(Base):
    __tablename__ = "test_result"
    __test__ = False  # not a pytest test class

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    player_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"), index=True)
    kpi_id: Mapped[str] = mapped_column(String(16), index=True)
    value: Mapped[float] = mapped_column(Float)
    tested_on: Mapped[date] = mapped_column(Date)
    method: Mapped[str | None] = mapped_column(String(64))
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)

    player: Mapped[Player] = relationship(back_populates="test_results")


class TrainingSession(Base):
    __tablename__ = "training_session"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("team.id", ondelete="CASCADE"), index=True)
    held_on: Mapped[date] = mapped_column(Date)
    duration_min: Mapped[int] = mapped_column(Integer, CheckConstraint("duration_min > 0"))
    type: Mapped[str | None] = mapped_column(String(32))

    entries: Mapped[list[SessionEntry]] = relationship(back_populates="session", cascade="all, delete-orphan")


class SessionEntry(Base):
    __tablename__ = "session_entry"
    __table_args__ = (
        UniqueConstraint("session_id", "player_id"),
        CheckConstraint("rpe is null or (rpe >= 0 and rpe <= 10)", name="ck_entry_rpe"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("training_session.id", ondelete="CASCADE"))
    player_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"), index=True)
    attended: Mapped[bool] = mapped_column(Boolean)
    rpe: Mapped[int | None] = mapped_column(Integer)
    load_au: Mapped[float | None] = mapped_column(Float)

    session: Mapped[TrainingSession] = relationship(back_populates="entries")


class Wellness(Base):
    __tablename__ = "wellness"
    __table_args__ = (
        CheckConstraint(
            "sleep between 1 and 5 and fatigue between 1 and 5 and mood between 1 and 5 and soreness between 1 and 5",
            name="ck_wellness_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    player_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"), index=True)
    on_date: Mapped[date] = mapped_column(Date)
    sleep: Mapped[int] = mapped_column(Integer)
    fatigue: Mapped[int] = mapped_column(Integer)
    mood: Mapped[int] = mapped_column(Integer)
    soreness: Mapped[int] = mapped_column(Integer)


class MatchRecord(Base):
    __tablename__ = "match_record"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    player_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"), index=True)
    played_on: Mapped[date] = mapped_column(Date)
    minutes: Mapped[int] = mapped_column(Integer)
    tech_rating: Mapped[int | None] = mapped_column(Integer)


class RuleSet(Base):
    __tablename__ = "rule_set"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    version: Mapped[str] = mapped_column(String(16), unique=True)
    status: Mapped[str] = mapped_column(String(16))  # draft / active / retired
    rules: Mapped[dict] = mapped_column(JSON)  # copy of config/recommendation-rules.yaml
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Recommendation(Base):
    __tablename__ = "recommendation"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    player_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("player.id", ondelete="CASCADE"), index=True)
    rule_set_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rule_set.id", ondelete="RESTRICT"))
    rule_id: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    inputs: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    player: Mapped[Player] = relationship()
    rule_set: Mapped[RuleSet] = relationship(lazy="joined")
    decision: Mapped[Decision | None] = relationship(lazy="selectin", passive_deletes=True)

    @property
    def rule_set_version(self) -> str:
        return self.rule_set.version


class Decision(Base):
    __tablename__ = "decision"
    __table_args__ = (CheckConstraint("outcome in ('accepted', 'modified', 'rejected')", name="ck_decision_outcome"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recommendation.id", ondelete="CASCADE"), unique=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="RESTRICT"))
    outcome: Mapped[str] = mapped_column(String(16))
    comment: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
