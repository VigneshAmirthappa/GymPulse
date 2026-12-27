"""A person approves the messages before they are marked as sent (issue #20).

The app, the graph and the MCP server are real, on a throwaway database. Only the renewal team is a
pretend one: it saves two messages without asking an AI, so no key and no internet are needed.
"""

from types import SimpleNamespace

import httpx
import pytest
from agno.run import RunContext, RunStatus
from sqlalchemy import select
from sqlalchemy.orm import Session

# url is the address of the running app; engine is its database. pytest finds them by their names here.
from test_mcp import ADMIN, ANNA_NAGAR, MANAGER, engine, headers, make_campaign, statuses, token_for, url  # noqa: F401

from app.ai_agent import graph
from app.config import settings
from app.helpers.models import Campaign, CampaignDraft, Member, User
from app.multi_agent import renewal_team
from app.multi_agent.renewal_tools import save_drafts

OTHER_MANAGER = "manager.tambaram@gympulse.example"


@pytest.fixture(autouse=True)
def pretend_team(monkeypatch, url, engine):
    """Every chat message goes to the campaign path, where two messages are saved."""
    with Session(engine) as session:
        members = session.scalars(select(Member).where(Member.branch_id == ANNA_NAGAR).limit(2)).all()
        facts = {m.id: {"name": m.full_name, "membership_ends": "21 December 2026"} for m in members}

    async def arun(text, dependencies):
        dependencies["notes"]["members"] = facts
        context = RunContext(run_id="1", session_id="1", dependencies=dependencies)
        drafts = [{"member_id": id, "message": f"Hi {m['name']}, 21 December 2026"} for id, m in facts.items()]
        await save_drafts(context, branch_id=ANNA_NAGAR, campaign_type="renewal", drafts=drafts)
        return SimpleNamespace(content="Done", status=RunStatus.completed)

    monkeypatch.setattr(renewal_team, "renewal_team", SimpleNamespace(arun=arun))
    monkeypatch.setattr(graph, "pick_path", lambda message: "campaign")
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "mcp_url", f"{url}/mcp")


@pytest.fixture
def send(url, engine):
    """Call the API as the manager of Anna Nagar, or as another user."""

    def call(method, path, user=MANAGER, **body):
        login = headers(token_for(engine, user))
        return httpx.request(method, f"{url}{path}", json=body or None, headers=login, timeout=30)

    return call


@pytest.fixture
def campaign(send):
    """A new campaign with two drafts, made by the chat."""
    campaign_id = send("POST", "/chat", message="Write renewal messages").json()["campaign_id"]
    return next(c for c in send("GET", "/campaigns").json() if c["id"] == campaign_id)


def change(send, campaign, number, user=MANAGER, **body):
    return send("PATCH", f"/campaigns/{campaign['id']}/drafts/{campaign['drafts'][number]['id']}", user, **body)


def mark_sent(send, campaign, user=MANAGER):
    return send("POST", f"/campaigns/{campaign['id']}/sent", user)


def test_the_list_shows_the_branch_name(campaign):
    assert (campaign["branch_id"], campaign["branch_name"]) == (ANNA_NAGAR, "Anna Nagar")


def test_approved_messages_are_marked_as_sent(send, engine, campaign):
    assert campaign["status"] == "draft"
    change(send, campaign, 0, decision="approved")
    assert change(send, campaign, 1, decision="rejected").json()["status"] == "approved"

    response = mark_sent(send, campaign)
    assert response.status_code == 200
    assert response.json()["status"] == "sent" and response.json()["sent_at"]
    assert statuses(engine, campaign["id"]) == ("sent", ["rejected", "sent"])
    assert mark_sent(send, campaign).status_code == 409  # only once


@pytest.mark.parametrize("decisions", [[], ["approved"], ["rejected", "rejected"]])
def test_unapproved_messages_are_never_marked_as_sent(send, engine, campaign, decisions):
    for number, decision in enumerate(decisions):
        change(send, campaign, number, decision=decision)
    before = statuses(engine, campaign["id"])
    assert mark_sent(send, campaign).status_code == 409
    assert statuses(engine, campaign["id"]) == before
    assert before[0] == "draft"


def test_every_message_is_checked_again_and_the_person_can_retry(send, engine, campaign):
    """The campaign says approved, but one message is not, so it is refused."""
    change(send, campaign, 0, decision="approved")
    with Session(engine) as session:
        session.get(Campaign, campaign["id"]).status = "approved"
        session.commit()
    response = mark_sent(send, campaign)
    assert response.status_code == 409
    assert "nobody has approved or rejected" in response.json()["detail"]
    assert statuses(engine, campaign["id"]) == ("approved", ["approved", "draft"])

    change(send, campaign, 1, decision="approved")
    assert mark_sent(send, campaign).status_code == 200
    assert statuses(engine, campaign["id"]) == ("sent", ["sent", "sent"])


def test_a_changed_text_has_to_be_approved_again(send, engine, campaign):
    change(send, campaign, 0, decision="approved")
    change(send, campaign, 1, decision="approved")
    after = change(send, campaign, 0, message="  A better text  ").json()
    assert after["status"] == "draft"
    assert (after["drafts"][0]["message"], after["drafts"][0]["status"]) == ("A better text", "draft")
    assert after["drafts"][0]["approved_by"] is None
    assert mark_sent(send, campaign).status_code == 409

    after = change(send, campaign, 0, message="The best text", decision="approved").json()
    assert after["status"] == "approved"
    with Session(engine) as session:
        draft = session.get(CampaignDraft, campaign["drafts"][0]["id"])
        assert draft.message == "The best text" and draft.approved_at is not None
        assert session.get(User, draft.approved_by).email == MANAGER


def test_the_admin_can_approve_what_a_manager_asked_for(send, campaign):
    for number in (0, 1):
        change(send, campaign, number, user=ADMIN, decision="approved")
    assert mark_sent(send, campaign, user=ADMIN).status_code == 200


def test_another_manager_cannot_see_or_change_it(send, engine, campaign):
    assert campaign["id"] not in [c["id"] for c in send("GET", "/campaigns", OTHER_MANAGER).json()]
    assert send("GET", f"/campaigns?branch_id={ANNA_NAGAR}", OTHER_MANAGER).status_code == 403
    assert change(send, campaign, 0, user=OTHER_MANAGER, decision="approved").status_code == 404
    assert mark_sent(send, campaign, user=OTHER_MANAGER).status_code == 404
    assert statuses(engine, campaign["id"]) == ("draft", ["draft", "draft"])


def test_a_sent_campaign_cannot_be_changed(send, engine):
    campaign_id = make_campaign(engine, "sent", ["sent"])
    [campaign] = [c for c in send("GET", "/campaigns?status=sent").json() if c["id"] == campaign_id]
    assert change(send, campaign, 0, message="Too late").status_code == 409


@pytest.mark.parametrize("body", [
    {"message": "   "}, {"message": "a" * 1001}, {"decision": "sent"}, {"message": None},
])
def test_bad_changes_are_refused(send, campaign, body):
    assert change(send, campaign, 0, **body).status_code == 422


def test_a_message_of_another_campaign_is_not_found(send, campaign):
    other = send("POST", "/chat", message="Write renewal messages").json()["campaign_id"]
    draft_id = campaign["drafts"][0]["id"]
    assert send("PATCH", f"/campaigns/{other}/drafts/{draft_id}", decision="approved").status_code == 404


def run_team(send, user=MANAGER, branch_id=ANNA_NAGAR, campaign_type="renewal"):
    return send("POST", "/campaigns/run", user, branch_id=branch_id, campaign_type=campaign_type)


@pytest.mark.parametrize("user", [MANAGER, ADMIN])
def test_the_button_runs_the_team_and_saves_drafts(send, engine, user):
    response = run_team(send, user)
    assert response.status_code == 200
    assert statuses(engine, response.json()["campaign_id"]) == ("draft", ["draft", "draft"])


def test_a_new_run_replaces_the_unsent_messages(send, engine):
    unsent = [
        make_campaign(engine, "draft", ["draft", "approved"]),
        make_campaign(engine, "approved", ["approved", "rejected"]),
    ]
    sent = make_campaign(engine, "sent", ["sent"])
    other_branch = make_campaign(engine, "draft", ["draft"], branch_id=ANNA_NAGAR + 1)
    other_kind = make_campaign(engine, "draft", ["draft"])
    with Session(engine) as session:
        session.get(Campaign, other_kind).campaign_type = "pt"
        session.commit()

    new = run_team(send).json()["campaign_id"]
    with Session(engine) as session:
        left = set(session.scalars(select(Campaign.id)))
        draft_campaigns = set(session.scalars(select(CampaignDraft.campaign_id)))
    assert {new, sent, other_branch, other_kind} <= left
    assert not left & set(unsent) and not draft_campaigns & set(unsent)


def test_older_messages_stay_when_the_team_writes_nothing(send, engine, monkeypatch):
    older = make_campaign(engine, "draft", ["draft"])

    async def arun(text, dependencies):
        return SimpleNamespace(content="No members", status=RunStatus.completed)

    monkeypatch.setattr(renewal_team, "renewal_team", SimpleNamespace(arun=arun))
    assert run_team(send).json()["campaign_id"] is None
    assert statuses(engine, older) == ("draft", ["draft"])


@pytest.mark.parametrize("campaign_type, words", [
    ("renewal", "renewal messages"), ("pt", "personal training"), ("upgrade", "a longer plan"),
])
def test_the_team_is_told_the_branch_and_the_kind(send, monkeypatch, campaign_type, words):
    asked = []

    async def arun(text, dependencies):
        asked.append(dependencies["notes"]["request"])
        return SimpleNamespace(content="No members. Call 9876543210", status=RunStatus.completed)

    monkeypatch.setattr(renewal_team, "renewal_team", SimpleNamespace(arun=arun))
    result = run_team(send, campaign_type=campaign_type).json()
    assert words in asked[0] and "Anna Nagar" in asked[0] and "7 days" in asked[0]
    assert result["campaign_id"] is None and "No members" in result["answer"]
    assert "9876543210" not in result["answer"]  # contact details are hidden, as in the chat


def test_the_team_only_runs_for_a_branch_you_may_see(send):
    assert run_team(send, OTHER_MANAGER).status_code == 403
    assert run_team(send, ADMIN, branch_id=999).status_code == 404
    assert run_team(send, campaign_type="birthday").status_code == 422


def test_the_button_says_when_the_ai_is_not_set_up(send, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "")
    response = run_team(send)
    assert response.status_code == 503 and "LLM_API_KEY" in response.json()["detail"]


def test_you_must_be_logged_in(url):
    assert httpx.post(f"{url}/campaigns/run").status_code == 401
    assert httpx.get(f"{url}/campaigns").status_code == 401
    assert httpx.post(f"{url}/campaigns/1/sent").status_code == 401
