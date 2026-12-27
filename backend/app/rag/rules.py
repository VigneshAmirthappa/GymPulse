"""The API for the gym rules (issue #12).

POST   /rules/upload   the admin sends the rules PDF; it replaces the old rules
GET    /rules          which PDF is in use
DELETE /rules          deletes the rules; the assistant then has none to answer from

To ask a question about the rules, use the chat: POST /chat.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel

from app.auth.auth import require_admin
from app.management.member_import import read_upload
from app.rag.chunk import UnreadableRules, read_rules
from app.rag.store import AINotAvailable, delete_rules, save_chunks, saved_file

router = APIRouter(prefix="/rules", tags=["rules"])


class RulesSaved(BaseModel):
    chunks: int          # how many pieces we saved
    sections: list[str]  # the headings we found, so the admin can check that none is missing


class RulesFile(BaseModel):
    file_name: str | None  # None: saved before we kept the name
    uploaded_at: datetime | None


@router.get("", response_model=RulesFile | None, dependencies=[Depends(require_admin)])
def rules_file():
    """The rules PDF in use, or null if there is none."""
    return saved_file()


@router.delete("", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)])
def remove_rules() -> None:
    """Delete the rules. This cannot be undone, but the PDF can be uploaded again."""
    if not delete_rules():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The rules are already deleted")


@router.post(
    "/upload",
    response_model=RulesSaved,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],  # managers get 403
)
def upload_rules(file: UploadFile = File(..., description="The gym rules as a PDF")) -> RulesSaved:
    """Read the rules PDF and make it searchable. It replaces the old rules."""
    pdf_file = read_upload(file)  # refuses files over 5 MB
    try:
        chunks = read_rules(pdf_file)
    except UnreadableRules as error:
        # We stop before saving, so the old rules are still there.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from None

    try:
        save_chunks(chunks, file.filename or "rules.pdf")
    except AINotAvailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None

    # A long section has several chunks. dict.fromkeys keeps each heading once, in order.
    sections = list(dict.fromkeys(chunk.section for chunk in chunks if chunk.section))
    return RulesSaved(chunks=len(chunks), sections=sections)
