"""Revenue target planner (issue #11): is the goal within reach, and if not, how to close the gap.

There is no new ML model here. It is arithmetic on top of the two we have: the
forecast (issue #10) says how much money to expect next quarter, and the churn
model (issue #9) says which renewals are at risk.

Step 2 - what each lever is worth
---------------------------------
A branch has 4 ways ("levers") to earn more than the forecast. For each one we
work out what ONE more is worth in rupees, and the most there can be:

- renewals     save a member who may leave. Worth the branch's average renewal
               payment. Limit: how many we EXPECT to leave among the medium and
               high risk members renewing in the quarter (their churn chances
               added up). Not all of them: many would renew anyway, and the
               forecast already counts on that money.
- new_members  sign up someone new. Worth the average first payment. No limit.
- pt           sell personal training. Worth the average PT payment. Limit:
               active members who have no PT now.
- upgrades     move a member to the next longer plan when they renew. Worth the
               EXTRA money inside the quarter. Limit: renewals in the quarter
               that are not at risk and where a longer plan brings in more.

Averages use the branch's payments of the last 12 months. A branch with none
borrows the whole gym's average, and a new gym uses the price list.

Step 3 - close the gap
----------------------
gap = goal - forecast. The mix says what share of the gap each lever should
bring in. A lever that hits its limit passes the rest on to the others, in the
same proportions. If every lever is full, the plan says how much is still short.

Step 4 - the API
----------------
PUT /targets        the admin saves a branch's goal for the next calendar quarter
GET /targets/plan   the gap and the plan; add a mix to try another one.
                    No goal yet: only the forecast, and the goal and gap are empty
"""

import math

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.auth import allowed_branch_id, get_current_user, require_admin
from app.connection.database import get_session
from app.helpers.dates import add_months
from app.helpers.models import Branch, Member, Payment, Plan, PTPackage, RevenueTarget, User
from app.management.dashboard import get_today
from app.ml.forecast import load_forecast, next_quarter

AT_RISK = ("medium", "high")

# The starting mix: the % of the gap each lever should close. The admin can change it.
DEFAULT_MIX = {"renewals": 40, "new_members": 30, "pt": 15, "upgrades": 15}


@dataclass
class Lever:
    """One way to earn more: what one is worth in rupees, and how many are possible."""

    value: float
    limit: int | None  # None = no limit


@dataclass
class Levers:
    renewals: Lever
    new_members: Lever
    pt: Lever
    upgrades: Lever
    at_risk_renewals: int   # medium and high risk renewals in the quarter: the people to call
    unscored_renewals: int  # renewals in the quarter with no churn score yet (model not trained)


def average(amounts: Iterable) -> float:
    amounts = [float(a) for a in amounts]
    return round(sum(amounts) / len(amounts), 0) if amounts else 0.0


def average_payments(session: Session, branch_id: int, today: date) -> dict[str, float]:
    """The average first membership payment, renewal payment and PT payment of the last 12 months."""
    since = add_months(today, -12)
    rows = session.execute(
        select(Payment.member_id, Payment.branch_id, Payment.kind, Payment.amount, Payment.paid_on)
        .where(Payment.paid_on <= today)
        .order_by(Payment.paid_on, Payment.id)
    ).all()
    found = []  # (branch, first / renewal / pt, amount)
    seen = set()
    for member_id, branch, kind, amount, paid_on in rows:
        if kind == "membership":
            # Looks at all payments, so an old member's payment this year is not mistaken for a first one.
            kind = "renewal" if member_id in seen else "first"
            seen.add(member_id)
        if paid_on >= since:
            found.append((branch, kind, amount))

    plan_price = average(session.scalars(select(Plan.price).where(Plan.is_active)))
    pt_price = average(session.scalars(select(PTPackage.price).where(PTPackage.is_active)))
    list_price = {"first": plan_price, "renewal": plan_price, "pt": pt_price}
    return {
        kind: average(a for b, k, a in found if k == kind and b == branch_id)
        or average(a for _, k, a in found if k == kind)
        or price
        for kind, price in list_price.items()
    }


def upgrade_extra(plan: Plan, plans: list[Plan], pays_on: date, quarter_end: date) -> float:
    """Extra rupees inside the quarter if a member renewing on `pays_on` takes the next longer plan.

    A Monthly member renewing on 5 January would pay 3 times by the end of March
    (3 x 2,000), so moving them to Quarterly (5,500) brings in LESS that quarter.
    """
    longer = [p for p in plans if p.duration_months > plan.duration_months]
    if not longer:
        return 0.0
    payments = 1
    while add_months(pays_on, payments * plan.duration_months) <= quarter_end:
        payments += 1
    return float(min(longer, key=lambda p: p.duration_months).price - payments * plan.price)


def lever_values(session: Session, branch_id: int, quarter_start: date, today: date) -> Levers:
    """What one of each lever is worth for this branch, and how many there can be in the quarter."""
    quarter_end = add_months(quarter_start, 3) - timedelta(days=1)
    worth = average_payments(session, branch_id, today)
    active = session.scalars(
        select(Member).where(Member.branch_id == branch_id, Member.expiry_date >= today)
    ).all()
    # A renewal is paid the day after the plan ends, and that day must fall in the quarter.
    renewing = [m for m in active if quarter_start <= m.expiry_date + timedelta(days=1) <= quarter_end]
    at_risk = [m for m in renewing if m.churn_risk in AT_RISK]

    all_plans = {plan.id: plan for plan in session.scalars(select(Plan))}
    on_sale = [plan for plan in all_plans.values() if plan.is_active]
    extras = [
        upgrade_extra(all_plans[m.plan_id], on_sale, m.expiry_date + timedelta(days=1), quarter_end)
        for m in renewing
        if m.churn_risk not in AT_RISK and m.plan_id is not None
    ]
    extras = [extra for extra in extras if extra > 0]

    return Levers(
        renewals=Lever(worth["renewal"], round(sum(m.churn_score or 0 for m in at_risk))),
        new_members=Lever(worth["first"], None),
        pt=Lever(worth["pt"], sum(not m.has_pt for m in active)),
        upgrades=Lever(average(extras), len(extras)),
        at_risk_renewals=len(at_risk),
        unscored_renewals=sum(m.churn_risk is None for m in renewing),
    )


# --- Step 3: close the gap --------------------------------------------------------


@dataclass
class Action:
    """One line of the plan, e.g. save 12 renewals, worth 6,000 each = 72,000."""

    lever: str
    count: int
    value: float
    limit: int | None
    brings: float


@dataclass
class GapPlan:
    target: float
    forecast: float
    gap: float  # 0 when the forecast already reaches the goal
    on_track: bool
    actions: list[Action]
    brings: float  # all the actions together
    still_short: float  # what is left of the gap when every lever in the mix is full


def split_gap(gap: float, levers: dict[str, Lever], mix: dict[str, float]) -> dict[str, float]:
    """How many rupees each lever should bring in, never more than its limit allows."""
    amounts = dict.fromkeys(levers, 0.0)
    can_add = {name for name, lever in levers.items() if mix.get(name, 0) > 0 and lever.value > 0}
    left = gap
    while can_add:
        shares = sum(mix[name] for name in can_add)
        wanted = {name: left * mix[name] / shares for name in can_add}
        most = {name: math.inf if levers[name].limit is None else levers[name].limit * levers[name].value
                for name in can_add}
        full = {name for name in can_add if wanted[name] > most[name]}
        if not full:
            amounts.update(wanted)
            break
        for name in full:
            amounts[name] = most[name]
            left -= most[name]
        can_add -= full  # the others share what is left, in the next round
    return amounts


def close_gap(target: float, forecast: float, levers: Levers, mix: dict[str, float] | None = None) -> GapPlan:
    """The plan to reach the goal: how many of each lever, following the mix."""
    mix = DEFAULT_MIX if mix is None else mix
    if set(mix) - set(DEFAULT_MIX) or any(share < 0 for share in mix.values()) or sum(mix.values()) <= 0:
        raise ValueError(f"The mix needs shares of 0 or more, not all 0, for: {', '.join(DEFAULT_MIX)}")
    by_name = {name: getattr(levers, name) for name in DEFAULT_MIX}
    gap = max(0.0, float(target) - float(forecast))
    amounts = split_gap(gap, by_name, mix)
    # Nobody can sign up half a member, so round up (the tiny number absorbs float noise) ...
    counts = {name: math.ceil(amounts[name] / lever.value - 1e-9) if lever.value else 0
              for name, lever in by_name.items()}
    # ... then drop any that rounding up made unnecessary, the most valuable first.
    brings = sum(counts[name] * lever.value for name, lever in by_name.items())
    for name, lever in sorted(by_name.items(), key=lambda item: -item[1].value):
        while counts[name] and brings - lever.value >= gap:
            counts[name] -= 1
            brings -= lever.value
    return GapPlan(
        target=float(target),
        forecast=float(forecast),
        gap=gap,
        on_track=gap == 0,
        actions=[Action(name, counts[name], lever.value, lever.limit, counts[name] * lever.value)
                 for name, lever in by_name.items()],
        brings=brings,
        still_short=max(0.0, gap - brings),
    )


# --- Step 4: the API ----------------------------------------------------------------

router = APIRouter(prefix="/targets", tags=["targets"])


class TargetIn(BaseModel):
    branch_id: int
    target_amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2, examples=[1400000])


class TargetOut(BaseModel):
    branch_id: int
    quarter_start: date  # e.g. 2027-01-01 for Jan-Mar
    target_amount: Decimal


class ActionOut(BaseModel):
    lever: str         # renewals, new_members, pt or upgrades
    count: int         # how many to do
    value: float       # what one is worth, in rupees
    limit: int | None  # the most there can be (None = no limit)
    brings: float      # count x value


class PlanOut(BaseModel):
    branch_id: int
    branch_name: str
    quarter_start: date
    forecast_made_on: date
    target: float | None  # None = no goal set yet; then gap, on_track and still_short are None too
    forecast: float
    forecast_low: float   # the real total should fall between low and high
    forecast_high: float
    gap: float | None     # 0 when on track
    on_track: bool | None
    mix: dict[str, float]
    actions: list[ActionOut]  # empty when there is no goal
    brings: float
    still_short: float | None
    at_risk_renewals: int   # medium and high risk members renewing in the quarter: who to call
    unscored_renewals: int  # more than 0 = train the churn model first (POST /churn/retrain)


def find_target(session: Session, branch_id: int, quarter_start: date) -> RevenueTarget | None:
    return session.scalars(select(RevenueTarget).where(
        RevenueTarget.branch_id == branch_id, RevenueTarget.quarter_start == quarter_start
    )).one_or_none()


@router.put("", response_model=TargetOut)
def save_target(
    body: TargetIn,
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict:
    """Admin only: set a branch's goal for the next calendar quarter. Saving again replaces it."""
    if session.get(Branch, body.branch_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Branch {body.branch_id} not found")
    quarter = next_quarter(today).date()
    target = find_target(session, body.branch_id, quarter)
    if target is None:
        target = RevenueTarget(branch_id=body.branch_id, quarter_start=quarter)
        session.add(target)
    target.target_amount = body.target_amount
    target.created_by = admin.id
    session.commit()
    return {"branch_id": body.branch_id, "quarter_start": quarter, "target_amount": body.target_amount}


def Share(lever: str):
    return Query(None, ge=0, le=100, allow_inf_nan=False, description=f"Share of the gap for {lever}")


@router.get("/plan", response_model=PlanOut)
def target_plan(
    branch_id: int | None = Query(None, description="Admin: required. Managers: always their own branch"),
    renewals: float | None = Share("saved renewals"),
    new_members: float | None = Share("new members"),
    pt: float | None = Share("PT sales"),
    upgrades: float | None = Share("plan upgrades"),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict:
    """Is the goal within reach, and if not, how to close the gap.

    Leave the 4 shares empty for the starting mix (40 / 30 / 15 / 15). If you fill in
    any of them, the empty ones count as 0.

    No goal set yet? Then you still get the forecast, but no gap and no actions.
    """
    branch_id = allowed_branch_id(user, branch_id)
    if branch_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Pick a branch: goals are set per branch")
    given = {"renewals": renewals, "new_members": new_members, "pt": pt, "upgrades": upgrades}
    mix = {name: share or 0 for name, share in given.items()}
    if all(share is None for share in given.values()):
        mix = DEFAULT_MIX
    elif sum(mix.values()) == 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "At least one share must be more than 0")

    branch = session.get(Branch, branch_id)
    if branch is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Branch {branch_id} not found")
    quarter = next_quarter(today)
    saved = load_forecast()
    own = saved["forecasts"].get(str(branch_id)) if saved else None
    if own is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No forecast for this branch yet: the admin can run POST /forecast/refresh")
    expected = own["next_quarter"]
    if expected["start"] != quarter.strftime("%Y-%m"):
        raise HTTPException(status.HTTP_409_CONFLICT, "The forecast is for an older quarter: the admin can run POST /forecast/refresh")

    levers = lever_values(session, branch_id, quarter.date(), today)
    target = find_target(session, branch_id, quarter.date())
    if target is None:
        # Without a goal there is no gap to close, but the forecast is still useful
        plan = {"target": None, "forecast": expected["guess"], "gap": None, "on_track": None,
                "actions": [], "brings": 0, "still_short": None}
    else:
        plan = asdict(close_gap(float(target.target_amount), expected["guess"], levers, mix))
    return {
        "branch_id": branch_id,
        "branch_name": branch.name,
        "quarter_start": quarter.date(),
        "forecast_made_on": saved["made_on"],
        "forecast_low": expected["low"],
        "forecast_high": expected["high"],
        "mix": mix,
        "at_risk_renewals": levers.at_risk_renewals,
        "unscored_renewals": levers.unscored_renewals,
        **plan,
    }
