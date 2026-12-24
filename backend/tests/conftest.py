"""Settings shared by every test file."""

import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def churn_model_in_temp_folder(tmp_path, monkeypatch):
    """Each test saves and loads the churn model in its own empty temporary folder,
    so tests never see a real trained model, or each other's."""
    monkeypatch.setattr(settings, "churn_model_path", str(tmp_path / "churn_model.joblib"))
