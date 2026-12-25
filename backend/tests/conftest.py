"""Settings shared by every test file."""

import re
from zlib import crc32

import pytest

from app.config import settings
from app.rag import store


@pytest.fixture(autouse=True)
def saved_models_in_temp_folder(tmp_path, monkeypatch):
    """Each test saves and loads the churn model, the revenue forecast and the gym rules in its own
    empty temporary folder, so tests never see real saved files, or each other's."""
    monkeypatch.setattr(settings, "churn_model_path", str(tmp_path / "churn_model.joblib"))
    monkeypatch.setattr(settings, "forecast_path", str(tmp_path / "revenue_forecast.json"))
    monkeypatch.setattr(settings, "chroma_path", str(tmp_path / "chroma_db"))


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
