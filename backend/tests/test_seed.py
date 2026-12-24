from datetime import date

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.auth.security import verify_password
from app.helpers.models import Base, Payment, User
from app.seed import DEMO_PASSWORD, seed

TODAY = date(2026, 12, 18)


def run_seed(engine):
    with Session(engine) as session:
        counts = seed(session, today=TODAY, joins_per_month=3)  # small, so the test is quick
        session.commit()
    return counts


def make_engine():
    # SQLite in memory: a throwaway database, so the test needs no Postgres.
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine


def test_seed_creates_users_branches_plans_and_members():
    counts = run_seed(make_engine())

    assert counts["users"] == 6  # 1 admin + 5 managers
    assert counts["branches"] == 5
    assert counts["plans"] == 4
    assert counts["pt_packages"] == 2
    assert counts["members"] > 0
    assert counts["payments"] > counts["members"]  # renewals add more payments


def test_seed_is_repeatable():
    engine = make_engine()
    first = run_seed(engine)
    second = run_seed(engine)  # running again must not double anything

    assert first == second


def test_payments_cover_24_months_and_both_kinds():
    engine = make_engine()
    run_seed(engine)

    with Session(engine) as session:
        dates = session.scalars(select(Payment.paid_on)).all()
        kinds = set(session.scalars(select(Payment.kind)).all())

    months = {(d.year, d.month) for d in dates}
    assert len(months) == 24
    assert kinds == {"membership", "pt"}


def test_demo_users_can_log_in_with_hashed_password():
    engine = make_engine()
    run_seed(engine)

    with Session(engine) as session:
        admin = session.scalars(select(User).where(User.role == "admin")).one()
        managers = session.scalar(select(func.count()).where(User.role == "manager"))

    assert admin.password_hash != DEMO_PASSWORD  # stored scrambled, not as plain text
    assert verify_password(DEMO_PASSWORD, admin.password_hash)
    assert managers == 5
