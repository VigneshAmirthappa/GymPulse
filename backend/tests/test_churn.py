"""Churn risk model (issue #9): the dataset, the model, saving, scoring and the /churn API.

Runs on a small copy of the sample data (the seed), with a fixed "today".
"""

from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth.auth import require_admin
from app.connection.database import get_session
from app.helpers.models import Base, Member, Plan
from app.main import app
from app.management.dashboard import get_today
from app.ml import churn
from app.seed import DEMO_PASSWORD, seed

TODAY = date(2026, 12, 18)
SAMPLES = Path(__file__).parent.parent / "samples"


def make_engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture(scope="module")
def engine():
    engine = make_engine()
    with Session(engine) as session:
        seed(session, today=TODAY, joins_per_month=4)
        session.commit()
    return engine


@pytest.fixture(scope="module")
def dataset(engine):
    with Session(engine) as session:
        return churn.build_dataset(session, TODAY)


@pytest.fixture(scope="module")
def bundle(engine):
    with Session(engine) as session:
        return churn.train_final(session, TODAY)


# --- Step 2: the dataset ------------------------------------------------------------


def test_dataset_has_both_answers_and_all_clues(dataset):
    assert len(dataset) > 300
    assert set(dataset[churn.LABEL]) == {0, 1}
    assert list(dataset.columns) == ["member_id", "period_end", *churn.FEATURES, churn.LABEL]
    assert dataset[churn.FEATURES].notna().all().all()


def test_recent_moments_are_skipped(dataset):
    """A plan that ended in the last 30 days may still be renewed late: answer not known yet."""
    newest = dataset["period_end"].max()
    assert newest + timedelta(days=churn.GRACE_DAYS) < TODAY


def test_label_is_left_only_at_the_last_plan(engine, dataset):
    """'left' = 1 exactly when no later membership payment exists."""
    with Session(engine) as session:
        members, plan_months = churn.load_members(session)
    last_end = {m.id: churn.membership_periods(m, plan_months)[-1].end for m in members if m.payments}
    expected = [int(row.period_end == last_end[row.member_id]) for row in dataset.itertuples()]
    assert list(dataset[churn.LABEL]) == expected


def test_clues_use_no_future_facts(engine):
    """Data leakage check: the clues at a moment are the same whether or not
    the later payments exist. Later facts must not change the answer sheet."""
    with Session(engine) as session:
        members, plan_months = churn.load_members(session)
        checked = 0
        for member in members:
            periods = churn.membership_periods(member, plan_months)
            if len(periods) < 3:
                continue
            pt_dates = sorted(p.paid_on for p in member.payments if p.kind == "pt")
            with_future = churn.clues(member, periods, 1, pt_dates)
            cut = periods[1].end
            without_future = churn.clues(member, periods[:2], 1, [d for d in pt_dates if d <= cut])
            assert with_future == without_future
            checked += 1
    assert checked > 20


# --- Steps 3 to 5: test, labels ---------------------------------------------------


def test_time_split_keeps_the_newest_months_for_the_test(dataset):
    learn, test = churn.split_by_time(dataset, TODAY)
    assert len(learn) + len(test) == len(dataset)
    assert learn["period_end"].max() < test["period_end"].min()


def test_model_beats_a_coin_toss(dataset):
    report = churn.train_and_test(dataset, TODAY)
    assert report["test_auc"] > 0.55
    assert set(report["clue_weights"]) == set(churn.FEATURES)


@pytest.mark.parametrize(
    "score, label",
    [(0.0, "low"), (0.349, "low"), (0.35, "medium"), (0.449, "medium"), (0.45, "high"), (1.0, "high")],
)
def test_risk_label_cut_offs(score, label):
    assert churn.risk_label(score) == label


def test_high_label_finds_more_leavers_than_average(bundle, dataset):
    bands = {band["label"]: band for band in bundle["bands"]}
    assert sum(band["moments"] for band in bands.values()) == len(dataset)
    average_left = 100 * dataset[churn.LABEL].mean()
    assert bands["high"]["left_pct"] > average_left > bands["low"]["left_pct"]


def test_too_little_history_is_refused():
    with Session(make_engine()) as session:
        with pytest.raises(churn.NotEnoughHistory):
            churn.train_final(session, TODAY)


# --- Step 6: save and score ---------------------------------------------------------


def test_save_and_load_give_the_same_model(bundle, dataset):
    assert churn.load_model() is None  # nothing trained yet
    churn.save_model(bundle)
    loaded = churn.load_model()
    rows = dataset[churn.FEATURES]
    assert (loaded["model"].predict_proba(rows) == bundle["model"].predict_proba(rows)).all()
    assert loaded["test_auc"] == bundle["test_auc"]


def test_scoring_labels_active_members_and_clears_those_who_left(engine, bundle):
    with Session(engine) as session:
        counts = churn.score_members(session, bundle, TODAY)
        members = session.scalars(select(Member)).all()
        active = [m for m in members if m.expiry_date >= TODAY]
        gone = [m for m in members if m.expiry_date < TODAY]
        assert sum(counts.values()) == len(active)
        assert all(0 <= m.churn_score <= 1 and m.churn_risk == churn.risk_label(m.churn_score) for m in active)
        assert all(m.churn_score is None and m.churn_risk is None for m in gone)
        assert counts["high"] > 0
        session.rollback()  # leave the shared data unscored


def test_member_without_payments_is_scored_from_join_and_expiry(engine):
    """Imported members have no payments yet: their join -> expiry counts as their first plan."""
    with Session(engine) as session:
        quarterly = session.scalar(select(Plan).where(Plan.duration_months == 3))
        member = Member(
            branch_id=1, full_name="New Person", join_date=TODAY, expiry_date=TODAY + timedelta(days=89),
            plan_id=quarterly.id,
        )
        session.add(member)
        session.flush()
        clues = churn.current_clues(member, {quarterly.id: 3})
        session.rollback()
    assert clues["plan_months"] == 3
    assert clues["renewals_so_far"] == 0
    assert clues["pt_buys_so_far"] == 0


# --- The API ------------------------------------------------------------------------


@pytest.fixture()
def api_engine():
    """A fresh copy of the data for each API test, as they change it."""
    engine = make_engine()
    with Session(engine) as session:
        seed(session, today=TODAY, joins_per_month=4)
        session.commit()
    return engine


@pytest.fixture()
def client(api_engine):
    def test_session():
        with Session(api_engine) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[get_today] = lambda: TODAY
    yield TestClient(app)
    app.dependency_overrides.clear()


def login(client, email):
    response = client.post("/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def admin(client):
    return login(client, "admin@gympulse.example")


@pytest.fixture()
def manager(client):
    return login(client, "manager.annanagar@gympulse.example")


def test_only_the_admin_can_retrain(client, manager):
    assert client.post("/churn/retrain").status_code == 401
    assert client.post("/churn/retrain", headers=manager).status_code == 403


def test_retrain_saves_the_model_and_scores_everyone(client, admin, api_engine):
    assert client.get("/churn/model", headers=admin).status_code == 404
    response = client.post("/churn/retrain", headers=admin)
    assert response.status_code == 200
    body = response.json()
    assert body["test_auc"] > 0.55
    assert [band["label"] for band in body["bands"]] == ["low", "medium", "high"]
    with Session(api_engine) as session:
        active = session.scalar(select(func.count()).select_from(Member).where(Member.expiry_date >= TODAY))
        high = session.scalar(select(func.count()).select_from(Member).where(Member.churn_risk == "high"))
    assert sum(body["scored"].values()) == active
    assert body["scored"]["high"] == high > 0

    saved = client.get("/churn/model", headers=admin).json()
    assert saved["test_auc"] == body["test_auc"]


def test_retrain_with_no_history_gives_409(client):
    def empty_session():
        with Session(make_engine()) as session:
            yield session

    # An empty database (so there is no admin to log in as: let the admin check pass).
    app.dependency_overrides[get_session] = empty_session
    app.dependency_overrides[require_admin] = lambda: None
    assert client.post("/churn/retrain").status_code == 409


def test_dashboard_and_members_show_the_risk(client, admin, manager):
    assert client.get("/dashboard/kpis", headers=admin).json()["high_risk_members"] == 0
    scored = client.post("/churn/retrain", headers=admin).json()["scored"]
    assert client.get("/dashboard/kpis", headers=admin).json()["high_risk_members"] == scored["high"]

    high = client.get("/members?risk=high&limit=500", headers=admin).json()
    assert len(high) == scored["high"]
    assert all(m["churn_risk"] == "high" and m["churn_score"] >= churn.HIGH_FROM for m in high)

    own_branch = client.get("/members?risk=high&limit=500", headers=manager).json()
    assert all(m["branch_id"] == 1 for m in own_branch)
    assert client.get("/members?risk=unknown", headers=admin).status_code == 422


def test_imported_members_are_scored_once_a_model_exists(client, admin, api_engine):
    sample = (SAMPLES / "members.xlsx").read_bytes()

    def save_import(branch_id):
        return client.post(
            "/members/import", headers=admin, files={"file": ("members.xlsx", sample)},
            data={"branch_id": str(branch_id)},
        ).json()

    assert save_import(2)["scored_count"] == 0  # no model yet: saved, not scored
    client.post("/churn/retrain", headers=admin)
    body = save_import(3)
    with Session(api_engine) as session:
        new = session.scalars(select(Member).where(Member.branch_id == 3).order_by(Member.id.desc())).all()
        new = new[: body["saved_count"]]
    active = [m for m in new if m.expiry_date >= TODAY]
    assert body["saved_count"] == 6
    assert body["scored_count"] == len(active)
    assert all(m.churn_risk in {"low", "medium", "high"} for m in active)
