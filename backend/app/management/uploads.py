"""The saved files of members and payments: list them, or delete one.

    GET    /uploads?kind=members   the saved files, newest first
    DELETE /uploads/{upload_id}    deletes a file and everything that was saved from it

The gym rules PDF has its own addresses: see app/rag/rules.py.

Who: the admin for any branch; a manager for their own branch only.
"""

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.auth import allowed_branch_id, get_current_user
from app.connection.database import get_session
from app.helpers.models import Branch, Campaign, CampaignDraft, Member, Payment, Upload, User
from app.management.dashboard import get_today
from app.management.payment_import import remove_payments
from app.ml.retrain import learn_from_payments

router = APIRouter(prefix="/uploads", tags=["uploads"])


class UploadOut(BaseModel):
    id: int
    kind: str  # members / payments
    branch_id: int
    branch_name: str
    file_name: str
    row_count: int  # how many rows were saved
    created_at: datetime


def remove_members(upload: Upload, session: Session) -> None:
    """Delete the members of this file, and the AI messages written for them."""
    member_ids = select(Member.id).where(Member.upload_id == upload.id)

    # Their payments are money received, so we never delete those silently
    if session.scalar(select(Payment.id).where(Payment.member_id.in_(member_ids)).limit(1)):
        files = select(Upload.file_name).join(Payment, Payment.upload_id == Upload.id)
        names = session.scalars(files.where(Payment.member_id.in_(member_ids)).distinct()).all()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"These members have payments. Delete the payments file first: {', '.join(sorted(names))}",
        )

    messages = CampaignDraft.member_id.in_(member_ids)
    campaign_ids = session.scalars(select(CampaignDraft.campaign_id).where(messages).distinct()).all()
    session.execute(delete(CampaignDraft).where(messages).execution_options(synchronize_session=False))
    # A campaign without any message left has no use
    still_used = select(CampaignDraft.campaign_id)
    session.execute(
        delete(Campaign)
        .where(Campaign.id.in_(campaign_ids), Campaign.id.not_in(still_used))
        .execution_options(synchronize_session=False)
    )
    session.execute(delete(Member).where(Member.upload_id == upload.id))


@router.get("", response_model=list[UploadOut])
def list_uploads(
    kind: Literal["members", "payments"],
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """The saved files, newest first. A manager sees only those of their own branch."""
    uploads = select(Upload).where(Upload.kind == kind).order_by(Upload.id.desc())
    branch_id = allowed_branch_id(user, None)
    if branch_id is not None:
        uploads = uploads.where(Upload.branch_id == branch_id)
    return session.scalars(uploads).all()


@router.delete("/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_upload(
    upload_id: int,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> None:
    """Delete a file and everything that was saved from it. This cannot be undone."""
    branch_id = session.scalar(select(Upload.branch_id).where(Upload.id == upload_id))
    if branch_id is not None:
        allowed_branch_id(user, branch_id)  # managers: own branch only, else 403
        # Lock the branch, so nobody uploads payments to it, or deletes this file too, at the same time
        session.execute(select(Branch.id).where(Branch.id == branch_id).with_for_update())
    upload = session.get(Upload, upload_id)
    if upload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This file is already deleted")

    is_payments = upload.kind == "payments"
    if is_payments:
        remove_payments(upload, session, today)
    else:
        remove_members(upload, session)
    session.delete(upload)
    session.commit()

    if is_payments:  # the predictions must forget these payments
        background.add_task(learn_from_payments, session.get_bind(), today)
