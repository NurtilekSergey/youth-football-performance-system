import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_read, ensure_write, get_current_user, get_player_or_404, get_team_or_404
from app.db.session import get_db
from app.kpi import is_plausible
from app.models import Player, TestResult, User
from app.schemas import KpiSummary, PlayerCreate, PlayerOut, TestResultCreate, TestResultOut
from app.services.kpis import player_kpi_summary

router = APIRouter(tags=["players"])


@router.post("/players", response_model=PlayerOut, status_code=status.HTTP_201_CREATED)
def create_player(body: PlayerCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Player:
    team = get_team_or_404(db, body.team_id)
    ensure_write(user, team)
    player = Player(**body.model_dump())
    db.add(player)
    db.commit()
    return player


@router.get("/players/{player_id}", response_model=PlayerOut)
def get_player(player_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Player:
    player = get_player_or_404(db, player_id)
    ensure_read(user, player.team)
    return player


@router.post("/players/{player_id}/tests", response_model=TestResultOut, status_code=status.HTTP_201_CREATED)
def record_test(
    player_id: uuid.UUID,
    body: TestResultCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TestResult:
    player = get_player_or_404(db, player_id)
    ensure_write(user, player.team)
    if not is_plausible(body.kpi_id, body.value):
        raise HTTPException(
            422, f"Value {body.value} is outside the plausible range for {body.kpi_id}"
        )
    result = TestResult(player_id=player.id, **body.model_dump())
    db.add(result)
    db.commit()
    return result


@router.get("/players/{player_id}/tests", response_model=list[TestResultOut])
def list_tests(
    player_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[TestResult]:
    player = get_player_or_404(db, player_id)
    ensure_read(user, player.team)
    stmt = select(TestResult).where(TestResult.player_id == player.id).order_by(TestResult.tested_on)
    return list(db.scalars(stmt))


@router.get("/players/{player_id}/kpis", response_model=KpiSummary)
def player_kpis(player_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    player = get_player_or_404(db, player_id)
    ensure_read(user, player.team)
    return player_kpi_summary(db, player)
