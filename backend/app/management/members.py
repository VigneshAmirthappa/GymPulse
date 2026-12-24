"""Member endpoints. Every one goes through the branch filter in app/auth/auth.py."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.auth import allowed_branch_id, get_current_user
from app.connection.database import get_session
from app.helpers.models import Member, User

router = APIRouter(prefix="/members", tags=["members"])


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # build it straight from a Member row

    id: int
    branch_id: int
    full_name: str
    join_date: date
    expiry_date: date
    plan_id: int | None
    has_pt: bool
    last_visit_date: date | None
    churn_score: float | None  # chance of leaving at the next renewal, 0 to 1 (None = not scored)
    churn_risk: str | None     # low / medium / high, from the churn model (app/ml/churn.py)


@router.get("", response_model=list[MemberOut])
def list_members(
    branch_id: int | None = Query(None, description="Admin: pick a branch, or leave empty for all"),
    risk: Literal["low", "medium", "high"] | None = Query(None, description="Only members with this churn risk"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[Member]:
    """List members, page by page. Managers only ever see their own branch."""
    branch = allowed_branch_id(user, branch_id)
    query = select(Member).order_by(Member.id).limit(limit).offset(offset)
    if branch is not None:
        query = query.where(Member.branch_id == branch)
    if risk is not None:
        query = query.where(Member.churn_risk == risk)
    return list(session.scalars(query))
