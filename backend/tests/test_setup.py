"""Setup API for branches, plans and PT packages (issue #6).

Runs against a throwaway SQLite database filled by the seed, so it needs no
Docker and no Postgres. Tests that add things use their own names, so they
don't get in each other's way.
"""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.connection.database import get_session
from app.helpers.models import Base
from app.main import app
from app.seed import DEMO_PASSWORD, seed


@pytest.fixture(scope="module")
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session, today=date(2026, 12, 18), joins_per_month=1)
        session.commit()

    def test_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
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


# --- Who may do what --------------------------------------------------------


@pytest.mark.parametrize("path", ["/branches", "/plans", "/pt-packages"])
def test_reading_needs_a_login(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", ["/branches", "/plans", "/pt-packages"])
def test_managers_can_read_the_lists(client, manager, path):
    response = client.get(path, headers=manager)

    assert response.status_code == 200
    assert response.json()  # the seed filled all three


@pytest.mark.parametrize(
    "method, path, body",
    [
        ("post", "/branches", {"name": "Porur"}),
        ("patch", "/branches/1", {"city": "Madras"}),
        ("delete", "/branches/1", None),
        ("post", "/plans", {"name": "Weekly", "duration_months": 1, "price": 600}),
        ("patch", "/plans/1", {"price": 1}),
        ("delete", "/plans/1", None),
        ("post", "/pt-packages", {"name": "PT 6", "sessions": 6, "price": 5000}),
        ("patch", "/pt-packages/1", {"price": 1}),
        ("delete", "/pt-packages/1", None),
    ],
)
def test_managers_cannot_change_anything(client, manager, method, path, body):
    """The issue's "done when": a manager calling the setup APIs gets 403."""
    kwargs = {"headers": manager} if body is None else {"headers": manager, "json": body}

    response = getattr(client, method)(path, **kwargs)

    assert response.status_code == 403


# --- Plans ------------------------------------------------------------------


def test_admin_creates_changes_and_switches_off_a_plan(client, admin):
    created = client.post(
        "/plans",
        headers=admin,
        json={"name": "  Two-monthly ", "duration_months": 2, "price": 3800, "freeze_days": 3},
    )
    assert created.status_code == 201
    plan = created.json()
    assert plan["name"] == "Two-monthly"  # spaces trimmed
    assert plan["is_active"] is True

    changed = client.patch(f"/plans/{plan['id']}", headers=admin, json={"price": 3600})
    assert changed.status_code == 200
    assert float(changed.json()["price"]) == 3600
    assert changed.json()["duration_months"] == 2  # fields not sent stay the same

    assert client.delete(f"/plans/{plan['id']}", headers=admin).status_code == 204
    on_sale = [p["id"] for p in client.get("/plans", headers=admin).json()]
    everything = client.get("/plans?include_inactive=true", headers=admin).json()
    assert plan["id"] not in on_sale  # off sale...
    assert any(p["id"] == plan["id"] and not p["is_active"] for p in everything)  # ...but kept

    back_on = client.patch(f"/plans/{plan['id']}", headers=admin, json={"is_active": True})
    assert back_on.json()["is_active"] is True


def test_duplicate_plan_name_is_refused(client, admin):
    response = client.post(
        "/plans", headers=admin, json={"name": "monthly", "duration_months": 1, "price": 1}
    )

    assert response.status_code == 409  # "Monthly" exists already (case doesn't matter)


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Bad", "duration_months": 0, "price": 100},  # months must be > 0
        {"name": "Bad", "duration_months": 1, "price": -5},  # price can't be negative
        {"name": "Bad", "duration_months": 1, "price": 100, "freeze_days": -1},
        {"name": "   ", "duration_months": 1, "price": 100},  # empty name
        {"duration_months": 1, "price": 100},  # name missing
    ],
)
def test_bad_plan_values_are_refused(client, admin, body):
    assert client.post("/plans", headers=admin, json=body).status_code == 422


def test_plan_fields_cannot_be_emptied(client, admin):
    assert client.patch("/plans/1", headers=admin, json={"price": None}).status_code == 422


def test_unknown_plan_gives_404(client, admin):
    assert client.patch("/plans/9999", headers=admin, json={"price": 1}).status_code == 404
    assert client.delete("/plans/9999", headers=admin).status_code == 404


# --- PT packages ------------------------------------------------------------


def test_admin_creates_changes_and_switches_off_a_pt_package(client, admin):
    created = client.post(
        "/pt-packages", headers=admin, json={"name": "PT 36 sessions", "sessions": 36, "price": 22000}
    )
    assert created.status_code == 201
    package = created.json()

    changed = client.patch(f"/pt-packages/{package['id']}", headers=admin, json={"sessions": 40})
    assert changed.json()["sessions"] == 40

    assert client.delete(f"/pt-packages/{package['id']}", headers=admin).status_code == 204
    on_sale = [p["id"] for p in client.get("/pt-packages", headers=admin).json()]
    assert package["id"] not in on_sale


def test_bad_pt_package_values_are_refused(client, admin):
    body = {"name": "PT zero", "sessions": 0, "price": 100}
    assert client.post("/pt-packages", headers=admin, json=body).status_code == 422


def test_duplicate_pt_package_name_is_refused(client, admin):
    body = {"name": "PT 12 sessions", "sessions": 12, "price": 1}
    assert client.post("/pt-packages", headers=admin, json=body).status_code == 409


# --- Branches ---------------------------------------------------------------


def test_admin_adds_renames_and_deletes_an_empty_branch(client, admin):
    created = client.post("/branches", headers=admin, json={"name": "Porur", "city": "Chennai"})
    assert created.status_code == 201
    branch = created.json()

    renamed = client.patch(f"/branches/{branch['id']}", headers=admin, json={"name": "Porur East"})
    assert renamed.json()["name"] == "Porur East"
    assert renamed.json()["city"] == "Chennai"

    no_city = client.patch(f"/branches/{branch['id']}", headers=admin, json={"city": None})
    assert no_city.json()["city"] is None  # city is allowed to be empty

    assert client.delete(f"/branches/{branch['id']}", headers=admin).status_code == 204
    names = [b["name"] for b in client.get("/branches", headers=admin).json()]
    assert "Porur East" not in names


def test_branch_in_use_cannot_be_deleted(client, admin):
    response = client.delete("/branches/1", headers=admin)  # Anna Nagar: users + members

    assert response.status_code == 409
    assert "can only be deleted when empty" in response.json()["detail"]


def test_duplicate_branch_name_is_refused(client, admin):
    assert client.post("/branches", headers=admin, json={"name": "adyar"}).status_code == 409


def test_at_most_20_branches(client, admin):
    existing = len(client.get("/branches", headers=admin).json())
    added = []
    for n in range(20 - existing):
        response = client.post("/branches", headers=admin, json={"name": f"Extra {n}"})
        assert response.status_code == 201
        added.append(response.json()["id"])

    response = client.post("/branches", headers=admin, json={"name": "One too many"})
    assert response.status_code == 409
    assert "at most 20" in response.json()["detail"]

    for branch_id in added:  # tidy up, so other tests see the normal 5
        client.delete(f"/branches/{branch_id}", headers=admin)
