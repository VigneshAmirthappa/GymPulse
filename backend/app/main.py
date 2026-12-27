from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.routing import Route

from app.ai_agent import chat
from app.auth import auth
from app.config import settings
from app.connection.database import check_database
from app.management import campaigns, dashboard, member_import, members, payment_import, setup, uploads
from app.mcp_server.server import mcp
from app.ml import churn, forecast, planner
from app.rag import rules

# The MCP server, as a small web app of its own. stateless_http: every call stands alone,
# so nothing is lost when the API restarts. json_response: plain JSON answers, no streaming.
mcp_app = mcp.streamable_http_app(stateless_http=True, json_response=True)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Keep the MCP server running for as long as the API runs."""
    async with mcp.session_manager.run():
        yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(auth.router)
app.include_router(members.router)
app.include_router(member_import.router)
app.include_router(payment_import.router)
app.include_router(uploads.router)
app.include_router(setup.router)
app.include_router(dashboard.router)
app.include_router(churn.router)
app.include_router(forecast.router)
app.include_router(planner.router)
app.include_router(rules.router)
app.include_router(chat.router)
app.include_router(campaigns.router)
app.router.routes.append(Route("/mcp", mcp_app))  # AI agents connect here


@app.get("/health")
def health():
    """Report whether the API can reach the database."""
    if check_database():
        return {"database": "ok"}
    # 503 = Service Unavailable: the API runs, but it cannot do its job without the DB.
    return JSONResponse(status_code=503, content={"database": "error"})
