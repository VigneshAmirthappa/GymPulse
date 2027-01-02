"""The chat API: sends a message through the graph (issues #16, #17 and #27).

    POST /chat         waits until everything is done, and gives the whole reply at once
    POST /chat/stream  sends each step as soon as it is done, and the reply at the end
"""

import logging
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, StringConstraints

from app.ai_agent.data_agent import DataNotAvailable
from app.ai_agent.graph import ChatContext, ChatPath, ChatState, chat_graph
from app.auth.auth import get_current_user, get_login
from app.rag.answer import NoRules, Source
from app.rag.store import AINotAvailable

router = APIRouter(prefix="/chat", tags=["chat"])
logger = logging.getLogger("uvicorn.error")  # shows in the API's own log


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


# --- The 3 kinds of lines that /chat/stream sends ------------------------------


class StepLine(BaseModel):
    type: Literal["step"] = "step"
    step: str  # what the assistant just did


class ReplyLine(BaseModel):
    type: Literal["reply"] = "reply"
    reply: ChatReply  # the same reply as POST /chat; always the last line


class ErrorLine(BaseModel):
    type: Literal["error"] = "error"
    detail: str  # what went wrong; then there is no reply


def make_reply(result: ChatState) -> ChatReply:
    """Turn the graph's finished box of information into the reply for the user."""
    return ChatReply(
        path=result["path"],
        answer=result["answer"],
        sources=result.get("sources", []),
        campaign_id=result.get("campaign_id"),
        steps=result["steps"],
    )


async def stream_lines(message: str, token: str) -> AsyncIterator[str]:
    """Run the graph, and give one line of JSON for each step, then one for the reply."""
    result: ChatState = {}
    try:
        # "updates": what one step just added. "values": the whole box of information so far.
        async for mode, data in chat_graph.astream(
            {"message": message}, context=ChatContext(token=token), stream_mode=["updates", "values"]
        ):
            if mode == "values":
                result = data  # the last one is the finished box
                continue
            for added in data.values():
                for step in added.get("steps", []):  # a fixed answer adds no step
                    yield StepLine(step=step).model_dump_json() + "\n"
        line = ReplyLine(reply=make_reply(result))
    except (NoRules, AINotAvailable, DataNotAvailable) as error:
        line = ErrorLine(detail=str(error))
    except Exception:  # the details go to the log only, never to the user
        logger.exception("The chat stream failed")
        line = ErrorLine(detail="Something went wrong. Please try again")
    yield line.model_dump_json() + "\n"


@router.post("", response_model=ChatReply, dependencies=[Depends(get_current_user)])
async def chat(
    body: ChatMessage, login: HTTPAuthorizationCredentials = Depends(get_login)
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
    return make_reply(result)


@router.post(
    "/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}, "description": "One JSON object on each line"}},
    dependencies=[Depends(get_current_user)],
)
async def chat_stream(
    body: ChatMessage, login: HTTPAuthorizationCredentials = Depends(get_login)
) -> StreamingResponse:
    """The same as POST /chat, but each step is sent as soon as it is done.

    The status is already sent when the first step starts, so it is 200 even if a later step fails.
    A failure is a line of its own: {"type": "error", "detail": "..."}."""
    lines = stream_lines(body.message, login.credentials)
    # Cache-Control and X-Accel-Buffering: nothing on the way may save up the lines
    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(lines, media_type="application/x-ndjson", headers=headers)
