"""Member import from Excel, PDF or Word (issue #7).

Two steps, like a teacher marking forms before filing them:

1. POST /members/import/preview  - read the file, mark every row good or bad,
                                   save NOTHING.
2. POST /members/import          - send the same file again: it is checked
                                   again and only the good rows are saved.

The file needs one table whose first row is the header. Header names are
matched loosely ("Name", "Full Name" and "full_name" all work):

    Full name     required
    Join date     required   2026-12-20, 20/12/2026, 20-12-2026 or a real Excel date
    Expiry date   required   not before the join date
    Phone         optional   10 digits; +91 in front is fine
    Email         optional
    Plan          optional   the name of an active plan, e.g. "Quarterly"
    Last visit    optional   a date

A row is bad if a phone or email is already used by a member of that branch,
or appears earlier in the same file. Bad rows are reported, never saved.

Who: the admin for any branch; a manager for their own branch only.
"""

import io
import re
from datetime import date, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.auth import allowed_branch_id, get_current_user
from app.connection.database import get_session
from app.helpers.models import Branch, Member, Plan, Upload, User
from app.management.dashboard import get_today
from app.ml.churn import score_new_members

router = APIRouter(prefix="/members/import", tags=["members"])

MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_ROWS = 5000
FILE_TYPES = (".xlsx", ".pdf", ".docx")

# Each column we understand, and the header names people may use for it.
COLUMNS = {
    "full_name": ["full name", "name", "member name", "member"],
    "phone": ["phone", "phone number", "mobile", "mobile number", "contact", "contact number"],
    "email": ["email", "email address", "e mail", "mail"],
    "join_date": ["join date", "joined", "joining date", "date of joining", "start date"],
    "expiry_date": ["expiry date", "expiry", "expires", "end date", "valid till", "valid until"],
    "plan": ["plan", "plan name", "membership", "membership plan"],
    "last_visit_date": ["last visit", "last visit date", "last seen"],
}
REQUIRED = ["full_name", "join_date", "expiry_date"]
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d-%b-%Y"]
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# --- What the API sends back ---------------------------------------------------


class GoodRow(BaseModel):
    row: int  # row number in the file; the header is row 1
    full_name: str
    phone: str | None
    email: str | None
    join_date: date
    expiry_date: date
    plan: str | None
    last_visit_date: date | None


class BadRow(BaseModel):
    row: int
    problems: list[str]


class Preview(BaseModel):
    branch_id: int
    file_name: str
    total_rows: int
    good_count: int
    bad_count: int
    ignored_columns: list[str]  # headers we did not recognise
    good_rows: list[GoodRow]
    bad_rows: list[BadRow]


class Saved(BaseModel):
    branch_id: int
    file_name: str
    saved_count: int
    scored_count: int  # saved members given a churn risk (0 until a churn model is trained)
    bad_count: int
    bad_rows: list[BadRow]


# --- Step 1: turn any file into a plain table (a list of rows) -------------------


def read_excel(data: bytes) -> list[list]:
    import pandas as pd  # loaded only when needed: pandas is slow to import

    sheet = pd.read_excel(io.BytesIO(data), sheet_name=0, header=None, dtype=object)
    return [[None if pd.isna(value) else value for value in row] for row in sheet.values.tolist()]


def read_pdf(data: bytes) -> list[list]:
    import pdfplumber

    rows: list[list] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                rows.extend(table)
    return rows


def read_word(data: bytes) -> list[list]:
    import docx

    document = docx.Document(io.BytesIO(data))
    return [[cell.text for cell in row.cells] for table in document.tables for row in table.rows]


READERS = {".xlsx": read_excel, ".pdf": read_pdf, ".docx": read_word}


def read_table(file_name: str, data: bytes) -> list[list]:
    kind = file_name[file_name.rfind("."):].lower() if "." in file_name else ""
    if kind not in READERS:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Only {', '.join(FILE_TYPES)} files can be imported",
        )
    try:
        return READERS[kind](data)
    except Exception:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Could not read this file. Is it really a {kind} file?",
        ) from None


# --- Step 2: find the header and tidy the values --------------------------------


def text(value) -> str:
    """Any cell value as clean text. Excel may give 9876543210.0 for a phone."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())  # also joins text that wrapped onto 2 lines


def simple(header: str) -> str:
    """'Full_Name ' -> 'full name', so header names match loosely."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", header.lower()).split())


def find_columns(header: list, columns: dict[str, list[str]], required: list[str]) -> tuple[dict[str, int], list[str]]:
    """Which column number holds which field, and which headers we ignore."""
    positions: dict[str, int] = {}
    ignored: list[str] = []
    for index, cell in enumerate(header):
        name = simple(text(cell))
        field = next((f for f, names in columns.items() if name in names or name == f.replace("_", " ")), None)
        if field and field not in positions:
            positions[field] = index
        elif text(cell):
            ignored.append(text(cell))
    missing = [f.replace("_", " ") for f in required if f not in positions]
    if missing:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"The header row is missing: {', '.join(missing)}",
        )
    return positions, ignored


def read_rows(file_name: str, data: bytes, columns: dict[str, list[str]], required: list[str]):
    """Read the file's table. Returns (column positions, ignored headers, numbered rows below the header).
    The payment import uses this too, with its own columns."""
    table = read_table(file_name, data)
    numbered = [(number, row) for number, row in enumerate(table, start=1) if any(text(c) for c in row)]
    if not numbered:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "No table found in this file")

    header = numbered[0][1]
    positions, ignored = find_columns(header, columns, required)
    # A PDF or Word table that runs over 2 pages repeats its header: skip those.
    body = [(n, row) for n, row in numbered[1:] if [text(c) for c in row] != [text(c) for c in header]]
    if len(body) > MAX_ROWS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Too many rows: {len(body)}. Split the file into parts of at most {MAX_ROWS} rows",
        )
    return positions, ignored, body


def to_date(value) -> date | None:
    if isinstance(value, datetime):  # also pandas Timestamps
        return value.date()
    if isinstance(value, date):
        return value
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text(value), fmt).date()
        except ValueError:
            pass
    return None


def to_phone(value: str) -> str | None:
    """'+91 98765-43210' -> '9876543210'. None if it is not a 10-digit number."""
    digits = re.sub(r"[\s\-()]", "", value)
    if digits.startswith("+91"):
        digits = digits[3:]
    elif len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if len(digits) == 10 and digits.isdigit() else None


# --- Step 3: mark every row good or bad ------------------------------------------


def check_file(session: Session, branch_id: int, file_name: str, data: bytes):
    """Read the file and check every row. Returns (good rows, bad rows, ignored headers)."""
    positions, ignored, body = read_rows(file_name, data, COLUMNS, REQUIRED)

    plans = {p.name.lower(): p.name for p in session.scalars(select(Plan).where(Plan.is_active))}
    used_phones = set(session.scalars(
        select(Member.phone).where(Member.branch_id == branch_id, Member.phone.is_not(None))
    ))
    used_emails = set(session.scalars(
        select(func.lower(Member.email)).where(Member.branch_id == branch_id, Member.email.is_not(None))
    ))
    phone_row: dict[str, int] = {}  # phone -> the good row in this file that has it
    email_row: dict[str, int] = {}

    good: list[GoodRow] = []
    bad: list[BadRow] = []
    for number, row in body:
        def cell(field):
            index = positions.get(field)
            return row[index] if index is not None and index < len(row) else None

        problems: list[str] = []

        full_name = text(cell("full_name"))
        if not full_name:
            problems.append("Full name is empty")
        elif len(full_name) > 100:
            problems.append("Full name is longer than 100 characters")

        dates = {}
        for field, label, required in [
            ("join_date", "Join date", True),
            ("expiry_date", "Expiry date", True),
            ("last_visit_date", "Last visit", False),
        ]:
            raw = cell(field)
            if not text(raw):
                dates[field] = None
                if required:
                    problems.append(f"{label} is empty")
                continue
            dates[field] = to_date(raw)
            if dates[field] is None:
                problems.append(f"{label} '{text(raw)}' is not a date (use 20/12/2026 or 2026-12-20)")
        if dates["join_date"] and dates["expiry_date"] and dates["expiry_date"] < dates["join_date"]:
            problems.append("Expiry date is before the join date")

        phone = None
        if text(cell("phone")):
            phone = to_phone(text(cell("phone")))
            if phone is None:
                problems.append(f"Phone '{text(cell('phone'))}' is not a 10-digit number")
            elif phone in used_phones:
                problems.append(f"Phone {phone} already belongs to a member of this branch")
            elif phone in phone_row:
                problems.append(f"Phone {phone} is also on row {phone_row[phone]}")

        email = text(cell("email")).lower() or None
        if email:
            if len(email) > 255 or not EMAIL.match(email):
                problems.append(f"Email '{email}' does not look like an email")
            elif email in used_emails:
                problems.append(f"Email {email} already belongs to a member of this branch")
            elif email in email_row:
                problems.append(f"Email {email} is also on row {email_row[email]}")

        plan = text(cell("plan")) or None
        if plan:
            if plan.lower() not in plans:
                problems.append(f"There is no active plan called '{plan}'")
            else:
                plan = plans[plan.lower()]  # the exact spelling used in the database

        if problems:
            bad.append(BadRow(row=number, problems=problems))
            continue
        if phone:
            phone_row[phone] = number
        if email:
            email_row[email] = number
        good.append(GoodRow(
            row=number, full_name=full_name, phone=phone, email=email, plan=plan, **dates
        ))
    return good, bad, ignored


# --- The two endpoints -------------------------------------------------------------


def branch_for_import(user: User, requested: int | None, session: Session) -> int:
    branch_id = allowed_branch_id(user, requested)  # managers: own branch only, else 403
    if branch_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Pick the branch to import into")
    if session.get(Branch, branch_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Branch {branch_id} not found")
    return branch_id


def read_upload(file: UploadFile) -> bytes:
    data = file.file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"The file is bigger than {MAX_FILE_BYTES // (1024 * 1024)} MB",
        )
    return data


@router.post("/preview", response_model=Preview)
def preview_import(
    file: UploadFile = File(..., description="An .xlsx, .pdf or .docx file with one members table"),
    branch_id: int | None = Form(None, description="Admin: the branch to import into. Managers: leave empty"),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Preview:
    """Check the file and show the good and bad rows. Nothing is saved."""
    branch = branch_for_import(user, branch_id, session)
    name = file.filename or ""
    good, bad, ignored = check_file(session, branch, name, read_upload(file))
    return Preview(
        branch_id=branch,
        file_name=name,
        total_rows=len(good) + len(bad),
        good_count=len(good),
        bad_count=len(bad),
        ignored_columns=ignored,
        good_rows=good,
        bad_rows=bad,
    )


@router.post("", response_model=Saved, status_code=status.HTTP_201_CREATED)
def save_import(
    file: UploadFile = File(..., description="The same file you previewed"),
    branch_id: int | None = Form(None, description="Admin: the branch to import into. Managers: leave empty"),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> Saved:
    """Check the file again, save only the good rows, and give them a churn risk."""
    branch = branch_for_import(user, branch_id, session)
    name = file.filename or ""
    good, bad, _ = check_file(session, branch, name, read_upload(file))
    plan_ids = {p.name: p.id for p in session.scalars(select(Plan))}
    upload = None  # remembers the file, so it can be listed and deleted later
    if good:
        upload = Upload(kind="members", branch_id=branch, file_name=name[:255], row_count=len(good))
        session.add(upload)
        session.flush()  # gives it an id
    new_members = [
        Member(
            upload_id=upload.id,
            branch_id=branch,
            full_name=row.full_name,
            phone=row.phone,
            email=row.email,
            join_date=row.join_date,
            expiry_date=row.expiry_date,
            plan_id=plan_ids[row.plan] if row.plan else None,
            last_visit_date=row.last_visit_date,
        )
        for row in good
    ]
    session.add_all(new_members)
    session.flush()  # give them ids, so the churn model can read them
    scored = score_new_members(session, new_members, today)
    session.commit()
    return Saved(
        branch_id=branch,
        file_name=name,
        saved_count=len(good),
        scored_count=scored,
        bad_count=len(bad),
        bad_rows=bad,
    )
