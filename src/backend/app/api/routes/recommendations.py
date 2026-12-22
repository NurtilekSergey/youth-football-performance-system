import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import ensure_read, ensure_write, get_current_user, get_player_or_404
from app.db.session import get_db
from app.models import Decision, Recommendation, User
from app.schemas import DecisionCreate, DecisionOut, RecommendationOut
from app.services.recommendations import player_recommendations

router = APIRouter(tags=["recommendations"])


@router.get("/players/{player_id}/recommendations", response_model=list[RecommendationOut])
def list_recommendations(
    player_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[Recommendation]:
    player = get_player_or_404(db, player_id)
    ensure_read(user, player.team)
    return player_recommendations(db, player)


@router.post("/recommendations/{id}/decision", response_model=DecisionOut, status_code=status.HTTP_201_CREATED)
def record_decision(
    recommendation_id: Annotated[uuid.UUID, Path(alias="id")],
    body: DecisionCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Decision:
    """FR-14: one decision per recommendation, stored with user and time."""
    recommendation = db.get(Recommendation, recommendation_id)
    if recommendation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recommendation not found")
    ensure_write(user, recommendation.player.team)
    decision = Decision(recommendation_id=recommendation.id, user_id=user.id, **body.model_dump())
    db.add(decision)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A decision is already recorded") from None
    return decision
