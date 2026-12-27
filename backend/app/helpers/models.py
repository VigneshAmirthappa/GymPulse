"""The GymPulse data model: one Python class per database table.

Each class describes a table; each `Mapped[...]` line is a column.
Alembic reads these classes to create the tables (see alembic/versions/).
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Gives every index and constraint a predictable name, so migrations stay tidy.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# Money is stored as an exact decimal (never float): up to 99,999,999.99.
Money = Numeric(10, 2)


class Base(DeclarativeBase):
    """Parent class of all models. Its metadata is the list of all tables."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def created_at_column() -> Mapped[datetime]:
    """A 'created at' timestamp that the database fills in by itself."""
    return mapped_column(DateTime(timezone=True), server_default=func.now())


# --- Gym setup -------------------------------------------------------------


class Branch(Base):
    """One gym location. The spec allows 1 to 20 branches."""

    __tablename__ = "branches"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    city: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = created_at_column()

    members: Mapped[list["Member"]] = relationship(back_populates="branch")


class User(Base):
    """Someone who logs in: the admin (all branches) or a branch manager."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'manager')", name="role"),
        # A manager must belong to a branch; the admin sees all, so has none.
        CheckConstraint(
            "(role = 'admin' AND branch_id IS NULL) OR (role = 'manager' AND branch_id IS NOT NULL)",
            name="branch_matches_role",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    full_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))  # never the password itself
    role: Mapped[str] = mapped_column(String(20))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = created_at_column()


class Plan(Base):
    """A membership plan, e.g. 'Quarterly': 3 months for ₹6,000 with 10 freeze days."""

    __tablename__ = "plans"
    __table_args__ = (
        CheckConstraint("duration_months > 0", name="duration_positive"),
        CheckConstraint("price >= 0", name="price_not_negative"),
        CheckConstraint("freeze_days >= 0", name="freeze_days_not_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    duration_months: Mapped[int]
    price: Mapped[Decimal] = mapped_column(Money)
    freeze_days: Mapped[int] = mapped_column(default=0)
    is_active: Mapped[bool] = mapped_column(default=True)


class PTPackage(Base):
    """A personal-training package, e.g. 12 sessions for ₹9,000."""

    __tablename__ = "pt_packages"
    __table_args__ = (
        CheckConstraint("sessions > 0", name="sessions_positive"),
        CheckConstraint("price >= 0", name="price_not_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    sessions: Mapped[int]
    price: Mapped[Decimal] = mapped_column(Money)
    is_active: Mapped[bool] = mapped_column(default=True)


# --- Members and money ------------------------------------------------------


class Upload(Base):
    """One saved file of members or payments, so it can be listed and deleted again.

    The file itself is not kept, only its name and what was saved from it.
    """

    __tablename__ = "uploads"
    __table_args__ = (CheckConstraint("kind IN ('members', 'payments')", name="kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    row_count: Mapped[int]  # how many rows were saved
    # Payments only: member id -> their expiry date, plan and PT before this file.
    # Deleting the file puts these back.
    members_before: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = created_at_column()

    branch: Mapped[Branch] = relationship(lazy="selectin")  # selectin: get all branches in one query

    @property
    def branch_name(self) -> str:
        return self.branch.name


class Member(Base):
    """A gym member at one branch, with their current plan and churn risk."""

    __tablename__ = "members"
    __table_args__ = (
        CheckConstraint("churn_risk IN ('low', 'medium', 'high')", name="churn_risk"),
        CheckConstraint("expiry_date >= join_date", name="expiry_after_join"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(255))
    join_date: Mapped[date] = mapped_column(Date)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id"))
    expiry_date: Mapped[date] = mapped_column(Date, index=True)
    last_visit_date: Mapped[date | None] = mapped_column(Date)
    # PT flag: does the member currently have personal training?
    has_pt: Mapped[bool] = mapped_column(default=False)
    pt_package_id: Mapped[int | None] = mapped_column(ForeignKey("pt_packages.id"))
    # Filled in by the churn model (milestone M3); empty until then.
    churn_risk: Mapped[str | None] = mapped_column(String(10))
    churn_score: Mapped[float | None]
    # The file this member came from; empty if they did not come from a file.
    upload_id: Mapped[int | None] = mapped_column(ForeignKey("uploads.id"), index=True)
    created_at: Mapped[datetime] = created_at_column()

    branch: Mapped[Branch] = relationship(back_populates="members")
    payments: Mapped[list["Payment"]] = relationship(back_populates="member")

    @property
    def branch_name(self) -> str:
        return self.branch.name


class Payment(Base):
    """Money received: either a membership payment or a PT payment."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("kind IN ('membership', 'pt')", name="kind"),
        CheckConstraint("amount > 0", name="amount_positive"),
        # A membership payment names a plan; a PT payment names a PT package.
        CheckConstraint(
            "(kind = 'membership' AND plan_id IS NOT NULL) OR (kind = 'pt' AND pt_package_id IS NOT NULL)",
            name="kind_matches_item",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), index=True)
    # Stored here too, so revenue per branch needs no join through members.
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id"))
    pt_package_id: Mapped[int | None] = mapped_column(ForeignKey("pt_packages.id"))
    amount: Mapped[Decimal] = mapped_column(Money)
    paid_on: Mapped[date] = mapped_column(Date, index=True)
    # The file this payment came from; empty if it did not come from a file.
    upload_id: Mapped[int | None] = mapped_column(ForeignKey("uploads.id"), index=True)
    created_at: Mapped[datetime] = created_at_column()

    member: Mapped[Member] = relationship(back_populates="payments")


class RevenueTarget(Base):
    """The admin's revenue goal for one branch for one quarter (target planner)."""

    __tablename__ = "revenue_targets"
    __table_args__ = (
        UniqueConstraint("branch_id", "quarter_start"),
        CheckConstraint("target_amount > 0", name="target_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"))
    quarter_start: Mapped[date] = mapped_column(Date)  # e.g. 2027-01-01 for Jan–Mar
    target_amount: Mapped[Decimal] = mapped_column(Money)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created_at_column()


# --- AI campaigns ------------------------------------------------------------


class Campaign(Base):
    """One run of the AI renewal team for a branch (milestone M7)."""

    __tablename__ = "campaigns"
    __table_args__ = (
        CheckConstraint("campaign_type IN ('renewal', 'pt', 'upgrade')", name="campaign_type"),
        CheckConstraint("status IN ('draft', 'approved', 'sent')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"))
    campaign_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created_at_column()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    drafts: Mapped[list["CampaignDraft"]] = relationship(back_populates="campaign", order_by="CampaignDraft.id")
    branch: Mapped[Branch] = relationship(lazy="selectin")  # selectin: get all branches in one query

    @property
    def branch_name(self) -> str:
        return self.branch.name


class CampaignDraft(Base):
    """One AI-written message for one member. A person approves it before 'sent'."""

    __tablename__ = "campaign_drafts"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'approved', 'rejected', 'sent')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()

    campaign: Mapped[Campaign] = relationship(back_populates="drafts")
    member: Mapped[Member] = relationship(lazy="selectin")  # selectin: get all members in one query

    @property
    def member_name(self) -> str:
        return self.member.full_name
