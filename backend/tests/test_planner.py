"""Revenue target planner (issue #11): what each lever is worth, and the plan that closes the gap."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.helpers.models import Base, Branch, Member, Payment, Plan, PTPackage
from app.ml import planner

TODAY = date(2026, 12, 24)
QUARTER = date(2027, 1, 1)
QUARTER_END = date(2027, 3, 31)
MONTHLY, QUARTERLY, ANNUAL = 1, 2, 3
CHANCE = {"low": 0.2, "medium": 0.4, "high": 0.6, None: None}  # of leaving


@pytest.fixture()
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Branch(id=1, name="One", city="Chennai"),
            Branch(id=2, name="Two", city="Chennai"),
            Plan(id=MONTHLY, name="Monthly", duration_months=1, price=Decimal(2000)),
            Plan(id=QUARTERLY, name="Quarterly", duration_months=3, price=Decimal(5500)),
            Plan(id=ANNUAL, name="Annual", duration_months=12, price=Decimal(18000)),
            PTPackage(id=1, name="PT", sessions=12, price=Decimal(9000)),
        ])
        session.flush()
        yield session


def add_member(session, expiry, risk=None, plan=QUARTERLY, branch=1, has_pt=False, paid=()):
    """paid: (kind, amount, day) for each payment."""
    member = Member(branch_id=branch, full_name="A Member", join_date=date(2025, 1, 1), expiry_date=expiry,
                    plan_id=plan, churn_risk=risk, churn_score=CHANCE[risk], has_pt=has_pt)
    for kind, amount, day in paid:
        item = {"pt_package_id": 1} if kind == "pt" else {"plan_id": plan}
        member.payments.append(Payment(branch_id=branch, kind=kind, amount=Decimal(amount), paid_on=day, **item))
    session.add(member)
    session.flush()


def test_values_are_the_branch_averages(session):
    add_member(session, date(2027, 6, 1), paid=[
        ("membership", 2000, date(2026, 3, 1)), ("membership", 5000, date(2026, 6, 1)), ("pt", 9000, date(2026, 6, 2))])
    add_member(session, date(2027, 6, 1), paid=[
        ("membership", 4000, date(2026, 5, 1)), ("membership", 7000, date(2026, 8, 1))])
    add_member(session, date(2027, 6, 1), branch=2, paid=[("membership", 18000, date(2026, 5, 1))])
    levers = planner.lever_values(session, 1, QUARTER, TODAY)
    assert (levers.new_members.value, levers.renewals.value, levers.pt.value) == (3000, 6000, 9000)


def test_payments_older_than_12_months_only_tell_first_from_renewal(session):
    add_member(session, date(2027, 6, 1), paid=[
        ("membership", 2000, date(2025, 6, 1)), ("membership", 5000, date(2026, 6, 1))])
    worth = planner.average_payments(session, 1, TODAY)
    assert worth["renewal"] == 5000
    assert worth["first"] == 8500  # no first payment this year, so the price list: (2000 + 5500 + 18000) / 3


def test_branch_without_payments_borrows_the_gym_average(session):
    add_member(session, date(2027, 6, 1), branch=2, paid=[("membership", 4000, date(2026, 5, 1))])
    assert planner.average_payments(session, 1, TODAY)["first"] == 4000


def test_only_risky_renewals_paid_in_the_quarter_count(session):
    add_member(session, date(2026, 12, 30), "high")   # pays 31 Dec: too early
    add_member(session, date(2026, 12, 31), "high")   # pays 1 Jan: counts
    add_member(session, date(2027, 3, 30), "medium")  # pays 31 Mar: counts
    add_member(session, date(2027, 3, 31), "high")    # pays 1 Apr: too late
    add_member(session, date(2027, 2, 1), "low")      # not at risk
    add_member(session, date(2027, 2, 1), None)       # no score yet
    add_member(session, date(2027, 2, 1), "high", branch=2)
    levers = planner.lever_values(session, 1, QUARTER, TODAY)
    assert levers.at_risk_renewals == 2
    assert levers.renewals.limit == 1  # 0.6 + 0.4: one of the two is expected to leave
    assert levers.unscored_renewals == 1


def test_pt_limit_is_active_members_without_pt(session):
    add_member(session, date(2027, 6, 1))
    add_member(session, date(2027, 6, 1), has_pt=True)
    add_member(session, date(2026, 12, 1))  # already left
    assert planner.lever_values(session, 1, QUARTER, TODAY).pt.limit == 1


@pytest.mark.parametrize("plan, pays_on, extra", [
    (MONTHLY, date(2027, 1, 5), -500),     # 5,500 instead of 3 x 2,000
    (MONTHLY, date(2027, 2, 10), 1500),    # 5,500 instead of 2 x 2,000
    (MONTHLY, date(2027, 3, 10), 3500),    # 5,500 instead of 2,000
    (QUARTERLY, date(2027, 1, 1), 12500),  # 18,000 instead of 5,500
    (ANNUAL, date(2027, 1, 5), 0),         # nothing longer to sell
])
def test_upgrade_counts_only_the_extra_money_in_the_quarter(session, plan, pays_on, extra):
    plans = session.query(Plan).all()
    assert planner.upgrade_extra(session.get(Plan, plan), plans, pays_on, QUARTER_END) == extra


def test_upgrades_skip_risky_members_and_ones_that_lose_money(session):
    add_member(session, date(2027, 2, 1), "low")
    add_member(session, date(2027, 2, 1), "high")               # counted as a renewal to save instead
    add_member(session, date(2027, 1, 4), "low", plan=MONTHLY)  # would bring in 500 less
    add_member(session, date(2027, 2, 1), "low", plan=None)     # plan unknown
    upgrades = planner.lever_values(session, 1, QUARTER, TODAY).upgrades
    assert (upgrades.value, upgrades.limit) == (12500, 1)


# --- Step 3: close the gap ------------------------------------------------------------


def make_levers(renewals=100, pt=100, upgrades=100):
    """Easy numbers: a renewal 5,000, a new member 6,000, PT 10,000, an upgrade 5,000."""
    return planner.Levers(
        renewals=planner.Lever(5000, renewals), new_members=planner.Lever(6000, None),
        pt=planner.Lever(10000, pt), upgrades=planner.Lever(5000, upgrades),
        at_risk_renewals=renewals, unscored_renewals=0)


def counts(plan):
    return {action.lever: action.count for action in plan.actions}


@pytest.mark.parametrize("target", [900_000, 1_000_000])
def test_on_track_needs_no_actions(target):
    plan = planner.close_gap(target, 1_000_000, make_levers())
    assert plan.on_track and plan.gap == 0 and plan.still_short == 0
    assert set(counts(plan).values()) == {0}


def test_default_mix_splits_the_gap_40_30_15_15():
    plan = planner.close_gap(1_200_000, 1_000_000, make_levers())
    # 80,000 / 60,000 / 30,000 / 30,000
    assert counts(plan) == {"renewals": 16, "new_members": 10, "pt": 3, "upgrades": 6}
    assert plan.gap == plan.brings == 200_000 and plan.still_short == 0


def test_a_full_lever_passes_the_rest_to_the_others():
    plan = planner.close_gap(1_140_000, 1_000_000, make_levers(renewals=4))
    # Renewals bring 20,000 (all 4); the other 120,000 is split 30 : 15 : 15.
    assert counts(plan) == {"renewals": 4, "new_members": 10, "pt": 3, "upgrades": 6}
    assert plan.brings == 140_000 and plan.still_short == 0


def test_the_admin_can_change_the_mix():
    plan = planner.close_gap(1_060_000, 1_000_000, make_levers(), {"new_members": 100})
    assert counts(plan) == {"renewals": 0, "new_members": 10, "pt": 0, "upgrades": 0}


def test_when_every_lever_is_full_it_says_what_is_still_short():
    plan = planner.close_gap(1_100_000, 1_000_000, make_levers(renewals=2, pt=1), {"renewals": 50, "pt": 50})
    assert counts(plan) == {"renewals": 2, "new_members": 0, "pt": 1, "upgrades": 0}
    assert (plan.brings, plan.still_short) == (20_000, 80_000)


@pytest.mark.parametrize("gap", [1, 4_999, 12_345, 77_777, 431_000, 3_000_000])
def test_plans_close_the_gap_with_nothing_to_spare(gap):
    levers = make_levers(renewals=7, pt=5, upgrades=3)
    plan = planner.close_gap(1_000_000 + gap, 1_000_000, levers)
    assert plan.still_short == 0 and plan.brings >= gap
    for action in plan.actions:
        assert action.limit is None or action.count <= action.limit
        assert action.count == 0 or plan.brings - action.value < gap  # one fewer would miss the goal


@pytest.mark.parametrize("mix", [{}, {"renewals": 0}, {"renewals": -1, "pt": 5}, {"discounts": 100}])
def test_a_mix_that_makes_no_sense_is_refused(mix):
    with pytest.raises(ValueError):
        planner.close_gap(1_100_000, 1_000_000, make_levers(), mix)
