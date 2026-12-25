"""The API for the gym rules (issues #12 and #13).

POST /rules/upload   the admin sends the rules PDF; it replaces the old rules
POST /rules/ask      anyone logged in asks a question; the answer comes with the exact rules
"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, StringConstraints

from app.auth.auth import get_current_user, require_admin
from app.management.member_import import read_upload
from app.rag.answer import NoRules, RuleAnswer, answer_question
from app.rag.chunk import UnreadableRules, read_rules
from app.rag.store import AINotAvailable, save_chunks

router = APIRouter(prefix="/rules", tags=["rules"])


class RulesSaved(BaseModel):
    chunks: int          # how many pieces we saved
    sections: list[str]  # the headings we found, so the admin can check that none is missing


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
        save_chunks(chunks)
    except AINotAvailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None

    # A long section has several chunks. dict.fromkeys keeps each heading once, in order.
    sections = list(dict.fromkeys(chunk.section for chunk in chunks if chunk.section))
    return RulesSaved(chunks=len(chunks), sections=sections)


class Question(BaseModel):
    # strip_whitespace: a question of only spaces counts as empty
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


@router.post("/ask", response_model=RuleAnswer, dependencies=[Depends(get_current_user)])
def ask_rules(body: Question) -> RuleAnswer:
    """Answer a question using only the gym rules."""
    try:
        return answer_question(body.question)
    except NoRules as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
    except AINotAvailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None
