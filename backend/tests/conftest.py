"""Settings shared by every test file."""

import os
import re
import threading
import time
from zlib import crc32

# Never send test runs to LangSmith, also if it is turned on on this computer.
os.environ["LANGSMITH_TRACING"] = "false"

import pytest
import uvicorn

from app.config import settings
from app.main import app
from app.rag import store


@pytest.fixture(autouse=True)
def saved_models_in_temp_folder(tmp_path, monkeypatch):
    """Each test saves and loads the churn model, the revenue forecast and the gym rules in its own
    empty temporary folder, so tests never see real saved files, or each other's."""
    monkeypatch.setattr(settings, "churn_model_path", str(tmp_path / "churn_model.joblib"))
    monkeypatch.setattr(settings, "forecast_path", str(tmp_path / "revenue_forecast.json"))
    monkeypatch.setattr(settings, "chroma_path", str(tmp_path / "chroma_db"))


@pytest.fixture(scope="session")
def running_app():
    """Start the app on a free port and return its address.

    It starts only once for the whole test run, because its MCP server cannot be started twice.
    Each test file that uses it sets its own database (see url in test_mcp.py)."""
    web_server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))  # 0 = any free port
    thread = threading.Thread(target=web_server.run, daemon=True)
    thread.start()
    give_up_at = time.monotonic() + 20
    while not web_server.started:
        assert thread.is_alive() and time.monotonic() < give_up_at, "the app did not start"
        time.sleep(0.05)
    port = web_server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    web_server.should_exit = True
    thread.join(timeout=10)


def pretend_embeddings(texts):
    """Count the words of each text: texts that share words get similar numbers.
    The real model also understands meaning and typos, but needs a key and the internet."""
    embeddings = []
    for text in texts:
        numbers = [0.01] * 2000
        for word in re.findall(r"[a-z]{4,}", text.lower()):
            numbers[crc32(word[:5].encode()) % 2000] += 1  # word[:5]: "freeze" and "freezing" count as the same
        embeddings.append(numbers)
    return embeddings


@pytest.fixture(autouse=True)
def no_real_embeddings(monkeypatch):
    monkeypatch.setattr(store, "make_embeddings", pretend_embeddings)
