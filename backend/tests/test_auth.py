"""Login and the branch filter (issue #5).

Runs against a throwaway SQLite database filled by the seed, so it needs no
Docker and no Postgres.
"""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth.auth import create_access_token
from app.connection.database import get_session
from app.helpers.models import Base, Branch, User
from app.main import app
from app.seed import DEMO_PASSWORD, seed

ADMIN = "admin@gympulse.example"
MANAGER = "manager.annanagar@gympulse.example"


@pytest.fixture(scope="module")
def engine():
    # StaticPool + check_same_thread: one in-memory database shared by the
    # test and the app (TestClient runs the app in another thread).
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session, today=date(2026, 12, 18), joins_per_month=1)  # small, so it's quick
        session.commit()
    return engine


@pytest.fixture(scope="module")
def client(engine):
    def test_session():
        with Session(engine) as session:
            yield session

    # Make every endpoint use the test database instead of the real one.
    app.dependency_overrides[get_session] = test_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def login(client, email, password=DEMO_PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def auth_header(client, email):
    token = login(client, email).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def branch_ids(engine):
    with Session(engine) as session:
        return dict(session.execute(select(Branch.name, Branch.id)).all())


# --- Logging in -------------------------------------------------------------


def test_admin_login_returns_token_with_role(client):
    response = login(client, ADMIN)

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["role"] == "admin"
    assert body["branch_id"] is None  # the admin is not tied to one branch
    assert body["access_token"]


def test_manager_login_returns_their_branch(client, engine):
    body = login(client, MANAGER).json()

    assert body["role"] == "manager"
    assert body["branch_id"] == branch_ids(engine)["Anna Nagar"]


def test_email_is_not_case_sensitive(client):
    assert login(client, "Admin@GymPulse.example").status_code == 200


def test_wrong_password_is_refused(client):
    response = login(client, ADMIN, "not-the-password")

    assert response.status_code == 401
    assert response.json()["detail"] == "Wrong email or password"


def test_unknown_email_gets_the_same_message(client):
    response = login(client, "nobody@gympulse.example")

    assert response.status_code == 401
    assert response.json()["detail"] == "Wrong email or password"


# --- Checking the token -----------------------------------------------------


def test_me_needs_a_token(client):
    assert client.get("/auth/me").status_code == 401


def test_fake_token_is_refused(client):
    response = client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})

    assert response.status_code == 401


def test_expired_token_is_refused(client, engine):
    with Session(engine) as session:
        admin = session.scalars(select(User).where(User.email == ADMIN)).one()
        old_token = create_access_token(admin, minutes=-1)  # ran out a minute ago

    response = client.get("/auth/me", headers={"Authorization": f"Bearer {old_token}"})

    assert response.status_code == 401
    assert "expired" in response.json()["detail"]


def test_me_returns_the_logged_in_user(client):
    response = client.get("/auth/me", headers=auth_header(client, MANAGER))

    assert response.status_code == 200
    assert response.json()["email"] == MANAGER
    assert response.json()["role"] == "manager"


# --- The branch filter ------------------------------------------------------


def test_manager_sees_only_their_own_branch(client, engine):
    own = branch_ids(engine)["Anna Nagar"]

    response = client.get("/members?limit=500", headers=auth_header(client, MANAGER))

    assert response.status_code == 200
    members = response.json()
    assert members  # the seed gave this branch some members
    assert {m["branch_id"] for m in members} == {own}


def test_manager_asking_for_another_branch_gets_403(client, engine):
    other = branch_ids(engine)["Tambaram"]

    response = client.get(f"/members?branch_id={other}", headers=auth_header(client, MANAGER))

    assert response.status_code == 403


def test_admin_sees_all_branches_or_picks_one(client, engine):
    headers = auth_header(client, ADMIN)
    tambaram = branch_ids(engine)["Tambaram"]

    everyone = client.get("/members?limit=500", headers=headers).json()
    one_branch = client.get(f"/members?branch_id={tambaram}&limit=500", headers=headers).json()

    assert len({m["branch_id"] for m in everyone}) == 5
    assert one_branch and {m["branch_id"] for m in one_branch} == {tambaram}


def test_members_need_a_login(client):
    assert client.get("/members").status_code == 401
