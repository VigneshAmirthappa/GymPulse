import logging

from sqlalchemy import create_engine, text

from app.config import settings

logger = logging.getLogger("uvicorn.error")

# One engine for the whole app; it manages a pool of database connections.
# pool_pre_ping checks a connection is still alive before using it.
engine = create_engine(settings.database_url, pool_pre_ping=True)


def check_database() -> bool:
    """Return True if the database answers a trivial query."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        # Print the real reason in the container logs (docker compose logs api).
        logger.warning("Database check failed: %s", exc)
        return False
