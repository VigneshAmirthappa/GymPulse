"""The chat API: POST /chat sends a message through the graph (issue #16)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, StringConstraints

from app.agents.graph import chat_graph
from app.agents.router import Path
from app.auth.auth import get_current_user
from app.rag.answer import NoRules, Source
from app.rag.store import AINotAvailable

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatMessage(BaseModel):
    # strip_whitespace: a message of only spaces counts as empty
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ChatReply(BaseModel):
    path: Path  # which path the router picked
    answer: str
    sources: list[Source]  # the exact gym rules behind the answer; empty on the other paths


@router.post("", response_model=ChatReply, dependencies=[Depends(get_current_user)])
def chat(body: ChatMessage) -> ChatReply:
    """Ask the assistant anything about the gym. The router picks the right path."""
    try:
        result = chat_graph.invoke({"message": body.message})
    except NoRules as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
    except AINotAvailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None
    return ChatReply(path=result["path"], answer=result["answer"], sources=result.get("sources", []))
