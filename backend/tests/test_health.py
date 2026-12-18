from fastapi.testclient import TestClient

import app.main
from app.main import app as fastapi_app

# TestClient sends requests to the app directly, without starting a server.
client = TestClient(fastapi_app)


def test_health_ok_when_database_answers(monkeypatch):
    # Pretend the database is up, so this test needs no real Postgres.
    monkeypatch.setattr(app.main, "check_database", lambda: True)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"database": "ok"}


def test_health_error_when_database_is_down(monkeypatch):
    # Pretend the database is down.
    monkeypatch.setattr(app.main, "check_database", lambda: False)

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"database": "error"}
