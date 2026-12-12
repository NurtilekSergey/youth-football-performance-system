"""Shared dependencies: current user and role/team access checks (FR-01, NFR-02)."""
import uuid
from collections.abc import Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import Player, Role, Team, User

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if creds is None:
        raise unauthorized
    try:
        payload = decode_access_token(creds.credentials)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized from None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_roles(*roles: Role) -> Callable[[User], User]:
    allowed = {r.value for r in roles}

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot do this")
        return user

    return checker


def can_read_team(user: User, team: Team) -> bool:
    if user.role in (Role.ADMIN.value, Role.ANALYST.value):
        return True
    return any(c.id == user.id for c in team.coaches)


def can_write_team(user: User, team: Team) -> bool:
    if user.role == Role.ADMIN.value:
        return True
    return user.role == Role.COACH.value and any(c.id == user.id for c in team.coaches)


def get_team_or_404(db: Session, team_id: uuid.UUID) -> Team:
    team = db.get(Team, team_id)
    if team is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Team not found")
    return team


def get_player_or_404(db: Session, player_id: uuid.UUID) -> Player:
    player = db.get(Player, player_id)
    if player is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Player not found")
    return player


def ensure_read(user: User, team: Team) -> None:
    if not can_read_team(user, team):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your team")


def ensure_write(user: User, team: Team) -> None:
    if not can_write_team(user, team):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your team")
