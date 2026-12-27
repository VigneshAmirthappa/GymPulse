"""Gym rules (issue #12), step 4: the admin uploads the rules PDF with POST /rules/upload."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fpdf import FPDF

from app.auth.auth import get_current_user
from app.helpers.models import User
from app.main import app
from app.management import member_import
from app.rag import store
from app.rag.store import AINotAvailable, get_collection, search_rules

SAMPLE_PDF = (Path(__file__).parent.parent / "samples" / "gym_rules.pdf").read_bytes()


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def log_in_as(role):
    """Pretend this user is logged in. The admin check itself is the real one."""
    app.dependency_overrides[get_current_user] = lambda: User(role=role)


def upload(client, pdf_file):
    return client.post("/rules/upload", files={"file": ("rules.pdf", pdf_file, "application/pdf")})


def small_pdf(*lines):
    pdf = FPDF()
    pdf.set_font("Helvetica", size=11)
    pdf.add_page()
    for line in lines:
        pdf.multi_cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def test_the_admin_uploads_the_rules_and_can_search_them(client):
    log_in_as("admin")
    response = upload(client, SAMPLE_PDF)
    assert response.status_code == 201
    body = response.json()
    assert body["chunks"] == get_collection().count() == 15
    assert len(body["sections"]) == 14  # each heading once
    assert body["sections"][3] == "4. Freezing a membership"
    assert search_rules("What shoes should I wear?")[0]["section"] == "9. Clothing and hygiene"


def test_a_new_upload_replaces_the_old_rules(client):
    log_in_as("admin")
    upload(client, SAMPLE_PDF)
    response = upload(client, small_pdf("1. Pets", "1.1 Dogs are welcome."))
    assert response.json() == {"chunks": 1, "sections": ["1. Pets"]}
    assert [rule["section"] for rule in search_rules("Can I freeze my membership?")] == ["1. Pets"]


@pytest.mark.parametrize("bad_file", [b"not a pdf", small_pdf()])
def test_a_bad_file_is_refused_and_the_old_rules_stay(client, bad_file):
    log_in_as("admin")
    upload(client, SAMPLE_PDF)
    assert upload(client, bad_file).status_code == 422
    assert get_collection().count() == 15


def test_a_too_big_file_is_refused(client, monkeypatch):
    log_in_as("admin")
    monkeypatch.setattr(member_import, "MAX_FILE_BYTES", 100)
    assert upload(client, SAMPLE_PDF).status_code == 413
    assert get_collection().count() == 0


def test_no_api_key(client, monkeypatch):
    def no_key(texts):
        raise AINotAvailable("add LLM_API_KEY")

    log_in_as("admin")
    monkeypatch.setattr(store, "make_embeddings", no_key)
    assert upload(client, SAMPLE_PDF).status_code == 503


def test_the_admin_sees_and_deletes_the_rules_file(client):
    log_in_as("admin")
    assert client.get("/rules").json() is None  # nothing uploaded yet
    upload(client, SAMPLE_PDF)
    saved = client.get("/rules").json()
    assert saved["file_name"] == "rules.pdf" and saved["uploaded_at"]

    assert client.delete("/rules").status_code == 204
    assert client.get("/rules").json() is None
    assert search_rules("Can I freeze my membership?") == []
    assert client.delete("/rules").status_code == 404


def test_rules_saved_without_a_file_name_can_be_deleted(client):
    log_in_as("admin")
    store.save_chunks([store.Chunk("1. Pets", "1. Pets", 1)])
    assert client.get("/rules").json() == {"file_name": None, "uploaded_at": None}
    assert client.delete("/rules").status_code == 204


def test_a_manager_cannot_see_or_delete_the_rules_file(client):
    log_in_as("admin")
    upload(client, SAMPLE_PDF)
    log_in_as("manager")
    assert client.get("/rules").status_code == client.delete("/rules").status_code == 403
    assert get_collection().count() == 15


def test_a_manager_cannot_upload_rules(client):
    log_in_as("manager")
    assert upload(client, SAMPLE_PDF).status_code == 403
    assert get_collection().count() == 0


def test_you_must_be_logged_in(client):
    assert upload(client, SAMPLE_PDF).status_code == 401
