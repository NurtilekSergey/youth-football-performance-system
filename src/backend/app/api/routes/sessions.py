from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_write, get_current_user, get_team_or_404
from app.db.session import get_db
from app.kpi import session_load
from app.models import Player, SessionEntry, TrainingSession, User
from app.schemas import SessionCreate, SessionOut

router = APIRouter(tags=["sessions"])


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(
    body: SessionCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> TrainingSession:
    team = get_team_or_404(db, body.team_id)
    ensure_write(user, team)
    team_player_ids = set(db.scalars(select(Player.id).where(Player.team_id == team.id)))
    unknown = [str(e.player_id) for e in body.entries if e.player_id not in team_player_ids]
    if unknown:
        raise HTTPException(422, f"Players not in this team: {', '.join(unknown)}")
    session = TrainingSession(team_id=team.id, held_on=body.held_on, duration_min=body.duration_min, type=body.type)
    for e in body.entries:
        load = session_load(e.rpe, body.duration_min) if e.attended and e.rpe is not None else None
        session.entries.append(SessionEntry(player_id=e.player_id, attended=e.attended, rpe=e.rpe, load_au=load))
    db.add(session)
    db.commit()
    return session
