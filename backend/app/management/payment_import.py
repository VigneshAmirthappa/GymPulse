"""Payment import from Excel, PDF or Word.

    POST /payments/import/preview   shows what would happen, saves nothing
    POST /payments/import           saves the good rows

Both do the same steps: read the file, check every row, add the good payments.
At the end, preview undoes everything (rollback) and import keeps it (commit).

Upload the members first: each payment must belong to a member of the branch.
"""

import re
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.auth.auth import require_admin
from app.connection.database import get_session
from app.helpers.dates import add_months
from app.helpers.models import Branch, Member, Payment, Plan, PTPackage, Upload
from app.management.dashboard import get_today
from app.management.member_import import BadRow, branch_for_import, read_rows, read_upload, text, to_date, to_phone
from app.ml.retrain import learn_from_payments

# require_admin: managers get 403 on every address below
router = APIRouter(prefix="/payments/import", tags=["payments"], dependencies=[Depends(require_admin)])

# Our columns, and the header names people may use for them
COLUMNS = {
    "phone": ["phone", "phone number", "mobile", "mobile number", "contact", "contact number", "member phone",
              "phone or email", "member phone or email"],
    "email": ["email", "email address", "e mail", "mail", "member email"],
    "payment_date": ["payment date", "paid on", "paid date", "date paid", "date of payment", "date"],
    "amount": ["amount", "amount paid", "paid amount", "paid", "total"],
    "type": ["type", "payment type", "kind", "category"],
    "plan": ["plan", "plan name", "membership plan", "package", "pt package", "plan or package", "plan or pt package"],
}
REQUIRED = ["payment_date", "amount", "type", "plan"]

# Words people may use in the Type column, and the word we save
KINDS = {"membership": "membership", "member": "membership", "gym": "membership", "renewal": "membership",
         "pt": "pt", "personal training": "pt"}

MAX_AMOUNT = Decimal("99999999.99")  # the most the database can hold
PT_DAYS = 60  # a PT package has no end date, so we count it as active for 60 days


class GoodPayment(BaseModel):
    row: int  # row number in the file; the header is row 1
    member_id: int
    member_name: str
    paid_on: date
    amount: Decimal
    kind: str  # membership / pt
    item_id: int  # id of the plan or PT package
    item: str  # its name


class RenewedMember(BaseModel):
    member_id: int
    member_name: str
    old_expiry_date: date
    new_expiry_date: date


class ImportResult(BaseModel):
    branch_id: int
    file_name: str
    total_rows: int
    good_count: int
    bad_count: int
    ignored_columns: list[str]  # headers we did not recognise
    good_rows: list[GoodPayment]
    bad_rows: list[BadRow]
    renewed_members: list[RenewedMember]  # members who get a later expiry date


# --- Check one cell: give back the value, or raise ValueError with what is wrong ------


def find_member(phone: str, email: str, members: dict[str, Member], branch_name: str) -> Member:
    if "@" in phone:  # an email in a "Phone or email" column
        phone, email = "", email or phone
    if not phone and not email:
        raise ValueError("Phone and email are empty: one is needed to find the member")
    if phone and not to_phone(phone):
        raise ValueError(f"Phone '{phone}' is not a 10-digit number")

    found = [members[contact] for contact in (to_phone(phone), email.lower()) if contact in members]
    if not found:
        contacts = " or ".join(contact for contact in (phone, email) if contact)
        raise ValueError(
            f"No member of {branch_name} has {contacts}. "
            "Check that you picked the right branch, or add this member first"
        )
    if found[0] is not found[-1]:
        raise ValueError("The phone and the email belong to two different members")
    return found[0]


def read_date(value, today: date) -> date:
    paid_on = to_date(value)
    if not text(value):
        raise ValueError("Payment date is empty")
    if paid_on is None:
        raise ValueError(f"Payment date '{text(value)}' is not a date (use 20/12/2026 or 2026-12-20)")
    if paid_on > today:
        raise ValueError("Payment date is in the future")
    if paid_on.year < 2000:  # a typing mistake
        raise ValueError("Payment date is before 2000")
    return paid_on


def read_amount(value) -> Decimal:
    if not text(value):
        raise ValueError("Amount is empty")
    # Remove the extras: "₹4,500", "Rs. 4500" and "4500/-" all become "4500"
    number = re.sub(r"^(₹|rs\.?|inr)|/-$|[,\s]", "", text(value).lower())
    is_number = re.fullmatch(r"\d+(\.\d{1,2})?", number)
    if not is_number or not 0 < Decimal(number) <= MAX_AMOUNT:
        raise ValueError(f"Amount '{text(value)}' is not an amount above 0 (use 4500 or 4500.50)")
    return Decimal(number)


def find_item(type_name: str, name: str, items: dict) -> Plan | PTPackage:
    kind = KINDS.get(type_name.lower())
    if kind is None:
        raise ValueError(f"Type '{type_name}' must be Membership or PT")
    if not name:
        raise ValueError("Plan is empty")
    if (kind, name.lower()) not in items:
        raise ValueError(f"There is no {'plan' if kind == 'membership' else 'PT package'} called '{name}'")
    return items[kind, name.lower()]


# --- Check all rows --------------------------------------------------------------------


def check_rows(rows: list, positions: dict, branch_id: int, session: Session, today: date):
    """Returns the good payments and the bad rows."""
    # Read everything we compare with once, instead of once per row
    branch_name = session.get(Branch, branch_id).name
    members = {}  # phone or email -> member
    for member in session.scalars(select(Member).where(Member.branch_id == branch_id)):
        members.update({contact.lower(): member for contact in (member.phone, member.email) if contact})
    # Switched-off plans too, because old payments may name them
    items = {("membership", plan.name.lower()): plan for plan in session.scalars(select(Plan))}
    items |= {("pt", package.name.lower()): package for package in session.scalars(select(PTPackage))}
    # Payments we already have -> where they are
    item_id = func.coalesce(Payment.plan_id, Payment.pt_package_id)
    saved = select(Payment.member_id, Payment.paid_on, Payment.kind, item_id, Payment.amount)
    known = {tuple(payment): "already saved" for payment in session.execute(saved.where(Payment.branch_id == branch_id))}

    good, bad = [], []
    for number, row in rows:
        cells = {field: row[index] for field, index in positions.items() if index < len(row)}
        problems = []

        def check(function, *values):
            """Run one check. If it fails, note the problem and go on, so we find all of them."""
            try:
                return function(*values)
            except ValueError as problem:
                problems.append(str(problem))

        member = check(find_member, text(cells.get("phone")), text(cells.get("email")), members, branch_name)
        paid_on = check(read_date, cells.get("payment_date"), today)
        amount = check(read_amount, cells.get("amount"))
        item = check(find_item, text(cells.get("type")), text(cells.get("plan")), items)

        if not problems:
            kind = "membership" if isinstance(item, Plan) else "pt"
            payment = (member.id, paid_on, kind, item.id, amount)
            if payment in known:
                problems.append(f"This payment is {known[payment]}")

        if problems:
            bad.append(BadRow(row=number, problems=problems))
        else:
            known[payment] = f"also on row {number}"
            good.append(GoodPayment(
                row=number, member_id=member.id, member_name=member.full_name,
                paid_on=paid_on, amount=amount, kind=kind, item_id=item.id, item=item.name,
            ))
    return good, bad


# --- Add the good payments ---------------------------------------------------------------


def later_expiry_date(member: Member, paid_on: date, months: int) -> date:
    """The member's expiry date after this payment. It never moves back."""
    start = paid_on
    # Paid after the member was added = a renewal: it starts when the current plan ends.
    # Paid before = old history, which the expiry date we were given already includes.
    if paid_on > member.created_at.date():
        start = max(paid_on, member.expiry_date + timedelta(days=1))
    return max(member.expiry_date, add_months(start, months) - timedelta(days=1))


def update_member(member: Member, payments: list[Payment], session: Session, today: date) -> None:
    """Move the member's expiry date, plan and PT. The payments are one file's, oldest first."""
    old_expiry_date, old_plan_id = member.expiry_date, member.plan_id
    for payment in payments:  # oldest first, so the newest plan stays
        if payment.kind == "membership":
            months = session.get(Plan, payment.plan_id).duration_months
            member.expiry_date = later_expiry_date(member, payment.paid_on, months)
            if member.expiry_date != old_expiry_date or old_plan_id is None:
                member.plan_id = payment.plan_id
        elif payment.paid_on + timedelta(days=PT_DAYS) >= today:
            member.has_pt = True
            member.pt_package_id = payment.pt_package_id


def member_values(member: Member) -> dict:
    """The values that a payment can change, ready to be saved as JSON."""
    return {"expiry_date": member.expiry_date.isoformat(), "plan_id": member.plan_id,
            "has_pt": member.has_pt, "pt_package_id": member.pt_package_id}


def add_payments(
    good: list[GoodPayment], branch_id: int, file_name: str, session: Session, today: date
) -> list[RenewedMember]:
    """Add the payments and update their members. Returns the members with a later expiry date."""
    if not good:
        return []
    members = {payment.member_id: session.get(Member, payment.member_id) for payment in good}
    before = {member.id: member.expiry_date for member in members.values()}

    # Remember the file, and how its members were before it, so it can be deleted later
    upload = Upload(
        kind="payments", branch_id=branch_id, file_name=file_name[:255], row_count=len(good),
        members_before={str(member.id): member_values(member) for member in members.values()},
    )
    session.add(upload)
    session.flush()  # gives it an id

    payments = {member_id: [] for member_id in members}  # member id -> their new payments
    for row in sorted(good, key=lambda row: row.paid_on):
        payment = Payment(
            member_id=row.member_id, branch_id=branch_id, kind=row.kind, amount=row.amount, paid_on=row.paid_on,
            plan_id=row.item_id if row.kind == "membership" else None,
            pt_package_id=row.item_id if row.kind == "pt" else None,
            upload_id=upload.id,
        )
        session.add(payment)
        payments[row.member_id].append(payment)

    for member in members.values():
        update_member(member, payments[member.id], session, today)

    return [
        RenewedMember(member_id=member.id, member_name=member.full_name,
                      old_expiry_date=before[member.id], new_expiry_date=member.expiry_date)
        for member in members.values() if member.expiry_date != before[member.id]
    ]


# --- Take the payments of one file out again ---------------------------------------------


def remove_payments(upload: Upload, session: Session, today: date) -> None:
    """Delete the payments of this file, and undo what they changed on their members."""
    session.execute(delete(Payment).where(Payment.upload_id == upload.id))
    newer = select(Upload).where(
        Upload.kind == "payments", Upload.branch_id == upload.branch_id, Upload.id > upload.id
    )
    newer_uploads = session.scalars(newer.order_by(Upload.id)).all()

    for member_id, values in upload.members_before.items():
        # Back to how the member was before this file
        member = session.get(Member, int(member_id))
        member.expiry_date = date.fromisoformat(values["expiry_date"])
        member.plan_id = values["plan_id"]
        member.has_pt = values["has_pt"]
        member.pt_package_id = values["pt_package_id"]

        # Files uploaded after this one still count, so apply their payments again
        for other in newer_uploads:
            if member_id not in other.members_before:
                continue
            other.members_before = {**other.members_before, member_id: member_values(member)}
            payments = select(Payment).where(Payment.upload_id == other.id, Payment.member_id == member.id)
            update_member(
                member, session.scalars(payments.order_by(Payment.paid_on, Payment.id)).all(), session, today
            )


# --- The two endpoints ---------------------------------------------------------------------


def import_file(
    file: UploadFile = File(..., description="An .xlsx, .pdf or .docx file with one payments table"),
    branch_id: int | None = Form(None, description="The branch to import into"),
    session: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> ImportResult:
    """All the steps. Nothing is kept until an endpoint below calls session.commit()."""
    branch = branch_for_import(branch_id, session)
    # Lock the branch until we finish, so clicking Save twice cannot store a payment twice
    session.execute(select(Branch.id).where(Branch.id == branch).with_for_update())

    name = file.filename or ""
    positions, ignored, rows = read_rows(name, read_upload(file), COLUMNS, REQUIRED)
    if "phone" not in positions and "email" not in positions:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The header row is missing: phone or email")

    good, bad = check_rows(rows, positions, branch, session, today)
    renewed = add_payments(good, branch, name, session, today)
    return ImportResult(
        branch_id=branch, file_name=name, total_rows=len(rows), good_count=len(good), bad_count=len(bad),
        ignored_columns=ignored, good_rows=good, bad_rows=bad, renewed_members=renewed,
    )


@router.post("/preview", response_model=ImportResult)
def preview(result: ImportResult = Depends(import_file), session: Session = Depends(get_session)):
    """Show the good and bad rows, and whose expiry date will move. Nothing is saved."""
    session.rollback()  # undo everything import_file did
    return result


@router.post("", response_model=ImportResult, status_code=status.HTTP_201_CREATED)
def save(
    background: BackgroundTasks,
    result: ImportResult = Depends(import_file),
    session: Session = Depends(get_session),
    today: date = Depends(get_today),
):
    """Save the good rows. The predictions then learn from them in the background."""
    session.commit()
    if result.good_rows:
        background.add_task(learn_from_payments, session.get_bind(), today)
    return result
