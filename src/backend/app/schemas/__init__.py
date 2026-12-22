"""Request/response schemas (match api/openapi.yaml)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.kpi import FIELD_TEST_KPIS


class Login(BaseModel):
    email: EmailStr
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    full_name: str | None = None
    role: Literal["admin", "analyst", "coach"]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    full_name: str | None
    role: str


class TeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    age_group: str = Field(pattern=r"^U\d{1,2}$", examples=["U14"])
    season: str = Field(min_length=4, max_length=16, examples=["2026"])
    coach_ids: list[uuid.UUID] = []


class TeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    age_group: str
    season: str
    archived: bool


class PlayerCreate(BaseModel):
    pseudonym: str = Field(min_length=1, max_length=32, examples=["P-017"])
    birth_date: date
    position: Literal["GK", "DF", "MF", "FW"] | None = None
    dominant_foot: Literal["left", "right", "both"] | None = None
    team_id: uuid.UUID
    consent: bool

    @field_validator("birth_date")
    @classmethod
    def plausible_birth_date(cls, v: date) -> date:
        today = date.today()
        age = (today - v).days / 365.25
        if not 5 <= age <= 25:
            raise ValueError("birth date gives an age outside 5-25 years")
        return v

    @field_validator("consent")
    @classmethod
    def consent_required(cls, v: bool) -> bool:
        if not v:
            raise ValueError("consent is required before storing a minor's data")
        return v


class PlayerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    pseudonym: str
    birth_date: date
    position: str | None
    team_id: uuid.UUID
    consent: bool


class TestResultCreate(BaseModel):
    __test__ = False
    kpi_id: Literal[FIELD_TEST_KPIS]  # type: ignore[valid-type]
    value: float
    tested_on: date
    method: str | None = Field(default=None, max_length=64)

    @field_validator("tested_on")
    @classmethod
    def not_in_future(cls, v: date) -> date:
        if v > date.today():
            raise ValueError("test date is in the future")
        return v


class TestResultOut(BaseModel):
    __test__ = False
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    player_id: uuid.UUID
    kpi_id: str
    value: float
    tested_on: date
    method: str | None
    flagged: bool


class SessionEntryIn(BaseModel):
    player_id: uuid.UUID
    attended: bool
    rpe: int | None = Field(default=None, ge=0, le=10)


class SessionCreate(BaseModel):
    team_id: uuid.UUID
    held_on: date
    duration_min: int = Field(ge=1, le=600)
    type: str | None = None
    entries: list[SessionEntryIn]

    @model_validator(mode="after")
    def unique_players(self) -> "SessionCreate":
        ids = [e.player_id for e in self.entries]
        if len(ids) != len(set(ids)):
            raise ValueError("a player appears twice in the session")
        return self


class SessionEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    player_id: uuid.UUID
    attended: bool
    rpe: int | None
    load_au: float | None


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    team_id: uuid.UUID
    held_on: date
    duration_min: int
    entries: list[SessionEntryOut]


class TrendOut(BaseModel):
    first: float
    previous: float | None
    change_from_first: float
    change_from_previous: float | None
    improved: bool | None


class KpiItem(BaseModel):
    kpi_id: str
    latest: float | None
    latest_date: date | None
    z_score_cohort: float | None
    percentile: float | None
    cohort: str | None
    norm_source: str | None
    n_observations: int
    outlier: bool
    insufficient_data: bool
    trend: TrendOut | None


class KpiSummary(BaseModel):
    player_id: uuid.UUID
    age_group: str
    maturity_band: str
    kpis: list[KpiItem]


class DecisionCreate(BaseModel):
    outcome: Literal["accepted", "modified", "rejected"]
    comment: str | None = Field(default=None, max_length=2000)


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    recommendation_id: uuid.UUID
    user_id: uuid.UUID
    outcome: str
    comment: str | None
    decided_at: datetime


class RecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    rule_id: str
    text: str
    rationale: str
    inputs: dict
    rule_set_version: str
    created_at: datetime
    decision: DecisionOut | None
