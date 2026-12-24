"""Revenue forecast (issue #10): how much money each branch will make in the next 3 months.

A forecast is a number in rupees, so this is regression (predict an amount),
not classification like the churn model (predict a group).

Step 1 - the data
-----------------
Add up every payment (memberships and PT) into one total per month, for each
branch and for the whole gym. Only full months are used: the current month
is not over yet, so its total would look too small.

Step 2 - the exam, and how we mark it
-------------------------------------
Each model learns from the months before a cut and guesses the next 3
months, which it has never seen (a "time backtest"). We do this twice:

    exam 1: learn up to 9 months ago  ->  guess the 3 months after
    exam 2: learn up to 3 months ago  ->  guess the last 3 full months

The guesses are marked with:
- MAPE      average % off (the main score: lower is better)
- MAE       average rupees off
- bias      total guesses vs total real money: + = guesses too high
- coverage  how often the real amount fell inside the model's low-high range

Step 3 - two students take the exam
-----------------------------------
- Seasonal naive     next month = the same month last year (the score to beat)
- Holt-Winters       recent months count more than old ones; follows the trend

Each one gets only the months before the cut and must guess the next 3.
Holt-Winters also gives a low-high range that should hold the real amount
8 times in 10. With under 2 years to learn from, no model can learn a full
yearly pattern. (Also tried and dropped: linear regression, which lost on
every score, and Prophet, because Windows blocks the program it uses.)

Step 4 - mark the exams and pick the winner
-------------------------------------------
Every model gets its MAPE, MAE, bias and coverage, for the whole gym and for
the branches one by one. The lowest MAPE wins: Holt-Winters (about 17% off for
the whole gym, against 33% for "same month last year"). Seasonal naive stays
in the exam as the yardstick: if Holt-Winters ever does worse, it is not
worth using.

Step 5 - the forecast in the app
--------------------------------
Holt-Winters learns from ALL full months and guesses every month up to the
end of the next calendar quarter (4 to 6 months ahead), for every branch and
the whole gym. The 3 months of that quarter are also added up into one
quarter total, which the target planner (issue #11) compares with the goal. Its own 80% ranges were too narrow in the exams (the
real amount fell inside only about 6 times in 10), so they are widened by the
amount the exams showed was needed. The result is saved as a small JSON file
(in the ml_models Docker volume) and served by GET /forecast/revenue.

Run it with:   docker compose exec api python -m app.ml.forecast
or, as the admin, from the API:   POST /forecast/refresh
"""

import json
from datetime import date
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.auth import allowed_branch_id, get_current_user, require_admin
from app.config import settings
from app.connection.database import get_session
from app.helpers.models import Branch, Payment, User
from app.management.dashboard import get_today

ALL_BRANCHES = "All branches"

HORIZON = 3     # months each exam guesses
EXAMS = 2       # time exams, each hiding the next HORIZON months
RANGE = 0.80    # a model's low-high range should hold the real amount 8 times in 10
WINNER = "Holt-Winters"  # the model the app uses (won the exams in step 4)
MIN_MONTHS = 18  # full months needed: 12 to learn from, plus 6 for the two exams


class NotEnoughHistory(ValueError):
    """Too few full months of payments to test and trust a forecast."""


def monthly_revenue(session: Session, today: date) -> pd.DataFrame:
    """Money received per month: one row per month, one column per branch, plus the whole gym.

    Months with no payments count as 0. The current, unfinished month is left out.
    """
    names = {branch.id: branch.name for branch in session.scalars(select(Branch).order_by(Branch.id))}
    rows = session.execute(select(Payment.branch_id, Payment.paid_on, Payment.amount)).all()
    if not rows:
        return pd.DataFrame()
    payments = pd.DataFrame(rows, columns=["branch_id", "paid_on", "amount"])
    payments["month"] = pd.to_datetime(payments["paid_on"]).dt.to_period("M").dt.to_timestamp()
    payments["amount"] = payments["amount"].astype(float)

    table = payments.pivot_table(index="month", columns="branch_id", values="amount", aggfunc="sum")
    last_full_month = pd.Timestamp(today.replace(day=1)) - pd.offsets.MonthBegin(1)
    months = pd.date_range(table.index.min(), last_full_month, freq="MS", name="month")
    table = table.reindex(index=months, columns=list(names), fill_value=0).fillna(0)
    table.columns = [names[branch_id] for branch_id in table.columns]
    table[ALL_BRANCHES] = table.sum(axis=1)
    return table.round(0)


# --- Step 2: the exam, and how we mark it ---------------------------------------


def exams(table: pd.DataFrame, horizon: int = HORIZON, rounds: int = EXAMS) -> list[tuple[pd.DataFrame, pd.DataFrame]]:
    """Time exams, oldest first: (months to learn from, the next `horizon` months to guess)."""
    splits = []
    for r in range(rounds, 0, -1):
        cut = len(table) - r * horizon
        splits.append((table.iloc[:cut], table.iloc[cut:cut + horizon]))
    return splits


def mape(actual, guess) -> float:
    """Average % off. Months with no money at all are skipped (can't divide by 0)."""
    actual, guess = pd.Series(actual, dtype=float).reset_index(drop=True), pd.Series(guess, dtype=float).reset_index(drop=True)
    keep = actual != 0
    return round(float((100 * (guess[keep] - actual[keep]).abs() / actual[keep]).mean()), 1)


def mae(actual, guess) -> float:
    """Average rupees off."""
    actual, guess = pd.Series(actual, dtype=float).reset_index(drop=True), pd.Series(guess, dtype=float).reset_index(drop=True)
    return round(float((guess - actual).abs().mean()), 0)


def bias(actual, guess) -> float:
    """All guesses added up vs all real money, in %: + = guessed too high, - = too low."""
    total = float(pd.Series(actual, dtype=float).sum())
    return round(100 * (float(pd.Series(guess, dtype=float).sum()) - total) / total, 1)


def coverage(actual, low, high) -> float:
    """% of months where the real amount fell inside the low-high range."""
    actual, low, high = (pd.Series(x, dtype=float).reset_index(drop=True) for x in (actual, low, high))
    return round(float(100 * ((low <= actual) & (actual <= high)).mean()), 0)


# --- Step 3: two students take the exam -----------------------------------------
# Each takes the past months of one branch (a Series indexed by month) and returns
# the next `horizon` months: guess, low and high (low/high = None if it has no range).


def future_months(history: pd.Series, horizon: int) -> pd.DatetimeIndex:
    return pd.date_range(history.index[-1] + pd.offsets.MonthBegin(1), periods=horizon, freq="MS")


def answer(months, guess, low=None, high=None) -> pd.DataFrame:
    """Money can't be negative, so every number is kept at 0 or more."""
    clip = lambda values: None if values is None else [max(0.0, float(v)) for v in values]
    return pd.DataFrame({"guess": clip(guess), "low": clip(low), "high": clip(high)}, index=months)


def seasonal_naive(history: pd.Series, horizon: int = HORIZON) -> pd.DataFrame:
    """The same month last year."""
    months = future_months(history, horizon)
    return answer(months, [history[m - pd.DateOffset(years=1)] for m in months])


def holt_winters(history: pd.Series, horizon: int = HORIZON) -> pd.DataFrame:
    """Exponential smoothing with a trend that flattens out over time (damped), with an 80% range.

    The seasonal part of Holt-Winters needs at least 2 full years of history,
    so here it only follows the level and the trend.
    """
    from statsmodels.tsa.exponential_smoothing.ets import ETSModel

    months = future_months(history, horizon)
    series = history.astype(float).asfreq("MS")
    fit = ETSModel(series, error="add", trend="add", damped_trend=True).fit(disp=False)
    ahead = fit.get_prediction(start=months[0], end=months[-1]).summary_frame(alpha=1 - RANGE)
    return answer(months, ahead["mean"], ahead["pi_lower"], ahead["pi_upper"])


MODELS = {
    "Seasonal naive": seasonal_naive,
    "Holt-Winters": holt_winters,
}


def backtest(table: pd.DataFrame, models: dict = MODELS) -> pd.DataFrame:
    """Every model, every branch, every exam: one row per guessed month, next to the real amount."""
    rows = []
    for exam, (learn, test) in enumerate(exams(table), start=1):
        for branch in table.columns:
            for name, model in models.items():
                guesses = model(learn[branch], len(test))
                for month, guess in guesses.iterrows():
                    rows.append({"exam": exam, "branch": branch, "model": name, "month": month,
                                 "real": float(test.at[month, branch]), **guess.to_dict()})
    return pd.DataFrame(rows)


# --- Step 4: mark the exams and pick the winner ---------------------------------


def scorecard(results: pd.DataFrame) -> pd.DataFrame:
    """One row per model, best first.

    gym_*      the whole gym (All branches), 6 guessed months
    branch_*   each branch marked on its own, then averaged
    coverage   % of all guessed months (gym and branches) inside the 80% range
    """
    rows = []
    for name, own in results.groupby("model", sort=False):
        gym = own[own["branch"] == ALL_BRANCHES]
        branches = own[own["branch"] != ALL_BRANCHES]
        has_range = own["low"].notna().all()
        rows.append({
            "model": name,
            "gym_mape": mape(gym["real"], gym["guess"]),
            "gym_mae": mae(gym["real"], gym["guess"]),
            "gym_bias": bias(gym["real"], gym["guess"]),
            "branch_mape": round(float(branches.groupby("branch")[["real", "guess"]].apply(lambda b: mape(b["real"], b["guess"])).mean()), 1),
            "branch_bias": round(float(branches.groupby("branch")[["real", "guess"]].apply(lambda b: bias(b["real"], b["guess"])).mean()), 1),
            "coverage": coverage(own["real"], own["low"], own["high"]) if has_range else None,
        })
    return pd.DataFrame(rows).sort_values("gym_mape").reset_index(drop=True)


# --- Step 5: the forecast in the app --------------------------------------------


def range_factor(results: pd.DataFrame, model: str = WINNER) -> float:
    """How much to stretch the model's ranges so that, in the exams, the real amount
    would have fallen inside RANGE of the time (never shrinks them)."""
    own = results[results["model"] == model]
    gap = own["real"] - own["guess"]
    half_width = (own["high"] - own["guess"]).where(gap >= 0, own["guess"] - own["low"]).clip(lower=1)
    return round(max(1.0, float((gap.abs() / half_width).quantile(RANGE))), 2)


def widen(guesses: pd.DataFrame, factor: float) -> pd.DataFrame:
    wider = guesses.copy()
    wider["low"] = (wider["guess"] - factor * (wider["guess"] - wider["low"])).clip(lower=0)
    wider["high"] = wider["guess"] + factor * (wider["high"] - wider["guess"])
    return wider.round(0)


def next_quarter(today: date) -> pd.Timestamp:
    """The first day of the calendar quarter after today's (Jan, Apr, Jul or Oct)."""
    this_quarter = pd.Timestamp(today).to_period("Q").start_time
    return this_quarter + pd.DateOffset(months=3)


def months_until_quarter_end(last_full_month: pd.Timestamp, quarter: pd.Timestamp) -> int:
    """How many months to guess, from the month after the last full one to the quarter's last month."""
    last = quarter + pd.DateOffset(months=2)
    return (last.year - last_full_month.year) * 12 + last.month - last_full_month.month


def quarter_total(ahead: pd.DataFrame, quarter: pd.Timestamp) -> dict:
    """The quarter's 3 months added up.

    low and high are the monthly lows and highs added up. That is on the careful
    (wide) side: it assumes a month that comes in low is followed by more low ones,
    which is how trend forecasts tend to miss.
    """
    months = ahead.loc[quarter:quarter + pd.DateOffset(months=2)]
    return {"start": quarter.strftime("%Y-%m"), **{key: round(float(months[key].sum()), 0) for key in ("guess", "low", "high")}}


def make_forecast(session: Session, today: date) -> dict:
    """Run the exams, then forecast every month to the end of the next quarter, for every branch and the whole gym."""
    table = monthly_revenue(session, today)
    if len(table) < MIN_MONTHS:
        raise NotEnoughHistory(f"Need at least {MIN_MONTHS} full months of payments, found {len(table)}")
    results = backtest(table)
    factor = range_factor(results)
    winner = results[results["model"] == WINNER]
    quarter = next_quarter(today)
    horizon = months_until_quarter_end(table.index[-1], quarter)
    ids = {branch.name: str(branch.id) for branch in session.scalars(select(Branch))}
    forecasts = {}
    for column in table.columns:
        own = winner[winner["branch"] == column]
        ahead = widen(MODELS[WINNER](table[column], horizon), factor)
        forecasts["all" if column == ALL_BRANCHES else ids[column]] = {
            "branch_name": column,
            "test_mape": mape(own["real"], own["guess"]),
            "months": [{"month": month.strftime("%Y-%m"), **row} for month, row in ahead.to_dict("index").items()],
            "next_quarter": quarter_total(ahead, quarter),
        }
    card = scorecard(results)
    return {
        "model": WINNER,
        "made_on": today.isoformat(),
        "last_full_month": table.index[-1].strftime("%Y-%m"),
        "range_chance": RANGE,
        "range_factor": factor,
        "scorecard": card.astype(object).where(card.notna(), None).to_dict("records"),
        "forecasts": forecasts,
    }


def save_forecast(forecast: dict, path: str | Path | None = None) -> Path:
    path = Path(path or settings.forecast_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(forecast, indent=2), encoding="utf-8")
    return path


def load_forecast(path: str | Path | None = None) -> dict | None:
    """The saved forecast, or None if none has been made yet.

    A file saved before the quarter total was added also counts as none: it needs a refresh.
    """
    path = Path(path or settings.forecast_path)
    forecast = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if forecast and all("next_quarter" in own for own in forecast["forecasts"].values()):
        return forecast
    return None


# --- The API ----------------------------------------------------------------------

router = APIRouter(prefix="/forecast", tags=["forecast"])


class MonthGuess(BaseModel):
    month: str    # e.g. 2026-12
    guess: float  # the most likely amount, in rupees
    low: float    # the real amount should fall between low and high ...
    high: float   # ... 8 times in 10


class QuarterTotal(BaseModel):
    start: str    # first month of the quarter, e.g. 2027-01 for Jan-Mar
    guess: float  # the 3 months' guesses added up
    low: float    # the 3 lows added up (careful, wide)
    high: float   # the 3 highs added up


class RevenueForecast(BaseModel):
    branch_id: int | None  # None = the whole gym
    branch_name: str
    model: str
    made_on: date
    last_full_month: str  # the newest month it learned from
    test_mape: float      # how far off it was in the exams, in %
    range_chance: float
    months: list[MonthGuess]
    next_quarter: QuarterTotal


class ModelScore(BaseModel):
    model: str
    gym_mape: float
    gym_mae: float
    gym_bias: float
    branch_mape: float
    branch_bias: float
    coverage: float | None  # None = this model gives no range


class Refreshed(BaseModel):
    model: str
    made_on: date
    last_full_month: str
    range_factor: float  # how much the ranges were widened
    scorecard: list[ModelScore]  # the exam results of every model, best first
    whole_gym: list[MonthGuess]
    whole_gym_next_quarter: QuarterTotal


@router.get("/revenue", response_model=RevenueForecast)
def revenue_forecast(
    branch_id: int | None = Query(None, description="Admin: pick a branch, or leave empty for the whole gym"),
    user: User = Depends(get_current_user),
) -> dict:
    """Money expected each month up to the end of next quarter, with a low-high range, plus the
    quarter's total. Managers see their own branch."""
    branch = allowed_branch_id(user, branch_id)
    forecast = load_forecast()
    if forecast is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No forecast yet: the admin can run POST /forecast/refresh")
    own = forecast["forecasts"].get("all" if branch is None else str(branch))
    if own is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No forecast for this branch")
    keys = ("model", "made_on", "last_full_month", "range_chance")
    return {"branch_id": branch, **{key: forecast[key] for key in keys}, **own}


@router.post("/refresh", response_model=Refreshed)
def refresh(
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict:
    """Admin only: test the models again on the newest months and make a new forecast."""
    try:
        forecast = make_forecast(session, today)
    except NotEnoughHistory as error:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Not enough history to forecast yet: {error}")
    save_forecast(forecast)
    gym = forecast["forecasts"]["all"]
    return {**forecast, "whole_gym": gym["months"], "whole_gym_next_quarter": gym["next_quarter"]}


def main() -> None:
    """Make the forecast, save it, and print what happened."""
    from app.connection.database import engine

    today = date.today()
    with Session(engine) as session:
        forecast = make_forecast(session, today)
    path = save_forecast(forecast)
    print(f"Learned from months up to {forecast['last_full_month']}. Exam results (lower % off is better):")
    for row in forecast["scorecard"]:
        print(f"  {row['model']:<18} whole gym {row['gym_mape']:>5}% off · branches {row['branch_mape']:>5}% off")
    print(f"Ranges widened x{forecast['range_factor']} so they hold the real amount about 8 times in 10.")
    print("Whole gym, next months:")
    for month in forecast["forecasts"]["all"]["months"]:
        print(f"  {month['month']}: about Rs {month['guess']:,.0f} (likely {month['low']:,.0f} to {month['high']:,.0f})")
    total = forecast["forecasts"]["all"]["next_quarter"]
    print(f"Next quarter (from {total['start']}), whole gym: about Rs {total['guess']:,.0f} "
          f"(likely {total['low']:,.0f} to {total['high']:,.0f})")
    print(f"Saved to {path}")


if __name__ == "__main__":
    main()
