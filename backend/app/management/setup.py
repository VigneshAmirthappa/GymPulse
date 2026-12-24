"""Setup API: the admin's control panel for branches, plans and PT packages.

Rules:
- Any logged-in user can READ the lists (a manager needs to see prices to sell).
- Only the admin can CREATE, CHANGE or REMOVE; managers get 403.
- "Remove" never breaks history:
  - plans and PT packages are switched off (is_active = false), not deleted,
    because old members and payments still point to them;
  - a branch is deleted only if nothing uses it yet (no users, members,
    payments, revenue targets or campaigns); otherwise 409.
- A gym has 1 to 20 branches.

Status codes: 201 created, 204 removed, 404 not found, 409 clashes with what
exists (duplicate name, branch limit, branch still in use), 422 bad input.
"""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.auth import get_current_user, require_admin
from app.connection.database import get_session
from app.helpers.models import Branch, Campaign, Member, Payment, Plan, PTPackage, RevenueTarget, User

router = APIRouter(tags=["setup"])

MIN_BRANCHES = 1
MAX_BRANCHES = 20

# Shared input rules. Field(...) checks the values before our code even runs (422 if wrong).
# `...` means "required"; None means "optional" (used by the PATCH forms).
def name_field(default=...):
    return Field(default, min_length=1, max_length=100)


def price_field(default=...):
    return Field(default, ge=0, max_digits=10, decimal_places=2)  # rupees, exact, never negative


class Form(BaseModel):
    """Base for every input form: trims spaces, so "  Monthly " becomes "Monthly"."""

    model_config = ConfigDict(str_strip_whitespace=True)


# --- Shared helpers ---------------------------------------------------------


def get_or_404(session: Session, model, item_id: int):
    item = session.get(model, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__} {item_id} not found")
    return item


def check_name_is_free(session: Session, model, name: str, except_id: int | None = None) -> None:
    """Refuse a name that another row already uses (case doesn't matter)."""
    query = select(model.id).where(func.lower(model.name) == name.strip().lower())
    if except_id is not None:
        query = query.where(model.id != except_id)
    if session.scalars(query).first() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The name '{name}' is already used")


def save(session: Session, item):
    session.add(item)
    session.commit()
    session.refresh(item)  # read back what the database stored (e.g. the new id)
    return item


def apply_changes(item, changes: BaseModel, can_be_empty: tuple[str, ...] = ()) -> None:
    """Copy only the fields the caller actually sent (that's what PATCH means).

    Sending null is only allowed for fields that may be empty (like a branch's city).
    """
    sent = changes.model_dump(exclude_unset=True)
    for field, value in sent.items():
        if value is None and field not in can_be_empty:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"'{field}' cannot be empty")
    for field, value in sent.items():
        setattr(item, field, value)


# --- Branches ---------------------------------------------------------------


class BranchIn(Form):
    name: str = name_field()
    city: str | None = Field(None, max_length=100)


class BranchChange(Form):
    name: str | None = name_field(None)
    city: str | None = Field(None, max_length=100)


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    city: str | None


@router.get("/branches", response_model=list[BranchOut])
def list_branches(
    _: User = Depends(get_current_user), session: Session = Depends(get_session)
) -> list[Branch]:
    """All branches. Any logged-in user can read this."""
    return list(session.scalars(select(Branch).order_by(Branch.id)))


@router.post("/branches", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
def create_branch(
    body: BranchIn, _: User = Depends(require_admin), session: Session = Depends(get_session)
) -> Branch:
    """Add a branch (admin only). A gym can have at most 20."""
    if session.scalar(select(func.count()).select_from(Branch)) >= MAX_BRANCHES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A gym can have at most {MAX_BRANCHES} branches")
    check_name_is_free(session, Branch, body.name)
    return save(session, Branch(name=body.name, city=body.city))


@router.patch("/branches/{branch_id}", response_model=BranchOut)
def change_branch(
    branch_id: int,
    body: BranchChange,
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
) -> Branch:
    """Rename a branch or change its city (admin only)."""
    branch = get_or_404(session, Branch, branch_id)
    if body.name is not None:
        check_name_is_free(session, Branch, body.name, except_id=branch_id)
    apply_changes(branch, body, can_be_empty=("city",))
    return save(session, branch)


@router.delete("/branches/{branch_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_branch(
    branch_id: int, _: User = Depends(require_admin), session: Session = Depends(get_session)
) -> Response:
    """Delete a branch (admin only), but only if nothing uses it yet."""
    branch = get_or_404(session, Branch, branch_id)
    if session.scalar(select(func.count()).select_from(Branch)) <= MIN_BRANCHES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A gym needs at least {MIN_BRANCHES} branch")
    # Every table that points to a branch. If any row does, deleting would leave it
    # pointing at nothing, so we refuse and say what is still there.
    in_use = {
        "users": User,
        "members": Member,
        "payments": Payment,
        "revenue targets": RevenueTarget,
        "campaigns": Campaign,
    }
    for label, model in in_use.items():
        count = session.scalar(select(func.count()).where(model.branch_id == branch_id))
        if count:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Branch '{branch.name}' still has {count} {label}: it can only be deleted when empty",
            )
    session.delete(branch)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Plans ------------------------------------------------------------------


class PlanIn(Form):
    name: str = name_field()
    duration_months: int = Field(gt=0, le=60)
    price: Decimal = price_field()
    freeze_days: int = Field(0, ge=0, le=365)


class PlanChange(Form):
    name: str | None = name_field(None)
    duration_months: int | None = Field(None, gt=0, le=60)
    price: Decimal | None = price_field(None)
    freeze_days: int | None = Field(None, ge=0, le=365)
    is_active: bool | None = None  # send true to switch a plan back on


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    duration_months: int
    price: Decimal
    freeze_days: int
    is_active: bool


@router.get("/plans", response_model=list[PlanOut])
def list_plans(
    include_inactive: bool = Query(False, description="Also show plans that are switched off"),
    _: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[Plan]:
    """Plans on sale. Any logged-in user can read this."""
    query = select(Plan).order_by(Plan.duration_months, Plan.id)
    if not include_inactive:
        query = query.where(Plan.is_active.is_(True))
    return list(session.scalars(query))


@router.post("/plans", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def create_plan(
    body: PlanIn, _: User = Depends(require_admin), session: Session = Depends(get_session)
) -> Plan:
    """Add a membership plan (admin only)."""
    check_name_is_free(session, Plan, body.name)
    return save(session, Plan(**body.model_dump()))


@router.patch("/plans/{plan_id}", response_model=PlanOut)
def change_plan(
    plan_id: int,
    body: PlanChange,
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
) -> Plan:
    """Change a plan, e.g. its price (admin only). Only the fields you send change."""
    plan = get_or_404(session, Plan, plan_id)
    if body.name is not None:
        check_name_is_free(session, Plan, body.name, except_id=plan_id)
    apply_changes(plan, body)
    return save(session, plan)


@router.delete("/plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def switch_off_plan(
    plan_id: int, _: User = Depends(require_admin), session: Session = Depends(get_session)
) -> Response:
    """Take a plan off sale (admin only). It is switched off, not deleted, so history stays."""
    plan = get_or_404(session, Plan, plan_id)
    plan.is_active = False
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- PT packages ------------------------------------------------------------


class PTPackageIn(Form):
    name: str = name_field()
    sessions: int = Field(gt=0, le=500)
    price: Decimal = price_field()


class PTPackageChange(Form):
    name: str | None = name_field(None)
    sessions: int | None = Field(None, gt=0, le=500)
    price: Decimal | None = price_field(None)
    is_active: bool | None = None  # send true to switch a package back on


class PTPackageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    sessions: int
    price: Decimal
    is_active: bool


@router.get("/pt-packages", response_model=list[PTPackageOut])
def list_pt_packages(
    include_inactive: bool = Query(False, description="Also show packages that are switched off"),
    _: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[PTPackage]:
    """PT packages on sale. Any logged-in user can read this."""
    query = select(PTPackage).order_by(PTPackage.sessions, PTPackage.id)
    if not include_inactive:
        query = query.where(PTPackage.is_active.is_(True))
    return list(session.scalars(query))


@router.post("/pt-packages", response_model=PTPackageOut, status_code=status.HTTP_201_CREATED)
def create_pt_package(
    body: PTPackageIn, _: User = Depends(require_admin), session: Session = Depends(get_session)
) -> PTPackage:
    """Add a PT package (admin only)."""
    check_name_is_free(session, PTPackage, body.name)
    return save(session, PTPackage(**body.model_dump()))


@router.patch("/pt-packages/{package_id}", response_model=PTPackageOut)
def change_pt_package(
    package_id: int,
    body: PTPackageChange,
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
) -> PTPackage:
    """Change a PT package (admin only). Only the fields you send change."""
    package = get_or_404(session, PTPackage, package_id)
    if body.name is not None:
        check_name_is_free(session, PTPackage, body.name, except_id=package_id)
    apply_changes(package, body)
    return save(session, package)


@router.delete("/pt-packages/{package_id}", status_code=status.HTTP_204_NO_CONTENT)
def switch_off_pt_package(
    package_id: int, _: User = Depends(require_admin), session: Session = Depends(get_session)
) -> Response:
    """Take a PT package off sale (admin only). Switched off, not deleted."""
    package = get_or_404(session, PTPackage, package_id)
    package.is_active = False
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
