"""Member endpoints. Every one goes through the branch filter in app/auth/auth.py."""

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth.auth import allowed_branch_id, get_current_user
from app.connection.database import get_session
from app.helpers.models import Member, User
from app.management.dashboard import get_today

router = APIRouter(prefix="/members", tags=["members"])


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # build it straight from a Member row

    id: int
    branch_id: int
    branch_name: str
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
    active_only: bool = Query(False, description="Leave out members whose membership has ended"),
    expiring_in_days: int | None = Query(
        None, ge=0, le=366, description="Only active members whose membership ends within this many days"
    ),
    sort: Literal["id", "expiry_date", "churn_score"] = Query(
        "id", description="expiry_date: ends soonest first. churn_score: most likely to leave first"
    ),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> list[Member]:
    """List members, page by page. Managers only ever see their own branch."""
    branch = allowed_branch_id(user, branch_id)
    query = select(Member).options(joinedload(Member.branch))  # branch names come in the same query
    if branch is not None:
        query = query.where(Member.branch_id == branch)
    if risk is not None:
        query = query.where(Member.churn_risk == risk)
    # Same rules as the dashboard cards, so a table and its card always agree.
    if active_only or expiring_in_days is not None:
        query = query.where(Member.expiry_date >= today)
    if expiring_in_days is not None:
        query = query.where(Member.expiry_date <= today + timedelta(days=expiring_in_days))

    if sort == "expiry_date":
        query = query.order_by(Member.expiry_date)
    elif sort == "churn_score":
        query = query.order_by(Member.churn_score.desc().nulls_last())  # not scored = at the end
    # The id comes last, so members with the same date or score keep the same order on every page.
    query = query.order_by(Member.id).limit(limit).offset(offset)
    return list(session.scalars(query))
