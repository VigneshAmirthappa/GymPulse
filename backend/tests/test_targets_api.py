"""The /targets API (issue #11, step 4): save a goal, read the plan, and who may do what."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.connection.database import get_session
from app.helpers.models import Base, RevenueTarget
from app.main import app
from app.management.dashboard import get_today
from app.ml import churn, forecast
from app.seed import DEMO_PASSWORD, seed

TODAY = date(2026, 12, 18)
ANNA_NAGAR, T_NAGAR = 1, 2


@pytest.fixture(scope="module")
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session, today=TODAY, joins_per_month=4)
        churn.score_members(session, churn.train_final(session, TODAY), TODAY)
        session.commit()
    return engine


@pytest.fixture(scope="module")
def made(engine):
    with Session(engine) as session:
        return forecast.make_forecast(session, TODAY)


@pytest.fixture()
def client(engine):
    def test_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[get_today] = lambda: TODAY
    yield TestClient(app)
    app.dependency_overrides.clear()
    with Session(engine) as session:
        session.execute(delete(RevenueTarget))
        session.commit()


def login(client, email):
    response = client.post("/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def admin(client):
    return login(client, "admin@gympulse.example")


@pytest.fixture()
def manager(client):
    return login(client, "manager.annanagar@gympulse.example")


def set_goal(client, headers, amount, branch_id=ANNA_NAGAR):
    return client.put("/targets", headers=headers, json={"branch_id": branch_id, "target_amount": amount})


def test_only_the_admin_can_set_a_goal(client, admin, manager):
    assert client.put("/targets", json={"branch_id": 1, "target_amount": 5}).status_code == 401
    assert set_goal(client, manager, 1_000_000).status_code == 403
    response = set_goal(client, admin, 1_000_000)
    assert response.status_code == 200
    assert response.json() == {"branch_id": 1, "quarter_start": "2027-01-01", "target_amount": "1000000"}


def test_saving_again_replaces_the_goal(client, admin, engine):
    set_goal(client, admin, 1_000_000)
    set_goal(client, admin, 1_200_000)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(RevenueTarget)) == 1
        assert session.scalar(select(RevenueTarget.target_amount)) == 1_200_000


@pytest.mark.parametrize("amount, branch_id, code", [(0, 1, 422), (-5, 1, 422), (10**9, 1, 422), (1000, 99, 404)])
def test_bad_goals_are_refused(client, admin, amount, branch_id, code):
    assert set_goal(client, admin, amount, branch_id).status_code == code


def test_plan_closes_the_gap(client, admin, manager, made):
    forecast.save_forecast(made)
    expected = made["forecasts"]["1"]["next_quarter"]
    set_goal(client, admin, expected["guess"] + 60_000)
    plan = client.get("/targets/plan?branch_id=1", headers=admin).json()
    assert (plan["branch_name"], plan["quarter_start"]) == ("Anna Nagar", "2027-01-01")
    assert (plan["forecast"], plan["forecast_low"], plan["gap"]) == (expected["guess"], expected["low"], 60_000)
    assert not plan["on_track"]
    assert plan["mix"] == {"renewals": 40, "new_members": 30, "pt": 15, "upgrades": 15}
    assert sum(a["brings"] for a in plan["actions"]) == plan["brings"] >= 60_000
    assert plan["unscored_renewals"] == 0
    # The branch's manager sees the same plan without naming the branch.
    assert client.get("/targets/plan", headers=manager).json() == plan


def test_the_mix_can_be_changed(client, admin, made):
    forecast.save_forecast(made)
    set_goal(client, admin, made["forecasts"]["1"]["next_quarter"]["guess"] + 60_000)
    plan = client.get("/targets/plan?branch_id=1&new_members=100", headers=admin).json()
    assert {a["lever"] for a in plan["actions"] if a["count"]} == {"new_members"}
    assert plan["mix"] == {"renewals": 0, "new_members": 100, "pt": 0, "upgrades": 0}


def test_goal_below_the_forecast_is_on_track(client, admin, made):
    forecast.save_forecast(made)
    set_goal(client, admin, 1000)
    plan = client.get("/targets/plan?branch_id=1", headers=admin).json()
    assert plan["on_track"] and plan["gap"] == 0 and not any(a["count"] for a in plan["actions"])


@pytest.mark.parametrize("query", ["", "?branch_id=1&renewals=0", "?branch_id=1&pt=-1", "?branch_id=1&pt=nan"])
def test_requests_that_make_no_sense_give_422(client, admin, query):
    assert client.get(f"/targets/plan{query}", headers=admin).status_code == 422


def test_who_can_see_a_plan(client, manager):
    assert client.get("/targets/plan?branch_id=1").status_code == 401
    assert client.get(f"/targets/plan?branch_id={T_NAGAR}", headers=manager).status_code == 403


def test_without_a_goal_you_still_get_the_forecast(client, admin, made):
    forecast.save_forecast(made)
    response = client.get("/targets/plan?branch_id=1", headers=admin)
    assert response.status_code == 200
    plan = response.json()
    assert plan["forecast"] == made["forecasts"]["1"]["next_quarter"]["guess"]
    assert plan["target"] is plan["gap"] is plan["on_track"] is plan["still_short"] is None
    assert (plan["actions"], plan["brings"]) == ([], 0)


def test_missing_branch_or_forecast_gives_404(client, admin):
    def ask(branch_id=1):
        response = client.get(f"/targets/plan?branch_id={branch_id}", headers=admin)
        return response.status_code, response.json()["detail"]

    assert ask(99) == (404, "Branch 99 not found")
    assert ask()[0] == 404 and "/forecast/refresh" in ask()[1]  # no goal either: the forecast comes first
    set_goal(client, admin, 1_000_000)
    assert ask()[0] == 404 and "/forecast/refresh" in ask()[1]


def test_forecast_for_an_older_quarter_gives_409(client, admin, made):
    forecast.save_forecast(made)
    app.dependency_overrides[get_today] = lambda: date(2027, 1, 5)  # now planning Apr-Jun
    set_goal(client, admin, 1_000_000)
    assert client.get("/targets/plan?branch_id=1", headers=admin).status_code == 409


def test_forecast_file_from_before_the_quarter_total_needs_a_refresh(client, admin, made):
    old = json.loads(json.dumps(made))
    for own in old["forecasts"].values():
        del own["next_quarter"]
    forecast.save_forecast(old, settings.forecast_path)
    assert client.get("/forecast/revenue", headers=admin).status_code == 404
