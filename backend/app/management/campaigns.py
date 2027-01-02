"""The campaigns API: a person checks the messages the AI wrote (issue #20).

A campaign is a group of messages. A draft is one message, for one member.

    1. POST  /campaigns/run                     ask the AI team to write messages
    2. GET   /campaigns                         read the messages
    3. PATCH /campaigns/{id}/drafts/{draft_id}  change, approve or reject one message
    4. POST  /campaigns/{id}/sent               say "I have sent the approved messages"

GymPulse sends nothing itself. The AI has no tool for approving, so only a person can do it.
"""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.auth.auth import allowed_branch_id, get_current_user, get_login
from app.connection.database import get_session
from app.guards.output_guard import hide_contacts
from app.helpers.models import Branch, Campaign, CampaignDraft, User
from app.multi_agent.renewal_team import run_renewal_team
from app.multi_agent.renewal_tools import CampaignType
from app.rag.store import AINotAvailable

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


class DraftOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # lets FastAPI fill this in from a database row

    id: int
    member_id: int
    member_name: str
    message: str
    status: str  # draft, approved, rejected or sent
    approved_by: int | None  # the id of the user who approved it


class CampaignOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    branch_id: int
    branch_name: str
    campaign_type: str  # renewal, pt or upgrade
    status: str  # draft, approved (every message is checked) or sent
    created_at: datetime
    sent_at: datetime | None
    drafts: list[DraftOut]


class DraftChange(BaseModel):
    """A new text, a decision, or both."""

    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)] | None = None
    decision: Literal["approved", "rejected"] | None = None


class TeamRequest(BaseModel):
    """What the AI team should write, and for which branch."""

    branch_id: int
    campaign_type: CampaignType


class TeamResult(BaseModel):
    campaign_id: int | None  # the saved messages; None = nothing was saved
    answer: str  # what the team says, such as why it wrote nothing


# The request in words, because the team reads plain text
TEAM_REQUESTS = {
    "renewal": "Write renewal messages",
    "pt": "Write messages that suggest personal training",
    "upgrade": "Write messages that suggest a longer plan",
}


class NotApproved(Exception):
    """A person still has to approve something, so the campaign cannot be marked as sent."""


def set_as_sent(campaign: Campaign) -> int:
    """Change an approved campaign to "sent". Returns how many messages were sent.

    The MCP tool mark_campaign_sent uses this too, so the safety checks are only in one place."""
    if campaign.status != "approved":
        raise NotApproved(f"Campaign {campaign.id} is not approved yet: a person has to approve it first")

    # Check the messages too: each one must be approved by someone, or rejected.
    to_send = [draft for draft in campaign.drafts if draft.status == "approved" and draft.approved_by]
    rejected = [draft for draft in campaign.drafts if draft.status == "rejected"]
    if len(to_send) + len(rejected) < len(campaign.drafts):
        raise NotApproved(f"Campaign {campaign.id} still has messages that nobody has approved or rejected")
    if not to_send:
        raise NotApproved(f"Campaign {campaign.id} has no approved messages")

    campaign.status = "sent"
    campaign.sent_at = datetime.now(UTC)
    for draft in to_send:
        draft.status = "sent"
    return len(to_send)


def find_unsent_campaign(campaign_id: int, user: User, session: Session, lock: bool = False) -> Campaign:
    """Get a campaign that this user may change. lock=True: nobody else can change it until we are done."""
    campaign = session.get(Campaign, campaign_id, with_for_update=lock)
    # Same error for "does not exist" and "in another branch", so nobody can find out which ids exist.
    if campaign is None or (user.role != "admin" and campaign.branch_id != user.branch_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"There is no campaign {campaign_id} that you can see")
    if campaign.status == "sent":
        raise HTTPException(status.HTTP_409_CONFLICT, "This campaign was already sent")
    return campaign


def delete_older_unsent(new_campaign_id: int, session: Session) -> None:
    """Delete the older campaigns of the same branch and kind, so a member is not in the list twice.
    Campaigns that were sent stay: they show what the members received."""
    new = session.get(Campaign, new_campaign_id)
    older = select(Campaign.id).where(
        Campaign.branch_id == new.branch_id,
        Campaign.campaign_type == new.campaign_type,
        Campaign.status != "sent",
        Campaign.id < new.id,
    )
    # with_for_update: nobody can approve them or mark them as sent while we delete
    older_ids = session.scalars(older.with_for_update()).all()
    # The messages first, because they point to their campaign
    session.execute(delete(CampaignDraft).where(CampaignDraft.campaign_id.in_(older_ids)))
    session.execute(delete(Campaign).where(Campaign.id.in_(older_ids)))
    session.commit()


@router.post("/run", response_model=TeamResult)
async def run_team(
    body: TeamRequest,
    user: User = Depends(get_current_user),
    login: HTTPAuthorizationCredentials = Depends(get_login),
    session: Session = Depends(get_session),
):
    """Ask the AI team to write messages to members whose membership ends in the next 7 days.
    They are saved as drafts, for a person to check, and replace the older messages of the same branch
    and kind that were not sent. This uses the paid AI, and can take a minute or more."""
    branch = session.get(Branch, allowed_branch_id(user, body.branch_id))
    if branch is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"There is no branch {body.branch_id}")

    request = (
        f"{TEAM_REQUESTS[body.campaign_type]} to the members of the {branch.name} branch "
        "whose membership ends in the next 7 days."
    )
    try:
        # The team uses the user's own login, so a manager only reaches their own branch
        answer, campaign_id = await run_renewal_team(request, login.credentials)
    except AINotAvailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None

    # Only now, so the older messages stay when the team fails or finds no members
    if campaign_id is not None:
        delete_older_unsent(campaign_id, session)
    return TeamResult(campaign_id=campaign_id, answer=hide_contacts(answer))


@router.get("", response_model=list[CampaignOut])
def list_campaigns(
    branch_id: int | None = Query(None, description="Admin: pick a branch, or leave empty for all"),
    campaign_status: Literal["draft", "approved", "sent"] | None = Query(None, alias="status"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """List campaigns with their messages, newest first. Managers only see their own branch."""
    query = select(Campaign).order_by(Campaign.id.desc()).limit(limit).offset(offset)
    branch = allowed_branch_id(user, branch_id)
    if branch is not None:
        query = query.where(Campaign.branch_id == branch)
    if campaign_status is not None:
        query = query.where(Campaign.status == campaign_status)
    return session.scalars(query).all()


@router.patch("/{campaign_id}/drafts/{draft_id}", response_model=CampaignOut)
def change_draft(
    campaign_id: int,
    draft_id: int,
    change: DraftChange,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Change, approve or reject one message."""
    if change.message is None and change.decision is None:
        raise HTTPException(422, "Give a message, a decision, or both")  # 422 = the request is not valid

    campaign = find_unsent_campaign(campaign_id, user, session, lock=True)
    draft = session.get(CampaignDraft, draft_id)
    if draft is None or draft.campaign_id != campaign.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Campaign {campaign_id} has no message {draft_id}")

    # 1. Change the message. A new text without a decision goes back to "draft": it needs a new approval.
    if change.message is not None:
        draft.message = change.message
    draft.status = change.decision or "draft"

    # 2. Note who approved it, and when
    is_approved = draft.status == "approved"
    draft.approved_by = user.id if is_approved else None
    draft.approved_at = func.now() if is_approved else None

    # 3. The campaign is approved when no message is left to check, and at least one is approved
    statuses = [each.status for each in campaign.drafts]
    all_checked = "draft" not in statuses
    campaign.status = "approved" if all_checked and "approved" in statuses else "draft"
    session.commit()
    return campaign


@router.post("/{campaign_id}/sent", response_model=CampaignOut)
def mark_as_sent(
    campaign_id: int,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """You sent the approved messages yourself. This notes them as sent."""
    campaign = find_unsent_campaign(campaign_id, user, session, lock=True)
    try:
        set_as_sent(campaign)
    except NotApproved as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    session.commit()
    return campaign
