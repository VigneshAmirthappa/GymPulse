"""Settings shared by every test file."""

import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def saved_models_in_temp_folder(tmp_path, monkeypatch):
    """Each test saves and loads the churn model, the revenue forecast and the gym rules in its own
    empty temporary folder, so tests never see real saved files, or each other's."""
    monkeypatch.setattr(settings, "churn_model_path", str(tmp_path / "churn_model.joblib"))
    monkeypatch.setattr(settings, "forecast_path", str(tmp_path / "revenue_forecast.json"))
    monkeypatch.setattr(settings, "chroma_path", str(tmp_path / "chroma_db"))
