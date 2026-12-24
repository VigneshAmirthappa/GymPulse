"""Churn risk model (issue #9): who is likely to leave at their next renewal.

"Churn" = a member's plan runs out and they do not renew.

Step 2 - the dataset (this part of the file)
--------------------------------------------
Every time a member's plan ended in the past, they made a choice: renew or
leave. Each of those moments becomes one row:

    the 10 clues we knew at that moment   ->   what happened (renewed / left)

Only facts known AT that moment are used. Using later facts would be like
studying with the answer sheet: the model would look clever in testing and
fail in real life (this mistake is called "data leakage").

Step 3 - split by time, and a score to beat
-------------------------------------------
The model learns from older moments; the newest 3 months are hidden and
used as the test, like hiding the last chapter of a book and checking
whether the model can guess it. That is exactly how it is used for real:
learn from the past, predict the future.

Step 4 - train and test
-----------------------
We tried two models on the learning rows and scored both on the hidden test:
logistic regression (each clue gets a weight, easy to explain) won over
gradient boosting (a team of small decision trees), so we use it.

Step 5 - Low / Medium / High
----------------------------
The score is a chance of leaving (0 to 1). Two cut-offs turn it into a label.
They were picked by scoring every past moment with a model that had not seen
it, and checking how many really left in each group (see band_report).

Step 6 - save the model and score the members
---------------------------------------------
The final model learns from ALL past moments and is saved to a file with
joblib, like freezing the trained student so the app can wake it up in a
second instead of teaching it again. Then every active member is scored on
their current plan: churn_score (0 to 1) and churn_risk (low / medium / high).

Run it with:   docker compose exec api python -m app.ml.churn
or, as the admin, from the API:   POST /churn/retrain
"""

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import joblib
import pandas as pd
import sklearn
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.auth import get_current_user, require_admin
from app.config import settings
from app.connection.database import get_session
from app.helpers.dates import add_months
from app.helpers.models import Member, Plan, User
from app.management.dashboard import get_today

log = logging.getLogger(__name__)

# The newest months of renewal moments, kept aside to test the model.
TEST_MONTHS = 3

# A plan that ended less than this many days ago may still be renewed late,
# so we don't know yet whether that member left. Those moments are skipped.
GRACE_DAYS = 30

# The 10 clues, in the order the model sees them.
FEATURES = [
    "plan_months",        # length of the current plan: 1, 3, 6 or 12
    "renewals_so_far",    # how many times they have renewed before
    "tenure_months",      # months from joining to the end of this plan
    "days_late_last",     # how late the most recent renewal was paid (0 = on time)
    "late_renewals",      # how many past renewals were paid late
    "downgraded",         # 1 if they moved to a shorter plan at the last renewal
    "upgraded",           # 1 if they moved to a longer plan at the last renewal
    "pt_this_period",     # 1 if they bought personal training during this plan
    "pt_buys_so_far",     # how many PT packages they have bought in total
    "joined_in_january",  # 1 if they joined in January (New Year resolution)
]
LABEL = "left"  # 1 = did not renew, 0 = renewed

# Chance of leaving at which a member counts as Medium or High risk.
MEDIUM_FROM = 0.35
HIGH_FROM = 0.45


class NotEnoughHistory(ValueError):
    """Too few past renewal moments (or no leavers, or no renewers) to learn from."""


@dataclass
class Period:
    """One paid membership period: from the day it starts to the day it ends."""

    start: date
    end: date
    months: int


def membership_periods(member: Member, plan_months: dict[int, int]) -> list[Period]:
    """The member's membership payments in date order, each as a Period."""
    payments = sorted((p for p in member.payments if p.kind == "membership"), key=lambda p: p.paid_on)
    periods = []
    for payment in payments:
        months = plan_months[payment.plan_id]
        end = add_months(payment.paid_on, months) - timedelta(days=1)
        periods.append(Period(start=payment.paid_on, end=end, months=months))
    return periods


def clues(member: Member, periods: list[Period], i: int, pt_dates: list[date]) -> dict:
    """The 10 clues at the end of period number i, using only periods 0..i."""
    period = periods[i]
    previous = periods[i - 1] if i > 0 else None
    # Days late at each renewal so far: the gap between one plan ending and the next starting.
    days_late = [(periods[k].start - periods[k - 1].end).days - 1 for k in range(1, i + 1)]
    return {
        "plan_months": period.months,
        "renewals_so_far": i,
        "tenure_months": round((period.end - member.join_date).days / 30.44, 1),
        "days_late_last": days_late[-1] if days_late else 0,
        "late_renewals": sum(1 for d in days_late if d > 0),
        "downgraded": int(previous is not None and period.months < previous.months),
        "upgraded": int(previous is not None and period.months > previous.months),
        "pt_this_period": int(any(period.start <= d <= period.end for d in pt_dates)),
        "pt_buys_so_far": sum(1 for d in pt_dates if d <= period.end),
        "joined_in_january": int(member.join_date.month == 1),
    }


def load_members(session: Session) -> tuple[list[Member], dict[int, int]]:
    """All members with their payments (in one go), and each plan's length in months."""
    members = session.scalars(
        select(Member).options(selectinload(Member.payments)).order_by(Member.id)
    ).all()
    plan_months = {plan.id: plan.duration_months for plan in session.scalars(select(Plan))}
    return list(members), plan_months


def build_dataset(session: Session, today: date) -> pd.DataFrame:
    """One row per past renewal moment: member, when the plan ended, the 10 clues, and the answer."""
    members, plan_months = load_members(session)
    rows = []
    for member in members:
        periods = membership_periods(member, plan_months)
        pt_dates = sorted(p.paid_on for p in member.payments if p.kind == "pt")
        for i, period in enumerate(periods):
            if period.end + timedelta(days=GRACE_DAYS) >= today:
                # Still running, or ended recently and may yet be renewed late: answer unknown.
                # Skipped even if already renewed, so the newest days never hold only "renewed"
                # answers (that would make recent months look better than they are).
                continue
            renewed = i + 1 < len(periods)  # a later membership payment exists
            rows.append({
                "member_id": member.id,
                "period_end": period.end,
                **clues(member, periods, i, pt_dates),
                LABEL: 0 if renewed else 1,
            })
    return pd.DataFrame(rows, columns=["member_id", "period_end", *FEATURES, LABEL])


# --- Step 3: split by time, and how we measure ------------------------------------


def split_by_time(dataset: pd.DataFrame, today: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Older moments to learn from, the newest TEST_MONTHS months to test on."""
    cutoff = add_months(today, -TEST_MONTHS)
    learn = dataset[dataset["period_end"] < cutoff]
    test = dataset[dataset["period_end"] >= cutoff]
    return learn, test


def auc(answers, scores) -> float:
    """ROC AUC: pick one member who left and one who renewed, at random.
    How often did the leaver get the higher risk score?
    0.5 = no better than a coin toss, 1.0 = right every time.
    """
    return round(float(roc_auc_score(answers, scores)), 3)


# --- Step 4: train and test ---------------------------------------------------------


def make_model() -> Pipeline:
    """Logistic regression: each clue gets a weight (+ = more risk, - = less risk).

    StandardScaler first puts every clue on the same scale (e.g. months and 0/1
    flags), so the weights can be compared with each other.
    """
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))


def train_and_test(dataset: pd.DataFrame, today: date) -> dict:
    """Learn from the older moments, score the hidden newest ones, and report."""
    learn, test = split_by_time(dataset, today)
    for part, name in ((learn, "learning"), (test, "test")):
        if part[LABEL].nunique() < 2:
            # A model cannot learn (or be tested) without both answers: renewed AND left.
            raise NotEnoughHistory(f"The {name} months need both members who renewed and members who left")
    model = make_model().fit(learn[FEATURES], learn[LABEL])
    test_scores = model.predict_proba(test[FEATURES])[:, 1]  # chance of leaving, 0 to 1
    weights = model[-1].coef_[0]
    return {
        "model": model,
        "learn_rows": len(learn),
        "test_rows": len(test),
        "test_auc": auc(test[LABEL], test_scores),
        "best_single_clue_auc": max(
            max(auc(test[LABEL], test[f]), auc(test[LABEL], -test[f])) for f in FEATURES
        ),
        "clue_weights": dict(sorted(((f, round(float(w), 2)) for f, w in zip(FEATURES, weights)), key=lambda kv: -abs(kv[1]))),
    }


# --- Step 5: Low / Medium / High ----------------------------------------------------


def risk_label(score: float) -> str:
    """Turn a chance of leaving into the label the gym staff see."""
    if score >= HIGH_FROM:
        return "high"
    if score >= MEDIUM_FROM:
        return "medium"
    return "low"


def band_report(dataset: pd.DataFrame) -> pd.DataFrame:
    """How many past moments land in each label, and how many of them really left.

    Every row is scored by a model trained on the other 4/5 of the rows (5-fold
    cross-validation), so no row is scored by a model that saw its answer.
    The "left %" of the high row is the precision of the High label.
    """
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=0)
    scores = cross_val_predict(make_model(), dataset[FEATURES], dataset[LABEL], cv=folds, method="predict_proba")[:, 1]
    labels = pd.Series([risk_label(s) for s in scores], index=dataset.index, name="label")
    report = (
        dataset.groupby(labels)[LABEL].agg(moments="count", left="mean")
        .reindex(["low", "medium", "high"]).fillna(0)  # a label nobody got: 0 moments
    )
    report["moments"] = report["moments"].astype(int)
    report["share_pct"] = (100 * report["moments"] / len(dataset)).round(0)
    report["left_pct"] = (100 * report["left"]).round(1)
    return report[["moments", "share_pct", "left_pct"]]


# --- Step 6: save the model and score the members ----------------------------------


def train_final(session: Session, today: date) -> dict:
    """Test the model as in steps 4 and 5, then train the final one on ALL moments.

    Returns a "bundle": the model plus everything needed to use and explain it.
    """
    dataset = build_dataset(session, today)
    if dataset.empty or dataset[LABEL].value_counts().min() < 5 or dataset[LABEL].nunique() < 2:
        # band_report splits the rows into 5 parts, each needing at least one of each answer.
        raise NotEnoughHistory("Need at least 5 members who renewed and 5 who left in the past")
    report = train_and_test(dataset, today)
    model = make_model().fit(dataset[FEATURES], dataset[LABEL])
    return {
        "model": model,
        "features": FEATURES,  # the clue order the model expects
        "medium_from": MEDIUM_FROM,
        "high_from": HIGH_FROM,
        "trained_on": today.isoformat(),
        "rows": len(dataset),
        "test_auc": report["test_auc"],
        "best_single_clue_auc": report["best_single_clue_auc"],
        "clue_weights": dict(sorted(
            ((f, round(float(w), 2)) for f, w in zip(FEATURES, model[-1].coef_[0])), key=lambda kv: -abs(kv[1])
        )),
        "bands": band_report(dataset).reset_index().to_dict("records"),
        "sklearn_version": sklearn.__version__,  # a model saved by one version may not load in another
    }


def save_model(bundle: dict, path: str | Path | None = None) -> Path:
    path = Path(path or settings.churn_model_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, path)
    return path


def load_model(path: str | Path | None = None) -> dict | None:
    """The saved bundle, or None if no model has been trained yet."""
    path = Path(path or settings.churn_model_path)
    return joblib.load(path) if path.exists() else None


def current_clues(member: Member, plan_months: dict[int, int]) -> dict:
    """The 10 clues for an active member's CURRENT plan (the renewal coming up next)."""
    periods = membership_periods(member, plan_months)
    if not periods:
        # Imported members have no payments yet: treat join -> expiry as their first plan.
        months = plan_months.get(member.plan_id) or max(1, round((member.expiry_date - member.join_date).days / 30.44))
        periods = [Period(start=member.join_date, end=member.expiry_date, months=months)]
    pt_dates = sorted(p.paid_on for p in member.payments if p.kind == "pt")
    return clues(member, periods, len(periods) - 1, pt_dates)


def score(members: list[Member], plan_months: dict[int, int], bundle: dict, today: date) -> Counter:
    """Fill churn_score and churn_risk for the active members in the list; empty them for those who left."""
    active = [m for m in members if m.expiry_date >= today]
    for member in members:
        if member.expiry_date < today:
            member.churn_score = member.churn_risk = None  # already gone: nothing to predict
    counts = Counter({"low": 0, "medium": 0, "high": 0})
    if not active:
        return counts
    table = pd.DataFrame([current_clues(m, plan_months) for m in active], columns=bundle["features"])
    scores = bundle["model"].predict_proba(table)[:, 1]
    for member, chance in zip(active, scores):
        member.churn_score = round(float(chance), 3)
        member.churn_risk = risk_label(member.churn_score)
        counts[member.churn_risk] += 1
    return counts


def score_members(session: Session, bundle: dict, today: date) -> Counter:
    """Score every member. Does not commit: the caller decides when to save."""
    members, plan_months = load_members(session)
    return score(members, plan_months, bundle, today)


def score_new_members(session: Session, members: list[Member], today: date) -> int:
    """Score members who were just added (the file import), if a model has been trained.

    Never breaks the import: with no model, or a model file that cannot be read,
    the members are simply left unscored until the next retrain.
    """
    try:
        bundle = load_model()
    except Exception:  # e.g. a damaged file, or saved by another scikit-learn version
        log.exception("Could not load the churn model; imported members are not scored")
        return 0
    if bundle is None:
        return 0
    plan_months = {plan.id: plan.duration_months for plan in session.scalars(select(Plan))}
    return sum(score(members, plan_months, bundle, today).values())


# --- The API: retrain from the app, and see what the saved model knows -------------

router = APIRouter(prefix="/churn", tags=["churn"])


class Band(BaseModel):
    label: str        # low / medium / high
    moments: int      # past renewal moments that got this label
    share_pct: float  # ... as a % of all moments
    left_pct: float   # % of them that really left (for "high": the precision)


class ModelInfo(BaseModel):
    trained_on: date
    rows: int                    # past renewal moments it learned from
    test_auc: float              # 0.5 = coin toss, 1.0 = perfect
    best_single_clue_auc: float  # the score to beat
    clue_weights: dict[str, float]  # + = more risk, - = less risk
    bands: list[Band]


class Retrained(ModelInfo):
    scored: dict[str, int]  # active members now in each label


def model_info(bundle: dict) -> dict:
    keys = ("trained_on", "rows", "test_auc", "best_single_clue_auc", "clue_weights", "bands")
    return {key: bundle[key] for key in keys}


@router.post("/retrain", response_model=Retrained)
def retrain(
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict:
    """Admin only: learn again from all payments so far, save the model, and re-score every member."""
    try:
        bundle = train_final(session, today)
    except NotEnoughHistory as error:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Not enough history to train yet: {error}")
    save_model(bundle)
    counts = score_members(session, bundle, today)
    session.commit()
    return {**model_info(bundle), "scored": dict(counts)}


@router.get("/model", response_model=ModelInfo)
def saved_model(_: User = Depends(get_current_user)) -> dict:
    """What the saved model learned and how well it did in its test."""
    bundle = load_model()
    if bundle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No churn model yet: the admin can run POST /churn/retrain")
    return model_info(bundle)


def main() -> None:
    """Train, test, save and score, printing what happened at each step."""
    from app.connection.database import engine

    today = date.today()
    with Session(engine) as session:
        bundle = train_final(session, today)
        path = save_model(bundle)
        counts = score_members(session, bundle, today)
        session.commit()

    print(f"Trained on {bundle['rows']} past renewal moments.")
    print(f"Test AUC {bundle['test_auc']} (best single clue {bundle['best_single_clue_auc']}).")
    print("Past moments by label (left % = how many really left):")
    for row in bundle["bands"]:
        print(f"  {row['label']:<7} {row['share_pct']:>4.0f}% of moments, {row['left_pct']:>5.1f}% left")
    print(f"Saved the model to {path}")
    print("Active members scored: " + ", ".join(f"{counts[k]} {k}" for k in ("low", "medium", "high")))


if __name__ == "__main__":
    main()
