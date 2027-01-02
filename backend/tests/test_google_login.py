"""Google sign-in on the live site: who becomes the admin, who the demo manager, and which notes are refused.

We sign the notes with our own test key and let the app use that key instead of Google's.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.orm import Session

from app.ai_agent import graph
from app.auth import google
from app.auth.auth import user_from_token
from app.config import settings
from app.seed import DEMO_PASSWORD
from test_mcp import ADMIN, ANNA_NAGAR, MANAGER, TAMBARAM, engine, headers, token_for, url  # noqa: F401

AUDIENCE = "/projects/123/locations/asia-south1/services/gympulse"
OWNER = "owner@example.com"
VISITOR = "recruiter@example.com"
KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


@pytest.fixture(autouse=True)
def live_site(monkeypatch):
    """Switch Google sign-in on, as on the live site."""
    monkeypatch.setattr(settings, "iap_audience", AUDIENCE)
    monkeypatch.setattr(settings, "owner_email", OWNER)
    test_key = SimpleNamespace(key=KEY.public_key())
    monkeypatch.setattr(google, "google_keys", SimpleNamespace(get_signing_key_from_jwt=lambda note: test_key))


def make_note(email=VISITOR, key=KEY, algorithm="ES256", **changes):
    now = datetime.now(UTC)
    claims = {"email": email, "aud": AUDIENCE, "iss": google.SIGNED_BY, "iat": now, "exp": now + timedelta(minutes=10)}
    claims = {name: value for name, value in (claims | changes).items() if value is not None}
    return jwt.encode(claims, key, algorithm=algorithm)


def get(url, path, note, **options):  # noqa: F811
    return httpx.get(url + path, headers={google.NOTE_HEADER: note}, timeout=30, **options)


@pytest.mark.parametrize("email", [OWNER, "Owner@Example.com"])
def test_the_owner_is_the_admin(url, email):  # noqa: F811
    assert get(url, "/auth/me", make_note(email)).json()["email"] == ADMIN


def test_every_other_visitor_is_the_demo_manager(url):  # noqa: F811
    me = get(url, "/auth/me", make_note()).json()
    assert (me["email"], me["role"], me["branch_id"]) == (MANAGER, "manager", ANNA_NAGAR)
    assert get(url, "/dashboard/kpis", make_note(), params={"branch_id": TAMBARAM}).status_code == 403


def test_nobody_is_the_admin_if_the_owner_is_not_set(url, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "owner_email", "")
    assert get(url, "/auth/me", make_note()).json()["role"] == "manager"
    assert get(url, "/auth/me", make_note(email="")).json()["role"] != "admin"


LONG_AGO = datetime.now(UTC) - timedelta(hours=1)


@pytest.mark.parametrize("note", [
    make_note(OWNER, key=OTHER_KEY),  # signed by somebody else
    make_note(OWNER, aud="/projects/123/locations/asia-south1/services/other"),  # meant for another app
    make_note(OWNER, iss="https://example.com"),
    make_note(OWNER, exp=LONG_AGO),
    make_note(email=None),
    make_note(OWNER, key="a-secret-that-is-long-enough-for-hs256", algorithm="HS256"),
    make_note(OWNER, key=None, algorithm="none"),  # not signed at all
    "not-a-note",
], ids=["other key", "other app", "other issuer", "expired", "no email", "wrong algorithm", "unsigned", "nonsense"])
def test_a_bad_note_is_refused(url, note):  # noqa: F811
    assert get(url, "/auth/me", note).status_code == 401


def test_without_a_note_an_admin_token_is_not_enough(url, engine):  # noqa: F811
    assert httpx.get(f"{url}/auth/me", headers=headers(token_for(engine, ADMIN))).status_code == 401


def test_the_public_demo_password_does_not_work(url):  # noqa: F811
    body = {"email": ADMIN, "password": DEMO_PASSWORD}
    assert httpx.post(f"{url}/auth/login", json=body, headers={google.NOTE_HEADER: make_note()}).status_code == 403


def test_the_ai_works_as_the_demo_manager(url, engine, monkeypatch):  # noqa: F811
    """The AI gets a token of the visitor's account, so its tools show only that branch."""
    tokens = []

    async def team(message, token):
        tokens.append(token)
        return "Done", None

    monkeypatch.setattr(graph, "pick_path", lambda message: "campaign")
    monkeypatch.setattr(graph, "run_renewal_team", team)
    for path in ("/chat", "/chat/stream"):
        reply = httpx.post(url + path, json={"message": "Hi"}, headers={google.NOTE_HEADER: make_note()}, timeout=30)
        assert reply.status_code == 200
    with Session(engine) as session:
        assert [user_from_token(token, session).email for token in tokens] == [MANAGER, MANAGER]
