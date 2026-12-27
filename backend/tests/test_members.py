"""The member list filters: each table must show the same members its dashboard card counts."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth.auth import get_current_user
from app.connection.database import get_session
from app.helpers.models import Base, Branch, Member, User
from app.main import app
from app.management.dashboard import get_today

TODAY = date(2026, 12, 18)  # fixed, so the results never change

# name, branch, days until the membership ends, churn score, churn risk
MEMBERS = [
    ("Ends in 7 days", 1, 7, 0.9, "high"),
    ("Ends today", 1, 0, None, None),
    ("Ended yesterday", 1, -1, 0.95, "high"),
    ("Ends in 8 days", 1, 8, 0.8, "high"),
    ("Other branch", 2, 3, 0.85, "high"),
]


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([Branch(id=1, name="Anna Nagar"), Branch(id=2, name="Tambaram")])
        for name, branch, days, score, risk in MEMBERS:
            session.add(Member(
                full_name=name, branch_id=branch, join_date=date(2026, 1, 1),
                expiry_date=TODAY + timedelta(days=days), churn_score=score, churn_risk=risk,
            ))
            session.flush()  # saves one by one, so the ids follow the list above
        session.commit()

    def test_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[get_today] = lambda: TODAY
    log_in("admin", None)
    yield TestClient(app)
    app.dependency_overrides.clear()


def log_in(role, branch_id):
    app.dependency_overrides[get_current_user] = lambda: User(id=1, role=role, branch_id=branch_id)


def names(client, address):
    response = client.get(address)
    assert response.status_code == 200, response.text
    return [member["full_name"] for member in response.json()]


def test_without_filters_everyone_is_listed_by_id(client):
    assert names(client, "/members") == [member[0] for member in MEMBERS]


def test_every_member_comes_with_their_branch_name(client):
    found = {member["full_name"]: member["branch_name"] for member in client.get("/members").json()}

    assert found["Ends today"] == "Anna Nagar"
    assert found["Other branch"] == "Tambaram"


def test_active_only_leaves_out_ended_memberships(client):
    assert "Ended yesterday" not in names(client, "/members?active_only=true")
    assert "Ends today" in names(client, "/members?active_only=true")  # today still counts


def test_expiring_members_soonest_first(client):
    found = names(client, "/members?expiring_in_days=7&sort=expiry_date")

    assert found == ["Ends today", "Other branch", "Ends in 7 days"]
    assert len(found) == client.get("/dashboard/kpis").json()["expiring_in_7_days"]


def test_high_risk_members_most_likely_to_leave_first(client):
    found = names(client, "/members?risk=high&active_only=true&sort=churn_score")

    assert found == ["Ends in 7 days", "Other branch", "Ends in 8 days"]
    assert len(found) == client.get("/dashboard/kpis").json()["high_risk_members"]


def test_members_without_a_score_come_last(client):
    assert names(client, "/members?sort=churn_score")[-1] == "Ends today"


def test_limit_keeps_the_first_ones_after_sorting(client):
    assert names(client, "/members?active_only=true&sort=expiry_date&limit=1") == ["Ends today"]


def test_manager_sees_only_their_own_branch(client):
    log_in("manager", 2)
    assert names(client, "/members?expiring_in_days=7") == ["Other branch"]
    assert client.get("/members?expiring_in_days=7&branch_id=1").status_code == 403


@pytest.mark.parametrize("wrong", ["expiring_in_days=-1", "expiring_in_days=367", "sort=name"])
def test_wrong_values_are_refused(client, wrong):
    assert client.get(f"/members?{wrong}").status_code == 422
