"""Payment import from Excel, PDF and Word.

Every test gets a small gym of its own: two branches, two members and a few plans.
"""

import io
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import docx
import pytest
from fastapi.testclient import TestClient
from fpdf import FPDF
from openpyxl import Workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth.auth import get_current_user
from app.connection.database import get_session
from app.helpers.models import Base, Branch, Member, Payment, Plan, PTPackage, User
from app.main import app
from app.management import payment_import
from app.management.dashboard import get_today
from app.ml import churn, forecast, retrain
from app.seed import seed

TODAY = date(2026, 12, 18)
SAMPLES = Path(__file__).parent.parent / "samples"
HEADER = ["Phone", "Email", "Payment Date", "Amount", "Type", "Plan"]
ASHA, BALA = "9876543210", "bala@example.com"  # Asha has only a phone, Bala only an email


def new_engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def engine():
    engine = new_engine()
    added = datetime(2026, 12, 1, tzinfo=timezone.utc)  # the day the members were uploaded
    with Session(engine) as session:
        session.add_all([
            Branch(id=1, name="Adyar"), Branch(id=2, name="Velachery"),
            Plan(id=1, name="Monthly", duration_months=1, price=2000),
            Plan(id=2, name="Quarterly", duration_months=3, price=5500),
            Plan(id=3, name="Old Promo", duration_months=1, price=100, is_active=False),
            Plan(id=4, name="Half-yearly", duration_months=6, price=10000),
            Plan(id=5, name="Annual", duration_months=12, price=18000),
            PTPackage(id=2, name="PT 12 sessions", sessions=12, price=9000),  # the name in the sample file
            PTPackage(id=1, name="PT 12", sessions=12, price=9000),
        ])
        session.flush()
        session.add_all([
            Member(id=1, branch_id=1, full_name="Asha", phone=ASHA, plan_id=1, created_at=added,
                   join_date=date(2026, 1, 1), expiry_date=date(2026, 12, 25)),
            Member(id=2, branch_id=1, full_name="Bala", email=BALA, created_at=added,
                   join_date=date(2026, 1, 1), expiry_date=date(2026, 12, 5)),
        ])
        session.commit()
    return engine


@pytest.fixture
def learned(monkeypatch):
    """Notes when the predictions are asked to learn again, without doing it."""
    calls = []
    monkeypatch.setattr(payment_import, "learn_from_payments", lambda engine, today: calls.append(today))
    return calls


@pytest.fixture
def client(engine, learned):
    def test_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[get_today] = lambda: TODAY
    login_as("admin")
    yield TestClient(app)
    app.dependency_overrides.clear()


def login_as(role, branch_id=None):
    app.dependency_overrides[get_current_user] = lambda: User(role=role, branch_id=branch_id)


def excel(*rows, header=HEADER):
    book = Workbook()
    for row in [header, *rows]:
        book.active.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def upload(client, data, save=False, branch_id=1, name="payments.xlsx"):
    url = "/payments/import" if save else "/payments/import/preview"
    form = {} if branch_id is None else {"branch_id": str(branch_id)}
    return client.post(url, files={"file": (name, data)}, data=form)


def problems(client, *rows):
    """The problems of each bad row, by row number."""
    return {bad["row"]: bad["problems"] for bad in upload(client, excel(*rows)).json()["bad_rows"]}


def payments_in(engine):
    with Session(engine) as session:
        return session.scalars(select(Payment).order_by(Payment.id)).all()


def member(engine, member_id):
    with Session(engine) as session:
        return session.get(Member, member_id)


# --- Preview and save -----------------------------------------------------------------


def test_preview_saves_nothing(client, engine, learned):
    data = excel([ASHA, "", "10/12/2026", 2000, "Membership", "Monthly"], ["", "", "", "", "", "Monthly"])
    body = upload(client, data).json()
    assert (body["total_rows"], body["good_count"], body["bad_count"]) == (2, 1, 1)
    assert body["good_rows"][0]["member_name"] == "Asha"
    assert body["renewed_members"] == [{
        "member_id": 1, "member_name": "Asha",
        "old_expiry_date": "2026-12-25", "new_expiry_date": "2027-01-25",
    }]
    assert payments_in(engine) == [] and learned == []
    assert member(engine, 1).expiry_date == date(2026, 12, 25)


def test_save_stores_the_good_rows_and_starts_learning(client, engine, learned):
    data = excel(
        [ASHA, "", date(2026, 12, 10), "₹2,000.50", "membership", "monthly"],
        ["", BALA.upper(), "2026-12-11", 9000, "PT", "PT 12"],
        ["", "", "", "", "", ""],
        [ASHA, "", "tomorrow", 2000, "Membership", "Monthly"],
    )
    response = upload(client, data, save=True)
    assert response.status_code == 201
    body = response.json()
    assert (body["good_count"], len(body["renewed_members"]), body["bad_count"]) == (2, 1, 1)
    first, second = payments_in(engine)
    assert (first.member_id, first.branch_id, first.kind, first.plan_id) == (1, 1, "membership", 1)
    assert (first.amount, first.paid_on) == (Decimal("2000.50"), date(2026, 12, 10))
    assert (second.member_id, second.kind, second.plan_id, second.pt_package_id) == (2, "pt", None, 1)
    assert member(engine, 2).has_pt and member(engine, 2).pt_package_id == 1
    assert learned == [TODAY]


def test_the_same_file_twice_saves_nothing_the_second_time(client, engine, learned):
    data = excel([ASHA, "", "10/12/2026", 2000, "Membership", "Monthly"])
    upload(client, data, save=True)
    expiry = member(engine, 1).expiry_date
    body = upload(client, data, save=True).json()
    assert body["good_count"] == 0
    assert body["bad_rows"][0]["problems"] == ["This payment is already saved"]
    assert len(payments_in(engine)) == 1 and member(engine, 1).expiry_date == expiry
    assert len(learned) == 1  # nothing new to learn from


def word(rows):
    document = docx.Document()
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def pdf(rows):
    document = FPDF()
    document.add_page()
    document.set_font("Helvetica", size=8)
    with document.table() as table:
        for row in rows:
            line = table.row()
            for value in row:
                line.cell(value)
    return bytes(document.output())


@pytest.mark.parametrize("name, make", [("payments.docx", word), ("payments.pdf", pdf)])
def test_word_and_pdf_work_too(client, name, make):
    data = make([HEADER, [ASHA, "", "10/12/2026", "2,000", "Membership", "Monthly"]])
    good = upload(client, data, name=name).json()["good_rows"]
    assert [(row["member_id"], Decimal(row["amount"])) for row in good] == [(1, 2000)]


def test_sample_file(client, engine):
    """It belongs to the members of samples/members.xlsx."""
    members = client.post("/members/import", files={"file": ("m.xlsx", (SAMPLES / "members.xlsx").read_bytes())},
                          data={"branch_id": "2"})
    assert members.json()["saved_count"] == 6
    body = upload(client, (SAMPLES / "payments.xlsx").read_bytes(), branch_id=2).json()
    assert (body["good_count"], body["bad_count"]) == (6, 3)


# --- Expiry dates ---------------------------------------------------------------------


def test_a_late_renewal_starts_on_the_payment_day(client, engine):
    upload(client, excel(["", BALA, "15/12/2026", 5500, "Membership", "Quarterly"]), save=True)
    bala = member(engine, 2)
    assert (bala.expiry_date, bala.plan_id) == (date(2027, 3, 14), 2)


def test_old_payments_do_not_move_the_expiry_date(client, engine):
    data = excel(
        [ASHA, "", "26/11/2026", 2000, "Membership", "Monthly"],
        [ASHA, "", "26/08/2026", 5500, "Membership", "Quarterly"],
        [ASHA, "", "01/01/2026", 9000, "PT", "PT 12"],
    )
    assert upload(client, data, save=True).json()["renewed_members"] == []
    asha = member(engine, 1)
    assert (asha.expiry_date, asha.plan_id, asha.has_pt) == (date(2026, 12, 25), 1, False)
    assert len(payments_in(engine)) == 3


def test_a_member_without_a_plan_gets_the_newest_one(client, engine):
    data = excel(
        ["", BALA, "05/11/2026", 2000, "Membership", "Monthly"],
        ["", BALA, "05/08/2026", 5500, "Membership", "Quarterly"],
    )
    assert upload(client, data, save=True).json()["renewed_members"] == []
    assert member(engine, 2).plan_id == 1


def test_two_renewals_in_one_file_add_up_in_any_order(client):
    data = excel(
        [ASHA, "", "12/12/2026", 5500, "Membership", "Quarterly"],
        [ASHA, "", "10/12/2026", 2000, "Membership", "Monthly"],
    )
    renewed = upload(client, data).json()["renewed_members"]
    assert [row["new_expiry_date"] for row in renewed] == ["2027-04-25"]  # 1 + 3 months


# --- Bad rows ---------------------------------------------------------------------------


def test_bad_rows_say_what_is_wrong(client):
    found = problems(
        client,
        ["", "", "10/12/2026", 2000, "Membership", "Monthly"],
        ["12345", "", "10/12/2026", 2000, "Membership", "Monthly"],
        ["9000000000", "", "10/12/2026", 2000, "Membership", "Monthly"],
        [ASHA, BALA, "10/12/2026", 2000, "Membership", "Monthly"],
        [ASHA, "", "19/12/2026", 0, "Locker", "Monthly"],
        [ASHA, "", "", "", "PT", "Monthly"],
        [ASHA, "", "10/12/0206", "abc", "Membership", ""],
    )
    assert found == {
        2: ["Phone and email are empty: one is needed to find the member"],
        3: ["Phone '12345' is not a 10-digit number"],
        4: ["No member of Adyar has 9000000000. Check that you picked the right branch, or add this member first"],
        5: ["The phone and the email belong to two different members"],
        6: ["Payment date is in the future", "Amount '0' is not an amount above 0 (use 4500 or 4500.50)",
            "Type 'Locker' must be Membership or PT"],
        7: ["Payment date is empty", "Amount is empty", "There is no PT package called 'Monthly'"],
        8: ["Payment date is before 2000", "Amount 'abc' is not an amount above 0 (use 4500 or 4500.50)",
            "Plan is empty"],
    }


def test_the_same_payment_twice_in_one_file(client):
    row = [ASHA, "", "10/12/2026", 2000, "Membership", "Monthly"]
    assert problems(client, row, row) == {3: ["This payment is also on row 2"]}


def test_switched_off_plans_are_allowed(client):
    assert problems(client, [ASHA, "", "10/01/2026", 100, "Membership", "Old Promo"]) == {}


def test_one_phone_or_email_column(client):
    data = excel(
        [ASHA, "10/12/2026", 2000, "Membership", "Monthly"],
        [BALA, "10/12/2026", 2000, "Membership", "Monthly"],
        header=["Member phone or email", "Payment date", "Amount", "Type", "Plan or PT package"],
    )
    assert [row["member_id"] for row in upload(client, data).json()["good_rows"]] == [1, 2]


@pytest.mark.parametrize("written, amount", [
    ("Rs. 4,500", "4500"), ("4500/-", "4500"), ("1,20,000.50", "120000.50"), (4500.0, "4500"),
    ("-5", None), ("1.234", None), ("999999999", None),
])
def test_amounts(written, amount):
    if amount is None:
        with pytest.raises(ValueError):
            payment_import.read_amount(written)
    else:
        assert payment_import.read_amount(written) == Decimal(amount)


@pytest.mark.parametrize("header, missing", [
    (["Payment Date", "Amount", "Type", "Plan"], "phone or email"),
    (["Phone", "Plan"], "payment date, amount, type"),
])
def test_missing_columns(client, header, missing):
    response = upload(client, excel(["x"] * len(header), header=header))
    assert response.status_code == 422
    assert response.json()["detail"] == f"The header row is missing: {missing}"


# --- Who may import ---------------------------------------------------------------------


def test_branches_are_kept_apart(client):
    data = excel([ASHA, "", "10/12/2026", 2000, "Membership", "Monthly"])
    assert upload(client, data, branch_id=None).status_code == 422  # the admin must pick a branch
    assert upload(client, data, branch_id=2).json()["bad_count"] == 1  # Asha is not in branch 2


def test_a_manager_cannot_import(client, engine):
    data = excel([ASHA, "", "10/12/2026", 2000, "Membership", "Monthly"])
    login_as("manager", branch_id=1)
    for save in (False, True):
        assert upload(client, data, branch_id=1, save=save).status_code == 403
    assert payments_in(engine) == []


def test_login_needed(client):
    del app.dependency_overrides[get_current_user]
    for save in (False, True):
        assert upload(client, excel(), save=save).status_code == 401


# --- Learning again -----------------------------------------------------------------------


def test_the_predictions_learn_from_the_payments():
    engine = new_engine()
    with Session(engine) as session:
        seed(session, today=TODAY, joins_per_month=6)
        session.commit()
    retrain.learn_from_payments(engine, TODAY)
    assert churn.load_model() is not None and forecast.load_forecast() is not None
    with Session(engine) as session:
        active = session.scalars(select(Member).where(Member.expiry_date >= TODAY)).all()
        assert active and all(m.churn_risk for m in active)


def test_too_little_history_is_not_an_error(engine):
    retrain.learn_from_payments(engine, TODAY)
    assert churn.load_model() is None and forecast.load_forecast() is None


def test_the_forecast_is_made_even_if_the_churn_model_fails(engine, monkeypatch):
    def broken(session, today):
        raise RuntimeError("broken")

    done = []
    monkeypatch.setattr(retrain, "retrain_churn", broken)
    monkeypatch.setattr(retrain, "remake_forecast", lambda session, today: done.append(today))
    retrain.learn_from_payments(engine, TODAY)
    assert done == [TODAY]
