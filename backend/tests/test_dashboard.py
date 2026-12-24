"""Dashboard KPIs (issue #8): the numbers must match the seed data.

Each test works the answer out by hand in Python, from every member and
payment the seed made, and checks the API gives exactly the same number.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.connection.database import get_session
from app.helpers.models import Base, Member, Payment
from app.main import app
from app.management.dashboard import get_today
from app.seed import DEMO_PASSWORD, seed

TODAY = date(2026, 12, 18)  # fixed, so the numbers never change
ANNA_NAGAR, TAMBARAM = 1, 5  # branch ids made by the seed


@pytest.fixture(scope="module")
def engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session, today=TODAY, joins_per_month=4)
        session.commit()
    return engine


@pytest.fixture(scope="module")
def client(engine):
    def test_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[get_today] = lambda: TODAY
    yield TestClient(app)
    app.dependency_overrides.clear()


def headers_for(client, email):
    response = client.post("/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module")
def admin(client):
    return headers_for(client, "admin@gympulse.example")


@pytest.fixture(scope="module")
def manager(client):
    return headers_for(client, "manager.annanagar@gympulse.example")


def expected(engine, branch_id=None):
    """Work out the 4 numbers by hand, the slow and obvious way."""
    with Session(engine) as session:
        members = session.scalars(select(Member)).all()
        payments = session.scalars(select(Payment)).all()
    if branch_id is not None:
        members = [m for m in members if m.branch_id == branch_id]
        payments = [p for p in payments if p.branch_id == branch_id]

    active = [m for m in members if m.expiry_date >= TODAY]
    first_of_month = TODAY.replace(day=1)
    return {
        "active_members": len(active),
        "revenue_this_month": sum(
            (p.amount for p in payments if first_of_month <= p.paid_on <= TODAY), Decimal(0)
        ),
        "expiring_in_7_days": len(
            [m for m in active if m.expiry_date <= TODAY + timedelta(days=7)]
        ),
        "high_risk_members": len([m for m in active if m.churn_risk == "high"]),
    }


def numbers(body):
    return {
        "active_members": body["active_members"],
        "revenue_this_month": Decimal(body["revenue_this_month"]),
        "expiring_in_7_days": body["expiring_in_7_days"],
        "high_risk_members": body["high_risk_members"],
    }


def test_admin_sees_all_branches(client, admin, engine):
    body = client.get("/dashboard/kpis", headers=admin).json()

    assert body["branch_id"] is None
    assert body["today"] == "2026-12-18"
    assert numbers(body) == expected(engine)
    # The seed data is big enough that the cards are not all zero.
    assert body["active_members"] > 0
    assert Decimal(body["revenue_this_month"]) > 0
    assert body["expiring_in_7_days"] > 0


def test_admin_picks_one_branch(client, admin, engine):
    body = client.get(f"/dashboard/kpis?branch_id={TAMBARAM}", headers=admin).json()

    assert body["branch_id"] == TAMBARAM
    assert numbers(body) == expected(engine, TAMBARAM)


def test_branches_add_up_to_the_total(client, admin):
    total = client.get("/dashboard/kpis", headers=admin).json()
    per_branch = [
        client.get(f"/dashboard/kpis?branch_id={b}", headers=admin).json() for b in range(1, 6)
    ]

    assert sum(b["active_members"] for b in per_branch) == total["active_members"]
    assert sum(Decimal(b["revenue_this_month"]) for b in per_branch) == Decimal(
        total["revenue_this_month"]
    )


def test_manager_gets_their_own_branch(client, manager, engine):
    body = client.get("/dashboard/kpis", headers=manager).json()

    assert body["branch_id"] == ANNA_NAGAR
    assert numbers(body) == expected(engine, ANNA_NAGAR)


def test_manager_asking_for_another_branch_gets_403(client, manager):
    response = client.get(f"/dashboard/kpis?branch_id={TAMBARAM}", headers=manager)

    assert response.status_code == 403


def test_dashboard_needs_a_login(client):
    assert client.get("/dashboard/kpis").status_code == 401


def test_revenue_has_two_decimals(client, admin):
    revenue = client.get("/dashboard/kpis", headers=admin).json()["revenue_this_month"]

    rupees, paise = revenue.split(".")  # e.g. "245500.00"
    assert rupees.isdigit() and len(paise) == 2


def test_high_risk_is_0_until_the_churn_model_runs(client, admin):
    assert client.get("/dashboard/kpis", headers=admin).json()["high_risk_members"] == 0


def test_high_risk_counts_active_members_marked_high(client, admin, engine):
    # Pretend the churn model (M3) has run: mark 3 active members and 1 who left as "high".
    with Session(engine) as session:
        active = session.scalars(select(Member).where(Member.expiry_date >= TODAY).limit(3)).all()
        left = session.scalars(select(Member).where(Member.expiry_date < TODAY).limit(1)).all()
        for m in active + left:
            m.churn_risk = "high"
        session.commit()

    body = client.get("/dashboard/kpis", headers=admin).json()

    assert body["high_risk_members"] == 3  # the member who already left doesn't count
    assert numbers(body) == expected(engine)
