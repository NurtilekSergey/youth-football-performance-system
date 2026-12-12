import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_read, get_current_user, get_team_or_404, require_roles
from app.db.session import get_db
from app.models import Player, Role, Team, User
from app.schemas import PlayerOut, TeamCreate, TeamOut

router = APIRouter(tags=["teams"])


@router.get("/teams", response_model=list[TeamOut])
def list_teams(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[Team]:
    if user.role == Role.COACH.value:
        return [t for t in user.teams if not t.archived]
    return list(db.scalars(select(Team).where(Team.archived.is_(False)).order_by(Team.name)))


@router.post("/teams", response_model=TeamOut, status_code=status.HTTP_201_CREATED)
def create_team(
    body: TeamCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(Role.ADMIN)),
) -> Team:
    coaches = list(db.scalars(select(User).where(User.id.in_(body.coach_ids)))) if body.coach_ids else []
    if len(coaches) != len(set(body.coach_ids)) or any(c.role != Role.COACH.value for c in coaches):
        raise HTTPException(422, "coach_ids must reference existing coaches")
    team = Team(name=body.name, age_group=body.age_group, season=body.season, coaches=coaches)
    db.add(team)
    db.commit()
    return team


@router.get("/teams/{team_id}/players", response_model=list[PlayerOut])
def list_players(
    team_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[Player]:
    team = get_team_or_404(db, team_id)
    ensure_read(user, team)
    return list(db.scalars(select(Player).where(Player.team_id == team.id).order_by(Player.pseudonym)))
