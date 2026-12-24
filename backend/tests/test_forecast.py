"""Revenue forecast (issue #10): monthly totals, the exams, the scores and the /forecast API.

Runs on a small copy of the sample data (the seed), with a fixed "today".
"""

from datetime import date
from decimal import Decimal

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth.auth import require_admin
from app.connection.database import get_session
from app.helpers.models import Base, Branch, Payment
from app.main import app
from app.management.dashboard import get_today
from app.ml import forecast
from app.seed import DEMO_PASSWORD, seed

TODAY = date(2026, 12, 18)
ANNA_NAGAR, T_NAGAR = 1, 2  # branch ids made by the seed


def make_engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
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
def table(engine):
    with Session(engine) as session:
        return forecast.monthly_revenue(session, TODAY)


@pytest.fixture(scope="module")
def results(table):
    return forecast.backtest(table)


# --- Step 1: monthly totals -----------------------------------------------------


def test_monthly_totals_match_the_payments(engine, table):
    with Session(engine) as session:
        payments = session.scalars(select(Payment)).all()
        names = {b.id: b.name for b in session.scalars(select(Branch))}
    month = pd.Timestamp("2026-03-01")
    expected = sum((p.amount for p in payments
                    if p.branch_id == ANNA_NAGAR and (p.paid_on.year, p.paid_on.month) == (2026, 3)), Decimal(0))
    assert table.at[month, names[ANNA_NAGAR]] == float(expected)
    branches = [c for c in table.columns if c != forecast.ALL_BRANCHES]
    assert (table[branches].sum(axis=1) == table[forecast.ALL_BRANCHES]).all()


def test_only_full_months_are_used(table):
    """Today is 18 Dec, so December is not over: the last month is November."""
    assert table.index[-1] == pd.Timestamp("2026-11-01")
    assert list(table.index) == list(pd.date_range(table.index[0], table.index[-1], freq="MS"))


def test_no_payments_gives_an_empty_table():
    with Session(make_engine()) as session:
        assert forecast.monthly_revenue(session, TODAY).empty


# --- Step 2: the exams and the scores -------------------------------------------


def test_exams_hide_the_newest_months(table):
    (learn1, test1), (learn2, test2) = forecast.exams(table)
    assert len(test1) == len(test2) == forecast.HORIZON
    assert learn1.index[-1] < test1.index[0] and learn2.index[-1] < test2.index[0]
    assert test2.index[-1] == table.index[-1]
    assert test1.index[-1] == learn2.index[-1]


def test_scores_on_a_small_example():
    real, guess = [10, 12, 9], [11, 11, 11]
    assert forecast.mape(real, guess) == 13.5
    assert forecast.mae([1000, 1200, 900], [1100, 1100, 1100]) == 133
    assert forecast.bias(real, guess) == 6.5
    assert forecast.coverage(real, [9, 9, 9], [13, 13, 13]) == 100
    assert forecast.coverage(real, [10, 10, 10], [11, 11, 11]) == round(100 / 3)


def test_mape_skips_months_with_no_money():
    assert forecast.mape([0, 10], [5, 11]) == 10.0


# --- Step 3: the two students ------------------------------------------------------


def test_seasonal_naive_repeats_last_year(table):
    history = table[forecast.ALL_BRANCHES]
    guesses = forecast.seasonal_naive(history)
    for month, row in guesses.iterrows():
        assert row["guess"] == history[month - pd.DateOffset(years=1)]


def test_holt_winters_gives_three_months_with_a_range(table):
    guesses = forecast.holt_winters(table[forecast.ALL_BRANCHES])
    assert list(guesses.index) == list(pd.date_range("2026-12-01", periods=3, freq="MS"))
    assert ((guesses["low"] <= guesses["guess"]) & (guesses["guess"] <= guesses["high"])).all()
    assert (guesses[["guess", "low", "high"]] >= 0).all().all()


# --- Step 4: the winner -------------------------------------------------------------


def test_holt_winters_beats_same_month_last_year(results):
    card = forecast.scorecard(results).set_index("model")
    assert card.loc["Holt-Winters", "gym_mape"] < card.loc["Seasonal naive", "gym_mape"]
    assert card.loc["Seasonal naive", "coverage"] is None or pd.isna(card.loc["Seasonal naive", "coverage"])


# --- Step 5: the forecast in the app ------------------------------------------------


def test_widened_ranges_hold_the_real_amount_about_8_times_in_10(results):
    factor = forecast.range_factor(results)
    assert factor >= 1
    winner = results[results["model"] == forecast.WINNER]
    wider = forecast.widen(winner[["guess", "low", "high"]], factor)
    assert forecast.coverage(winner["real"], wider["low"], wider["high"]) >= 75


def test_make_save_and_load(engine):
    with Session(engine) as session:
        made = forecast.make_forecast(session, TODAY)
    assert forecast.load_forecast() is None
    forecast.save_forecast(made)
    loaded = forecast.load_forecast()
    assert loaded == made
    assert set(loaded["forecasts"]) == {"all", "1", "2", "3", "4", "5"}
    assert [m["month"] for m in loaded["forecasts"]["all"]["months"]] == ["2026-12", "2027-01", "2027-02", "2027-03"]


# --- Next quarter (for the target planner, issue #11) --------------------------------


@pytest.mark.parametrize("today, start", [
    (date(2026, 12, 18), "2027-01-01"),
    (date(2026, 10, 1), "2027-01-01"),
    (date(2027, 1, 1), "2027-04-01"),
    (date(2027, 3, 31), "2027-04-01"),
    (date(2027, 8, 15), "2027-10-01"),
])
def test_next_quarter_is_the_calendar_quarter_after_today(today, start):
    assert forecast.next_quarter(today) == pd.Timestamp(start)


@pytest.mark.parametrize("last_full_month, months", [
    ("2026-11-01", 4),  # Dec, Jan, Feb, Mar
    ("2026-10-01", 5),  # Nov ... Mar
    ("2026-09-01", 6),  # Oct ... Mar (the most it can be)
])
def test_months_to_guess_reach_the_end_of_the_quarter(last_full_month, months):
    assert forecast.months_until_quarter_end(pd.Timestamp(last_full_month), pd.Timestamp("2027-01-01")) == months


def test_quarter_total_adds_up_its_3_months_only():
    months = pd.date_range("2026-12-01", periods=4, freq="MS")
    ahead = pd.DataFrame({"guess": [5, 10, 20, 30], "low": [4, 8, 16, 24], "high": [6, 12, 24, 36]}, index=months, dtype=float)
    assert forecast.quarter_total(ahead, pd.Timestamp("2027-01-01")) == {"start": "2027-01", "guess": 60, "low": 48, "high": 72}


def test_every_forecast_has_the_next_quarter_total(engine):
    with Session(engine) as session:
        made = forecast.make_forecast(session, TODAY)
    for own in made["forecasts"].values():
        quarter = [m for m in own["months"] if m["month"] in ("2027-01", "2027-02", "2027-03")]
        assert own["next_quarter"]["start"] == "2027-01"
        assert own["next_quarter"]["guess"] == pytest.approx(sum(m["guess"] for m in quarter), abs=1)
        assert own["next_quarter"]["low"] <= own["next_quarter"]["guess"] <= own["next_quarter"]["high"]


def test_too_little_history_is_refused():
    with Session(make_engine()) as session:
        with pytest.raises(forecast.NotEnoughHistory):
            forecast.make_forecast(session, TODAY)


# --- The API -------------------------------------------------------------------------


@pytest.fixture()
def client(engine):
    def test_session():
        with Session(engine) as session:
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


def test_only_the_admin_can_refresh(client, manager):
    assert client.post("/forecast/refresh").status_code == 401
    assert client.post("/forecast/refresh", headers=manager).status_code == 403


def test_no_forecast_yet_gives_404(client, admin):
    assert client.get("/forecast/revenue", headers=admin).status_code == 404


def test_refresh_then_read_the_forecast(client, admin, manager):
    body = client.post("/forecast/refresh", headers=admin).json()
    assert body["model"] == "Holt-Winters"
    assert [row["model"] for row in body["scorecard"]][0] == "Holt-Winters"
    assert len(body["whole_gym"]) == 4
    assert body["whole_gym_next_quarter"]["start"] == "2027-01"

    gym = client.get("/forecast/revenue", headers=admin).json()
    assert gym["branch_id"] is None and gym["branch_name"] == forecast.ALL_BRANCHES
    assert gym["months"] == body["whole_gym"]
    assert gym["next_quarter"] == body["whole_gym_next_quarter"]

    one = client.get(f"/forecast/revenue?branch_id={T_NAGAR}", headers=admin).json()
    assert one["branch_id"] == T_NAGAR and one["branch_name"] == "T. Nagar"

    own = client.get("/forecast/revenue", headers=manager).json()
    assert own["branch_id"] == ANNA_NAGAR
    assert client.get(f"/forecast/revenue?branch_id={T_NAGAR}", headers=manager).status_code == 403
    assert client.get("/forecast/revenue?branch_id=99", headers=admin).status_code == 404


def test_refresh_with_no_history_gives_409(client):
    def empty_session():
        with Session(make_engine()) as session:
            yield session

    app.dependency_overrides[get_session] = empty_session
    app.dependency_overrides[require_admin] = lambda: None
    assert client.post("/forecast/refresh").status_code == 409
