from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.auth import auth
from app.config import settings
from app.connection.database import check_database
from app.management import dashboard, member_import, members, setup
from app.ml import churn, forecast, planner
from app.rag import rules

app = FastAPI(title=settings.app_name)
app.include_router(auth.router)
app.include_router(members.router)
app.include_router(member_import.router)
app.include_router(setup.router)
app.include_router(dashboard.router)
app.include_router(churn.router)
app.include_router(forecast.router)
app.include_router(planner.router)
app.include_router(rules.router)


@app.get("/health")
def health():
    """Report whether the API can reach the database."""
    if check_database():
        return {"database": "ok"}
    # 503 = Service Unavailable: the API runs, but it cannot do its job without the DB.
    return JSONResponse(status_code=503, content={"database": "error"})
