"""Member import from Excel, PDF and Word (issue #7).

Uses the 3 sample files in samples/ (6 good rows and 4 bad rows each) and
small files made right here for the special cases.
"""

import io
from datetime import date
from pathlib import Path

import docx
import pytest
from fastapi.testclient import TestClient
from fpdf import FPDF
from openpyxl import Workbook
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.connection.database import get_session
from app.helpers.models import Base, Member, Plan
from app.main import app
from app.management import member_import
from app.seed import DEMO_PASSWORD, seed

SAMPLES = Path(__file__).parent.parent / "samples"
SAMPLE_FILES = ["members.xlsx", "members.pdf", "members.docx"]
ANNA_NAGAR, T_NAGAR, VELACHERY, ADYAR, TAMBARAM = 1, 2, 3, 4, 5
# In every sample: header = row 1, good rows 2-4 and 7-9, bad rows 5, 6, 10, 11
SAMPLE_BAD_ROWS = [5, 6, 10, 11]
HEADER = ["Full Name", "Phone", "Email", "Join Date", "Expiry Date"]


@pytest.fixture(scope="module")
def engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session, today=date(2026, 12, 18), joins_per_month=2)
        session.commit()
    return engine


@pytest.fixture(scope="module")
def client(engine):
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


def members_in(engine, branch_id):
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Member).where(Member.branch_id == branch_id))


def upload(client, headers, name, data, branch_id=None, save=False):
    url = "/members/import" if save else "/members/import/preview"
    form = {} if branch_id is None else {"branch_id": str(branch_id)}
    return client.post(url, headers=headers, files={"file": (name, data)}, data=form)


def sample(name):
    return (SAMPLES / name).read_bytes()


def excel(rows):
    """A small .xlsx file in memory."""
    book = Workbook()
    for row in rows:
        book.active.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def word(rows):
    document = docx.Document()
    if rows:
        table = document.add_table(rows=len(rows), cols=len(rows[0]))
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                table.cell(r, c).text = value
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# --- The sample files -----------------------------------------------------------------


@pytest.mark.parametrize("name", SAMPLE_FILES)
def test_preview_marks_good_and_bad_rows_and_saves_nothing(client, admin, engine, name):
    before = members_in(engine, T_NAGAR)
    response = upload(client, admin, name, sample(name), T_NAGAR)
    assert response.status_code == 200
    body = response.json()
    assert (body["branch_id"], body["file_name"]) == (T_NAGAR, name)
    assert (body["total_rows"], body["good_count"], body["bad_count"]) == (10, 6, 4)
    assert [r["row"] for r in body["good_rows"]] == [2, 3, 4, 7, 8, 9]
    assert [r["row"] for r in body["bad_rows"]] == SAMPLE_BAD_ROWS
    assert members_in(engine, T_NAGAR) == before  # preview never saves


@pytest.mark.parametrize("name", SAMPLE_FILES)
def test_every_file_type_reads_the_same_values(client, admin, name):
    first = upload(client, admin, name, sample(name), T_NAGAR).json()["good_rows"][0]
    assert first["phone"] == f"9{SAMPLE_FILES.index(name) + 1}00000000"  # "+91 9n0000 0000" tidied
    assert first["join_date"] == "2026-11-25"  # Excel date, 25/11/2026 and 2026-11-25 all work
    assert first["expiry_date"] == "2026-12-25"
    assert first["last_visit_date"] == "2026-12-17"
    assert first["plan"] == "Monthly"
    last = upload(client, admin, name, sample(name), T_NAGAR).json()["good_rows"][-1]
    assert last["plan"] is None  # plan is optional


def test_bad_rows_say_what_is_wrong(client, admin):
    bad = upload(client, admin, "members.xlsx", sample("members.xlsx"), T_NAGAR).json()["bad_rows"]
    problems = {r["row"]: r["problems"] for r in bad}
    assert problems[5] == ["Full name is empty"]
    assert problems[6] == ["Expiry date is before the join date"]
    assert problems[10] == [
        "Phone '12345' is not a 10-digit number",
        "There is no active plan called 'Gold'",
    ]
    assert problems[11] == [
        "Join date '31/02/2026' is not a date (use 20/12/2026 or 2026-12-20)",
        "Phone 9100000000 is also on row 2",
    ]


@pytest.mark.parametrize("name", SAMPLE_FILES)
def test_save_stores_only_the_good_rows(client, admin, engine, name):
    before = members_in(engine, VELACHERY)
    response = upload(client, admin, name, sample(name), VELACHERY, save=True)
    assert response.status_code == 201
    body = response.json()
    assert (body["saved_count"], body["bad_count"]) == (6, 4)
    assert [r["row"] for r in body["bad_rows"]] == SAMPLE_BAD_ROWS
    assert members_in(engine, VELACHERY) == before + 6

    with Session(engine) as session:
        arjun = session.scalars(
            select(Member).where(Member.full_name.like("Arjun Mehta%"), Member.branch_id == VELACHERY,
                                 Member.phone == f"9{SAMPLE_FILES.index(name) + 1}00000000")
        ).one()
        monthly = session.scalars(select(Plan).where(Plan.name == "Monthly")).one()
        assert arjun.plan_id == monthly.id
        assert arjun.join_date == date(2026, 11, 25)
        assert arjun.churn_risk is None  # comes with the churn model in M3
        # Nobody from a bad row was saved
        assert session.scalar(select(func.count()).select_from(Member).where(
            Member.full_name.like("Meera Das%"))) == 0


def test_importing_the_same_file_twice_saves_nothing_the_second_time(client, admin, engine):
    upload(client, admin, "members.docx", sample("members.docx"), ADYAR, save=True)
    before = members_in(engine, ADYAR)
    body = upload(client, admin, "members.docx", sample("members.docx"), ADYAR, save=True).json()
    assert (body["saved_count"], body["bad_count"]) == (0, 10)
    assert "already belongs to a member of this branch" in body["bad_rows"][0]["problems"][0]
    assert members_in(engine, ADYAR) == before


# --- Who may import ---------------------------------------------------------------------


def test_manager_imports_into_their_own_branch(client, manager):
    response = upload(client, manager, "members.xlsx", sample("members.xlsx"))
    assert response.status_code == 200
    assert response.json()["branch_id"] == ANNA_NAGAR


def test_manager_cannot_import_into_another_branch(client, manager):
    for save in (False, True):
        response = upload(client, manager, "members.xlsx", sample("members.xlsx"), T_NAGAR, save=save)
        assert response.status_code == 403


def test_admin_must_pick_a_branch(client, admin):
    response = upload(client, admin, "members.xlsx", sample("members.xlsx"))
    assert response.status_code == 422
    assert response.json()["detail"] == "Pick the branch to import into"


def test_unknown_branch(client, admin):
    assert upload(client, admin, "members.xlsx", sample("members.xlsx"), 99).status_code == 404


def test_login_needed(client):
    assert upload(client, {}, "members.xlsx", sample("members.xlsx"), T_NAGAR).status_code == 401


# --- Files that cannot be imported ------------------------------------------------------


def test_wrong_file_type(client, admin):
    response = upload(client, admin, "members.csv", b"Full Name,Join Date\n", T_NAGAR)
    assert response.status_code == 415
    assert response.json()["detail"] == "Only .xlsx, .pdf, .docx files can be imported"


@pytest.mark.parametrize("name", SAMPLE_FILES)
def test_broken_file(client, admin, name):
    response = upload(client, admin, name, b"this is not really that kind of file", T_NAGAR)
    assert response.status_code == 422
    assert response.json()["detail"].startswith("Could not read this file")


def test_file_without_a_table(client, admin):
    response = upload(client, admin, "empty.docx", word([]), T_NAGAR)
    assert response.status_code == 422
    assert response.json()["detail"] == "No table found in this file"


def test_missing_required_columns(client, admin):
    data = excel([["Full Name", "Phone"], ["Asha", "9876543210"]])
    response = upload(client, admin, "m.xlsx", data, T_NAGAR)
    assert response.status_code == 422
    assert response.json()["detail"] == "The header row is missing: join date, expiry date"


def test_file_too_big(client, admin, monkeypatch):
    monkeypatch.setattr(member_import, "MAX_FILE_BYTES", 1000)
    response = upload(client, admin, "members.docx", sample("members.docx"), T_NAGAR)
    assert response.status_code == 413


def test_too_many_rows(client, admin, monkeypatch):
    monkeypatch.setattr(member_import, "MAX_ROWS", 3)
    response = upload(client, admin, "members.xlsx", sample("members.xlsx"), T_NAGAR)
    assert response.status_code == 422
    assert response.json()["detail"].startswith("Too many rows: 10")


# --- Header names, phones, emails and duplicates -----------------------------------------


def test_header_names_match_loosely_and_extra_columns_are_ignored(client, admin):
    data = excel([
        [None],  # an empty row on top is skipped
        ["NAME", "Mobile", "joined", "Valid_Till", "Notes"],
        ["Asha Raman", "098765 43210", "01-12-2026", "01.03.2027", "pays cash"],
        [None, None, None, None, None],  # empty rows in between are skipped too
        ["Bala K", "919876543211", "1 Dec 2026", "01-Mar-2027", ""],
    ])
    body = upload(client, admin, "m.xlsx", data, T_NAGAR).json()
    assert body["ignored_columns"] == ["Notes"]
    assert body["bad_rows"] == []
    assert [(r["row"], r["phone"]) for r in body["good_rows"]] == [(3, "9876543210"), (5, "9876543211")]
    assert body["good_rows"][0]["expiry_date"] == "2027-03-01"


def test_email_checks(client, admin):
    data = excel([
        HEADER,
        ["A", "", "Asha@Example.com", "2026-12-01", "2027-01-01"],
        ["B", "", "asha@example.com", "2026-12-01", "2027-01-01"],  # same email, other case
        ["C", "", "not-an-email", "2026-12-01", "2027-01-01"],
    ])
    body = upload(client, admin, "m.xlsx", data, T_NAGAR).json()
    assert body["good_rows"][0]["email"] == "asha@example.com"
    assert body["bad_rows"] == [
        {"row": 3, "problems": ["Email asha@example.com is also on row 2"]},
        {"row": 4, "problems": ["Email 'not-an-email' does not look like an email"]},
    ]


def test_existing_member_counts_only_in_their_own_branch(client, admin, engine):
    with Session(engine) as session:
        someone = session.scalars(select(Member).where(Member.branch_id == TAMBARAM)).first()
    data = excel([HEADER, ["Copy", someone.phone, "", "2026-12-01", "2027-01-01"]])

    same_branch = upload(client, admin, "m.xlsx", data, TAMBARAM).json()
    assert same_branch["bad_rows"][0]["problems"] == [
        f"Phone {someone.phone} already belongs to a member of this branch"
    ]
    other_branch = upload(client, admin, "m.xlsx", data, ADYAR).json()
    assert other_branch["good_count"] == 1


def test_switched_off_plan_is_refused(client, admin, engine):
    with Session(engine) as session:
        session.add(Plan(name="Old Promo", duration_months=1, price=100, is_active=False))
        session.commit()
    data = excel([HEADER + ["Plan"], ["A", "", "", "2026-12-01", "2027-01-01", "old promo"]])
    body = upload(client, admin, "m.xlsx", data, T_NAGAR).json()
    assert body["bad_rows"][0]["problems"] == ["There is no active plan called 'old promo'"]


def test_pdf_table_over_two_pages(client, admin):
    """A long PDF table repeats its header on page 2: that row is not a member."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    with pdf.table() as table:  # repeats the header row on every new page
        for row in [HEADER] + [[f"Member {i}", "", "", "01/12/2026", "01/01/2027"] for i in range(80)]:
            line = table.row()
            for value in row:
                line.cell(value)
    assert pdf.page_no() >= 2
    body = upload(client, admin, "long.pdf", bytes(pdf.output()), T_NAGAR).json()
    assert (body["good_count"], body["bad_count"]) == (80, 0)
