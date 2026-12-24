"""Dashboard numbers (KPIs): the 4 cards on the first screen.

KPI = Key Performance Indicator, an "important number".

- Active members:      membership has not ended yet (expiry date is today or later).
- Revenue this month:  all money received from the 1st of this month up to today
                       (memberships and PT together).
- Expiring in 7 days:  active members whose membership ends between today and
                       7 days from now: the people to remind about renewing.
- High-risk members:   active members the churn model (app/ml/churn.py) marked
                       "high". 0 until the model has been trained once.

The admin sees all branches or picks one; a manager always sees their own
branch (the branch filter from app/auth/auth.py).
"""

from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.auth import allowed_branch_id, get_current_user
from app.connection.database import get_session
from app.helpers.models import Member, Payment, User

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

EXPIRING_WITHIN_DAYS = 7


def get_today() -> date:
    """Today's date. Tests replace this with a fixed date, so the numbers never change."""
    return date.today()


class KPIs(BaseModel):
    branch_id: int | None  # None = all branches
    today: date
    active_members: int
    revenue_this_month: Decimal
    expiring_in_7_days: int
    high_risk_members: int


def count_members(session: Session, branch_id: int | None, *conditions) -> int:
    """Count members that match all the conditions, in one branch or all."""
    query = select(func.count()).select_from(Member).where(*conditions)
    if branch_id is not None:
        query = query.where(Member.branch_id == branch_id)
    return session.scalar(query)


def revenue_between(session: Session, branch_id: int | None, start: date, end: date) -> Decimal:
    """Total money received from `start` to `end` (both days included)."""
    query = select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.paid_on >= start, Payment.paid_on <= end
    )
    if branch_id is not None:
        query = query.where(Payment.branch_id == branch_id)
    # Always 2 decimals (rupees and paise), e.g. 245500.00
    return Decimal(session.scalar(query)).quantize(Decimal("0.01"))


@router.get("/kpis", response_model=KPIs)
def kpis(
    branch_id: int | None = Query(None, description="Admin: pick a branch, or leave empty for all"),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> KPIs:
    """The 4 dashboard numbers for one branch, or all branches (admin)."""
    branch = allowed_branch_id(user, branch_id)  # managers: own branch only, else 403
    is_active = Member.expiry_date >= today

    return KPIs(
        branch_id=branch,
        today=today,
        active_members=count_members(session, branch, is_active),
        revenue_this_month=revenue_between(session, branch, today.replace(day=1), today),
        expiring_in_7_days=count_members(
            session,
            branch,
            is_active,
            Member.expiry_date <= today + timedelta(days=EXPIRING_WITHIN_DAYS),
        ),
        high_risk_members=count_members(session, branch, Member.churn_risk == "high", is_active),
    )
