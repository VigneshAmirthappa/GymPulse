"""The MCP server: the one safe door between AI agents and the gym's data.

MCP (Model Context Protocol) is a standard way to give tools to an AI. A tool is
a normal Python function that the AI may call. The AI never touches the database:
it can only call the tools in this file.

How a call works:
1. The agent connects to /mcp and sends the user's login token, the same token
   as the API uses. No token, or a fake or expired one: 401, no tool runs.
2. The tool reads the user from that token, never from what the AI says.
3. The tool checks the branch. A manager only gets their own branch.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import HTTPException
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.auth import allowed_branch_id, user_from_token
from app.connection.database import engine
from app.helpers.models import Branch, Campaign, CampaignDraft, Member, Payment, Plan, PTPackage, User
from app.management.dashboard import KPIs, count_members, get_today, kpis, revenue_between
from app.ml.forecast import RevenueForecast, revenue_forecast
from app.ml.planner import PlanOut, target_plan
from app.rag import store


def check_token(token: str) -> AccessToken | None:
    """Return the token's details if the login is good, or None if it is not."""
    with Session(engine) as session:
        try:
            user = user_from_token(token, session)
        except HTTPException:
            return None
        return AccessToken(token=token, client_id=str(user.id), scopes=[])


class LoginCheck(TokenVerifier):
    """The MCP server calls this on every request. None means 401."""

    async def verify_token(self, token: str) -> AccessToken | None:
        # The database check is normal (not async) code, so it runs in its own thread.
        return await run_in_threadpool(check_token, token)


mcp = MCPServer(
    "GymPulse",
    instructions="Tools to read a gym's data and save message drafts. Money is in Indian rupees.",
    token_verifier=LoginCheck(),
    # Who gives out the tokens: our own API (POST /auth/login). issuer_url is required, but only a label here.
    auth=AuthSettings(issuer_url="http://localhost:8000", resource_server_url=None),
    log_level=None,  # keep the API's own log settings
)


@contextmanager
def logged_in_user() -> Iterator[tuple[User, Session]]:
    """Give a tool the logged-in user and a database session.

    Every tool that reads the database starts with `with logged_in_user() as (user, session):`.
    Our API code refuses things with HTTPException. The AI can't read that,
    so it is turned into a ToolError: the AI then sees the reason.
    """
    try:
        with Session(engine) as session:
            yield user_from_token(get_access_token().token, session), session
    except HTTPException as error:
        raise ToolError(error.detail) from None


def find_branch(user: User, branch_id: int | None, session: Session) -> tuple[int | None, str]:
    """The branch this user may see, as (id, name). The id is None for all branches together."""
    allowed_id = allowed_branch_id(user, branch_id)  # a manager asking for another branch stops here
    if allowed_id is None:
        return None, "All branches"
    branch = session.get(Branch, allowed_id)
    if branch is None:
        raise ToolError(f"There is no branch {allowed_id}")
    return branch.id, branch.name


# --- Tool 1: the main numbers ------------------------------------------------


class BranchSummary(KPIs):
    """The 4 dashboard numbers, with the branch name."""

    branch_name: str


@mcp.tool()
def get_branch_summary(branch_id: int | None = None) -> BranchSummary:
    """Get the main numbers of a gym branch today: active members, revenue this month,
    members whose membership ends in the next 7 days, and members at high risk of leaving.

    Leave branch_id empty for all branches together (admin), or the manager's own branch.
    """
    with logged_in_user() as (user, session):
        allowed_id, branch_name = find_branch(user, branch_id, session)
        numbers = kpis(branch_id=allowed_id, user=user, session=session, today=get_today())
        return BranchSummary(branch_name=branch_name, **numbers.model_dump())


# --- Tool 2: members whose membership ends soon ------------------------------

MOST_MEMBERS = 50  # a very long list would confuse the AI


class ExpiringMember(BaseModel):
    member_id: int
    full_name: str
    branch_id: int
    expiry_date: date
    has_pt: bool
    churn_risk: str | None  # low, medium or high (None = not scored yet)


class ExpiringMembers(BaseModel):
    branch_name: str
    total: int  # how many there are; can be more than the members listed
    members: list[ExpiringMember]


@mcp.tool()
def get_expiring_members(
    branch_id: int | None = None,
    days: Annotated[int, Field(ge=0, le=365)] = 7,
    churn_risk: Literal["low", "medium", "high"] | None = None,
) -> ExpiringMembers:
    """List active members whose membership ends within the next `days` days, soonest first.
    Only for memberships that end soon. To count or list everyone at risk of leaving, use
    get_branch_summary or find_members instead.
    churn_risk keeps only those ending soon who also have that risk of leaving.

    At most 50 members are listed; `total` says how many there are.
    Leave branch_id empty for all branches together (admin), or the manager's own branch.
    """
    with logged_in_user() as (user, session):
        allowed_id, branch_name = find_branch(user, branch_id, session)
        today = get_today()
        conditions = [Member.expiry_date.between(today, today + timedelta(days=days))]
        if churn_risk is not None:
            conditions.append(Member.churn_risk == churn_risk)

        query = select(Member).where(*conditions).order_by(Member.expiry_date, Member.id).limit(MOST_MEMBERS)
        if allowed_id is not None:
            query = query.where(Member.branch_id == allowed_id)

        members = [
            ExpiringMember(
                member_id=member.id,
                full_name=member.full_name,
                branch_id=member.branch_id,
                expiry_date=member.expiry_date,
                has_pt=member.has_pt,
                churn_risk=member.churn_risk,
            )
            for member in session.scalars(query)
        ]
        total = count_members(session, allowed_id, *conditions)
        return ExpiringMembers(branch_name=branch_name, total=total, members=members)


# --- Tool 3: one member ------------------------------------------------------


class PaymentInfo(BaseModel):
    paid_on: date
    kind: str  # membership or pt (personal training)
    amount: Decimal


class MemberProfile(BaseModel):
    """What the AI may know about a member. No phone or email: it does not need them."""

    member_id: int
    full_name: str
    branch_name: str
    is_active: bool  # the membership has not ended yet
    join_date: date
    expiry_date: date
    last_visit_date: date | None
    plan_name: str | None
    has_pt: bool
    pt_package_name: str | None
    churn_risk: str | None  # low, medium or high (None = not scored yet)
    churn_score: float | None  # chance of leaving, 0 to 1
    last_payments: list[PaymentInfo]


@mcp.tool()
def get_member_profile(member_id: int) -> MemberProfile:
    """Get the details of one member: plan, dates, last visit, personal training (PT),
    risk of leaving, and their last 5 payments, newest first.

    member_id comes from another tool, such as get_expiring_members.
    """
    with logged_in_user() as (user, session):
        member = session.get(Member, member_id)
        # Same message for "does not exist" and "in another branch", so a manager
        # can't find out which members other branches have.
        if member is None or (user.role != "admin" and member.branch_id != user.branch_id):
            raise ToolError(f"There is no member {member_id} that you can see")

        plan = session.get(Plan, member.plan_id) if member.plan_id else None
        pt_package = session.get(PTPackage, member.pt_package_id) if member.pt_package_id else None
        payments = session.scalars(
            select(Payment)
            .where(Payment.member_id == member.id)
            .order_by(Payment.paid_on.desc(), Payment.id.desc())
            .limit(5)
        )
        return MemberProfile(
            member_id=member.id,
            full_name=member.full_name,
            branch_name=member.branch.name,
            is_active=member.expiry_date >= get_today(),
            join_date=member.join_date,
            expiry_date=member.expiry_date,
            last_visit_date=member.last_visit_date,
            plan_name=plan.name if plan else None,
            has_pt=member.has_pt,
            pt_package_name=pt_package.name if pt_package else None,
            churn_risk=member.churn_risk,
            churn_score=member.churn_score,
            last_payments=[
                PaymentInfo(paid_on=payment.paid_on, kind=payment.kind, amount=payment.amount)
                for payment in payments
            ],
        )


# --- Tool 4: money already received ------------------------------------------


class Revenue(BaseModel):
    branch_id: int | None  # None = all branches
    branch_name: str
    start_date: date
    end_date: date
    revenue: Decimal


@mcp.tool()
def get_revenue(
    branch_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> Revenue:
    """Get the money already received between two dates (both days included),
    memberships and personal training together. For future money, use forecast_revenue.

    Dates look like 2026-12-31. An empty end_date means today. An empty start_date
    means the 1st of the month of end_date. So with no dates: this month so far.
    Leave branch_id empty for all branches together (admin), or the manager's own branch.
    """
    with logged_in_user() as (user, session):
        allowed_id, branch_name = find_branch(user, branch_id, session)
        end = end_date or get_today()
        start = start_date or end.replace(day=1)
        if start > end:
            raise ToolError(f"start_date ({start}) must not be after end_date ({end})")
        return Revenue(
            branch_id=allowed_id,
            branch_name=branch_name,
            start_date=start,
            end_date=end,
            revenue=revenue_between(session, allowed_id, start, end),
        )


# --- Tool 5: money expected --------------------------------------------------


@mcp.tool()
def forecast_revenue(branch_id: int | None = None) -> RevenueForecast:
    """Get the revenue expected each month up to the end of next quarter, and next quarter's
    total. `guess` is the most likely amount; the real one should fall between `low` and `high`.

    Leave branch_id empty for the whole gym (admin), or the manager's own branch.
    """
    with logged_in_user() as (user, session):
        allowed_id, _ = find_branch(user, branch_id, session)
        return RevenueForecast(**revenue_forecast(branch_id=allowed_id, user=user))


# --- Tool 6: how to reach the goal -------------------------------------------

Share = Annotated[float | None, Field(ge=0, le=100, allow_inf_nan=False)]


@mcp.tool()
def plan_revenue_target(
    branch_id: int | None = None,
    renewals: Share = None,
    new_members: Share = None,
    pt: Share = None,
    upgrades: Share = None,
) -> PlanOut:
    """Compare a branch's revenue goal for next quarter with the forecast. If the forecast is
    too low, get a plan to close the gap. This only calculates: it does not change the goal.

    branch_id is required for the admin; a manager can leave it empty.
    The other 4 are shares of the gap, e.g. renewals=50 and pt=50. Leave all 4 empty for the
    usual mix (40 / 30 / 15 / 15). If you fill in any of them, the empty ones count as 0.
    """
    with logged_in_user() as (user, session):
        return PlanOut(**target_plan(
            branch_id=branch_id,
            renewals=renewals,
            new_members=new_members,
            pt=pt,
            upgrades=upgrades,
            user=user,
            session=session,
            today=get_today(),
        ))


# --- Tool 7: the gym rules ---------------------------------------------------


class RuleMatch(BaseModel):
    text: str
    section: str
    page: int     # the page in the rules PDF
    score: float  # closer to 1 = closer in meaning to the question


@mcp.tool()
def search_rules(
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)],
) -> list[RuleMatch]:
    """Search the gym rules (freezing, refunds, guests, opening hours ...) by meaning.

    Returns the 5 closest pieces of the rules, best first. They are the closest, but may still
    not answer the question: if they don't, say so. Name the section when you use a rule.
    """
    # No logged_in_user() here: the rules are the same for every user, and LoginCheck
    # has already refused anyone who is not logged in.
    try:
        matches = store.search_rules(question)
    except store.AINotAvailable as error:
        raise ToolError(str(error)) from None
    if not matches:
        raise ToolError("No gym rules yet: the admin has to upload the rules PDF first")
    return [RuleMatch(**match) for match in matches]


# --- Tool 8: save the messages the AI wrote ----------------------------------


class DraftMessage(BaseModel):
    member_id: int
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class SavedCampaign(BaseModel):
    campaign_id: int
    branch_name: str
    status: str  # always "draft": a person has to approve it
    drafts_saved: int


@mcp.tool()
def save_campaign_drafts(
    campaign_type: Literal["renewal", "pt", "upgrade"],
    messages: Annotated[list[DraftMessage], Field(min_length=1, max_length=MOST_MEMBERS)],
    branch_id: int | None = None,
) -> SavedCampaign:
    """Save messages you wrote for members as a new campaign, for a person to approve.
    Nothing is sent. Each call makes a new campaign, so put all messages in one call.

    One message per member, at most 50, and all members must be in the same branch.
    branch_id is required for the admin; a manager can leave it empty.
    """
    with logged_in_user() as (user, session):
        allowed_id, branch_name = find_branch(user, branch_id, session)
        if allowed_id is None:
            raise ToolError("Pick a branch: a campaign belongs to one branch")

        member_ids = [draft.member_id for draft in messages]
        if len(set(member_ids)) < len(member_ids):
            raise ToolError("Write only one message for each member")

        # Every member must be in this branch. If one is not, nothing is saved.
        in_branch = set(session.scalars(
            select(Member.id).where(Member.id.in_(member_ids), Member.branch_id == allowed_id)
        ))
        wrong_ids = [member_id for member_id in member_ids if member_id not in in_branch]
        if wrong_ids:
            raise ToolError(f"Nothing was saved. These members are not in {branch_name}: {wrong_ids}")

        # The status is set here, not by the AI: it cannot approve its own messages.
        campaign = Campaign(
            branch_id=allowed_id,
            campaign_type=campaign_type,
            status="draft",
            created_by=user.id,
            drafts=[
                CampaignDraft(member_id=draft.member_id, message=draft.message, status="draft")
                for draft in messages
            ],
        )
        session.add(campaign)
        session.commit()
        return SavedCampaign(
            campaign_id=campaign.id,
            branch_name=branch_name,
            status=campaign.status,
            drafts_saved=len(messages),
        )


# --- Tool 9: note that a campaign was sent -----------------------------------


class SentCampaign(BaseModel):
    campaign_id: int
    status: str
    sent_at: datetime
    messages_sent: int  # rejected messages are not counted


@mcp.tool()
def mark_campaign_sent(campaign_id: int) -> SentCampaign:
    """Note that a campaign was sent. This does not send anything itself.

    It only works if a person has approved the campaign. You cannot approve it yourself.
    Approved messages become "sent"; rejected ones stay rejected.
    """
    with logged_in_user() as (user, session):
        # with_for_update locks the campaign, so two calls at the same moment take turns.
        campaign = session.get(Campaign, campaign_id, with_for_update=True)
        # Same message for "does not exist" and "in another branch", as in get_member_profile.
        if campaign is None or (user.role != "admin" and campaign.branch_id != user.branch_id):
            raise ToolError(f"There is no campaign {campaign_id} that you can see")
        if campaign.status == "sent":
            raise ToolError(f"Campaign {campaign_id} was already marked as sent")
        if campaign.status != "approved":
            raise ToolError(f"Campaign {campaign_id} is not approved yet: a person has to approve it first")

        # Check the messages too: each one must be approved by someone, or rejected.
        to_send = [draft for draft in campaign.drafts if draft.status == "approved" and draft.approved_by]
        rejected = [draft for draft in campaign.drafts if draft.status == "rejected"]
        if len(to_send) + len(rejected) < len(campaign.drafts):
            raise ToolError(f"Campaign {campaign_id} still has messages that nobody has approved or rejected")
        if not to_send:
            raise ToolError(f"Campaign {campaign_id} has no approved messages")

        sent_at = datetime.now(UTC)
        campaign.status = "sent"
        campaign.sent_at = sent_at
        for draft in to_send:
            draft.status = "sent"
        session.commit()
        return SentCampaign(
            campaign_id=campaign_id, status="sent", sent_at=sent_at, messages_sent=len(to_send)
        )


# --- Tool 10: the branches and their ids (issue #17) -------------------------


class BranchInfo(BaseModel):
    branch_id: int
    branch_name: str


@mcp.tool()
def list_branches() -> list[BranchInfo]:
    """List the branches this user may see, with the branch_id that the other tools need.

    The admin gets every branch, a manager only their own.
    """
    with logged_in_user() as (user, session):
        query = select(Branch).order_by(Branch.id)
        if user.role != "admin":
            query = query.where(Branch.id == user.branch_id)
        return [BranchInfo(branch_id=branch.id, branch_name=branch.name) for branch in session.scalars(query)]


# --- Tool 11: find members by name or risk (issue #17) -----------------------


class FoundMember(BaseModel):
    member_id: int
    full_name: str
    branch_name: str
    is_active: bool  # the membership has not ended yet
    expiry_date: date
    churn_risk: str | None  # low, medium or high (None = not scored yet)


class FoundMembers(BaseModel):
    branch_name: str
    total: int  # how many there are; can be more than the members listed
    members: list[FoundMember]


@mcp.tool()
def find_members(
    name: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)] = None,
    churn_risk: Literal["low", "medium", "high"] | None = None,
    branch_id: int | None = None,
) -> FoundMembers:
    """Find members by name, by their risk of leaving, or both. Give at least one of the two.

    name can be a part of the name; capital letters don't matter. A name alone also finds members
    whose membership has ended. With churn_risk, only active members are listed, highest risk first.
    At most 50 members are listed; `total` says how many there are.
    Leave branch_id empty for all branches together (admin), or the manager's own branch.
    """
    with logged_in_user() as (user, session):
        allowed_id, branch_name = find_branch(user, branch_id, session)
        if name is None and churn_risk is None:
            raise ToolError("Give a name, a churn_risk, or both")
        today = get_today()

        conditions = []
        order = [Member.full_name, Member.id]
        if name is not None:
            # autoescape: a % or _ in the name is a normal character, not "match anything"
            conditions.append(Member.full_name.icontains(name, autoescape=True))
        if churn_risk is not None:
            # The same members as high_risk_members on the dashboard: active ones only
            conditions += [Member.churn_risk == churn_risk, Member.expiry_date >= today]
            order = [Member.churn_score.desc(), Member.id]

        query = select(Member).where(*conditions).order_by(*order).limit(MOST_MEMBERS)
        if allowed_id is not None:
            query = query.where(Member.branch_id == allowed_id)

        members = [
            FoundMember(
                member_id=member.id,
                full_name=member.full_name,
                branch_name=member.branch.name,
                is_active=member.expiry_date >= today,
                expiry_date=member.expiry_date,
                churn_risk=member.churn_risk,
            )
            for member in session.scalars(query)
        ]
        total = count_members(session, allowed_id, *conditions)
        return FoundMembers(branch_name=branch_name, total=total, members=members)
