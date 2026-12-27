"""The chat API: POST /chat sends a message through the graph (issues #16 and #17)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, StringConstraints

from app.ai_agent.data_agent import DataNotAvailable
from app.ai_agent.graph import ChatContext, ChatPath, chat_graph
from app.auth.auth import bearer, get_current_user
from app.rag.answer import NoRules, Source
from app.rag.store import AINotAvailable

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatMessage(BaseModel):
    # strip_whitespace: a message of only spaces counts as empty
    # The input guard stops a message over 500 characters. 5000 only keeps huge texts away from the guard
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class ChatReply(BaseModel):
    path: ChatPath  # which path the router picked, or "blocked" if the input guard stopped the message
    answer: str
    sources: list[Source]  # the exact gym rules behind the answer; empty on the other paths
    campaign_id: int | None  # the saved messages that a person has to approve (see /campaigns)
    steps: list[str]  # what the assistant did, in order and in plain words


@router.post("", response_model=ChatReply, dependencies=[Depends(get_current_user)])
async def chat(
    body: ChatMessage, login: HTTPAuthorizationCredentials = Depends(bearer)
) -> ChatReply:
    """Ask the assistant anything about the gym. The router picks the right path."""
    try:
        # The data path uses the user's own token, so the tools show only what this user may see.
        result = await chat_graph.ainvoke(
            {"message": body.message}, context=ChatContext(token=login.credentials)
        )
    except NoRules as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
    except (AINotAvailable, DataNotAvailable) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None
    return ChatReply(
        path=result["path"],
        answer=result["answer"],
        sources=result.get("sources", []),
        campaign_id=result.get("campaign_id"),
        steps=result["steps"],
    )
