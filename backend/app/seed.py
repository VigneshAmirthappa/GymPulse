"""Fill the database with 2 years of realistic sample data for 5 branches.

Run it with:   docker compose exec api python -m app.seed

It EMPTIES all tables first and then refills them, so you can run it again
at any time and always get the same clean data (never doubled).
All names, phones and emails are made up.
"""

import random
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import Base, Branch, Member, Payment, Plan, PTPackage, User
from app.security import hash_password

# Every demo user logs in with this password.
DEMO_PASSWORD = "demo1234"
MONTHS_OF_HISTORY = 24
# A fixed seed makes the "random" data come out the same on every run.
RANDOM_SEED = 42

# (branch name, size): bigger branches get more new members each month.
BRANCHES = [
    ("Anna Nagar", 1.3),
    ("T. Nagar", 1.1),
    ("Velachery", 1.0),
    ("Adyar", 0.85),
    ("Tambaram", 0.7),
]
CITY = "Chennai"

# (name, months, price in ₹, freeze days, how often people pick it)
PLANS = [
    ("Monthly", 1, 2000, 0, 40),
    ("Quarterly", 3, 5500, 7, 30),
    ("Half-yearly", 6, 10000, 15, 15),
    ("Annual", 12, 18000, 30, 15),
]
# (name, sessions, price in ₹)
PT_PACKAGES = [
    ("PT 12 sessions", 12, 9000),
    ("PT 24 sessions", 24, 16000),
]

# Seasonality: how busy each month is for new joins (1.0 = normal).
# January is busy (New Year resolutions); summer and December are quiet.
SEASON = {1: 1.5, 2: 1.2, 3: 1.0, 4: 0.9, 5: 0.75, 6: 0.75,
          7: 0.9, 8: 1.0, 9: 1.1, 10: 1.1, 11: 0.9, 12: 0.8}

FIRST_NAMES = [
    "Aarav", "Aditi", "Arjun", "Divya", "Karthik", "Keerthi", "Lakshmi", "Manoj",
    "Meera", "Naveen", "Nisha", "Pooja", "Pradeep", "Priya", "Rahul", "Ramya",
    "Sanjay", "Sneha", "Suresh", "Swathi", "Vignesh", "Vidya", "Vikram", "Yamini",
]
LAST_NAMES = [
    "Iyer", "Kumar", "Krishnan", "Menon", "Nair", "Natarajan", "Pillai", "Raj",
    "Raman", "Rao", "Reddy", "Shankar", "Srinivasan", "Subramanian", "Venkatesh",
]


def add_months(day: date, months: int) -> date:
    """Same day of the month, `months` later (Jan 31 + 1 month = Feb 28)."""
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def empty_all_tables(session: Session) -> None:
    """Delete every row in every table, so the seed starts from zero."""
    if session.bind.dialect.name == "postgresql":
        names = ", ".join(table.name for table in Base.metadata.sorted_tables)
        # RESTART IDENTITY makes ids start again from 1.
        session.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    else:  # SQLite in tests has no TRUNCATE
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())


def make_member(rng, branch, join, today, plans, weights, pt_packages):
    """Invent one member's whole history: renewals, PT and payments.

    Each member gets a hidden 'keenness' score (0 = about to quit, 1 = loves
    the gym). The churn model (milestone M3) never sees it; it has to spot it
    from the clues it leaves in the payments, as in a real gym:

    - keen members renew more often, and the more times someone has renewed,
      the more likely they are to renew again (the first renewal is hardest);
    - less keen members often renew late, after their plan has run out;
    - keen members tend to move to longer plans, less keen ones to shorter;
    - keen members buy personal training (PT) more often;
    - January joiners ("New Year resolution") are a little less keen.
    """
    keenness = rng.random()
    if join.month == 1:
        keenness *= 0.8
    plan = rng.choices(plans, weights)[0]
    if rng.random() < 0.4:  # people who mean it often pick a longer plan from day one
        step = 1 if keenness > 0.6 else -1 if keenness < 0.4 else 0
        plan = plans[min(max(plans.index(plan) + step, 0), len(plans) - 1)]
    first = rng.choice(FIRST_NAMES)
    last = rng.choice(LAST_NAMES)
    member = Member(
        branch_id=branch.id,
        full_name=f"{first} {last}",
        phone="9" + "".join(str(rng.randint(0, 9)) for _ in range(9)),
        email=f"{first}.{last}{rng.randint(1, 999)}@example.com".lower(),
        join_date=join,
    )

    start, pt_until, pt_package, renewals, downgraded = join, None, None, 0, False
    while True:
        end = add_months(start, plan.duration_months) - timedelta(days=1)
        member.payments.append(Payment(
            branch_id=branch.id, kind="membership", plan_id=plan.id,
            amount=plan.price, paid_on=start,
        ))
        # Sometimes buys personal training at the start of a period.
        if rng.random() < 0.08 + 0.25 * keenness:
            pt_package = rng.choice(pt_packages)
            paid_on = min(start + timedelta(days=rng.randint(0, 20)), today)
            member.payments.append(Payment(
                branch_id=branch.id, kind="pt", pt_package_id=pt_package.id,
                amount=pt_package.price, paid_on=paid_on,
            ))
            pt_until = paid_on + timedelta(days=60)
        if end >= today:
            break  # membership still running today
        chance_to_renew = 0.30 + 0.6 * keenness + min(0.03 * renewals, 0.09)
        if downgraded:
            chance_to_renew -= 0.15  # moving to a shorter plan is a step towards the door
        if rng.random() > chance_to_renew:
            break  # did not renew: the member left (churned)
        # Renewed. Less keen members often pay late, after the plan ran out.
        pays_late = rng.random() < 0.7 * (1 - keenness)
        days_late = rng.randint(1, 5 + round(25 * (1 - keenness))) if pays_late else 0
        start = end + timedelta(days=1 + days_late)
        if start > today:
            break  # would pay late, but that day hasn't come yet: lapsed for now
        renewals += 1
        downgraded = False
        if rng.random() < 0.2:  # sometimes changes plan: keen up, others down
            step = 1 if rng.random() < keenness else -1
            new_plan = plans[min(max(plans.index(plan) + step, 0), len(plans) - 1)]
            downgraded = new_plan.duration_months < plan.duration_months
            plan = new_plan

    member.plan_id = plan.id
    member.expiry_date = end
    member.has_pt = pt_until is not None and pt_until >= today
    member.pt_package_id = pt_package.id if member.has_pt else None
    if end >= today:  # active: keen members visited recently
        days_ago = rng.randint(0, 3) if keenness > 0.6 else rng.randint(2, 14) if keenness > 0.3 else rng.randint(10, 40)
        member.last_visit_date = max(join, today - timedelta(days=days_ago))
    else:  # left: last visit was before the plan ran out
        member.last_visit_date = max(join, end - timedelta(days=rng.randint(0, 30)))
    return member


def seed(session: Session, today: date | None = None, joins_per_month: int = 12) -> dict[str, int]:
    """Empty the database and fill it again. Returns the row count of each table."""
    today = today or date.today()
    rng = random.Random(RANDOM_SEED)
    empty_all_tables(session)

    # 1. Branches, plans and PT packages
    branches = [Branch(name=name, city=CITY) for name, _ in BRANCHES]
    plans = [Plan(name=n, duration_months=m, price=Decimal(p), freeze_days=f) for n, m, p, f, _ in PLANS]
    pt_packages = [PTPackage(name=n, sessions=s, price=Decimal(p)) for n, s, p in PT_PACKAGES]
    session.add_all(branches + plans + pt_packages)
    session.flush()  # sends them to the database, so they get their ids
    weights = [w for *_, w in PLANS]

    # 2. Users: 1 admin who sees everything, 1 manager per branch
    session.add(User(email="admin@gympulse.example", full_name="Gym Owner",
                     password_hash=hash_password(DEMO_PASSWORD), role="admin"))
    for branch in branches:
        slug = branch.name.lower().replace(".", "").replace(" ", "")
        session.add(User(email=f"manager.{slug}@gympulse.example",
                         full_name=f"{branch.name} Manager",
                         password_hash=hash_password(DEMO_PASSWORD),
                         role="manager", branch_id=branch.id))

    # 3. Members and their payments, month by month for 24 months
    first_month = add_months(today.replace(day=1), -(MONTHS_OF_HISTORY - 1))
    for branch, (_, size) in zip(branches, BRANCHES):
        for i in range(MONTHS_OF_HISTORY):
            month = add_months(first_month, i)
            growth = 1 + 0.01 * i  # the gym slowly grows over time
            joins = round(joins_per_month * size * SEASON[month.month] * growth * rng.uniform(0.85, 1.15))
            last_day = min(monthrange(month.year, month.month)[1], (today - month).days + 1)
            for _ in range(joins):
                join = month.replace(day=rng.randint(1, last_day))
                session.add(make_member(rng, branch, join, today, plans, weights, pt_packages))
    session.flush()

    return {
        table.name: session.scalar(select(func.count()).select_from(table))
        for table in Base.metadata.sorted_tables
    }


def main() -> None:
    from app.database import engine

    with Session(engine) as session:
        counts = seed(session)
        # One commit at the end: if anything fails, nothing is half-saved.
        session.commit()
    print("Seed complete. Rows per table:")
    for name, count in counts.items():
        print(f"  {name:<16} {count:>6}")
    print(f"Log in as admin@gympulse.example (or a manager) with password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
