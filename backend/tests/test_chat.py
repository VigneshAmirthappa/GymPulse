"""The router, the graph and POST /chat (issue #16). The data path is in test_data_agent.py,
and the campaign path in test_renewal_team.py.

A pretend AI is used, so no key and no internet are needed.
"""

import pytest
from fastapi.testclient import TestClient
from openai import OpenAIError
from pydantic import ValidationError

from app.ai_agent import graph, router
from app.ai_agent.check_router import MESSAGES
from app.ai_agent.router import Route
from app.auth.auth import get_current_user
from app.config import settings
from app.helpers.models import User
from app.main import app
from app.rag.answer import RuleAnswer, Source
from app.rag.store import AINotAvailable

FREEZE_RULE = Source(rule="4.1", section="4. Freezing", page=1, text="4.1 Freezing pauses a membership.")


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: User(role="manager")
    yield TestClient(app, headers={"Authorization": "Bearer test-token"})
    app.dependency_overrides.clear()


def pretend_ai(monkeypatch, reply):
    """Replace the AI service. `reply` is the filled-in form, or an error. Returns what was sent to it."""
    sent = []

    class PretendAI:
        def __init__(self, **options): pass
        def with_structured_output(self, form, **options): return self
        def invoke(self, messages):
            sent.append(messages)
            if isinstance(reply, Exception):
                raise reply
            return reply

    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(router, "ChatOpenAI", PretendAI)
    return sent


def pick(path):
    return Route(meaning="", reason="", path=path)


def say(client, message="Hello"):
    return client.post("/chat", json={"message": message})


@pytest.mark.parametrize("path, text", [
    ("off_topic", graph.OFF_TOPIC),
])
def test_each_path_gives_its_own_answer(client, monkeypatch, path, text):
    sent = pretend_ai(monkeypatch, pick(path))
    # These paths must not search the gym rules.
    monkeypatch.setattr(graph, "answer_question", lambda question: pytest.fail("the rules were searched"))
    response = say(client)
    assert response.status_code == 200
    assert response.json() == {
        "path": path, "answer": text, "sources": [], "campaign_id": None,
        "steps": ["Checked your message", "Decided that this is not about the gym"],
    }
    assert len(sent) == 1  # one AI call for each message


def test_the_rules_path_answers_with_the_exact_rule(client, monkeypatch):
    questions = []

    def answer_question(question):
        questions.append(question)
        return RuleAnswer(found=True, answer="Yes, you can.", sources=[FREEZE_RULE])

    sent = pretend_ai(monkeypatch, pick("rules"))
    monkeypatch.setattr(graph, "answer_question", answer_question)
    reply = say(client, "  Can I pause my plan?  ").json()
    assert reply == {
        "path": "rules", "answer": "Yes, you can.", "sources": [FREEZE_RULE.model_dump()], "campaign_id": None,
        "steps": [
            "Checked your message", "Decided to look in the gym rules", "Searched the gym rules",
            "Checked that the answer has a rule behind it",
        ],
    }
    # The router and the rules path both get the user's own message.
    assert sent[0][1] == ("human", "Can I pause my plan?")
    assert questions == ["Can I pause my plan?"]


def test_the_ai_cannot_invent_a_path():
    with pytest.raises(ValidationError):
        pick("delete_everything")


def test_each_message_starts_a_new_list_of_steps(client, monkeypatch):
    pretend_ai(monkeypatch, pick("off_topic"))
    assert say(client).json()["steps"] == say(client).json()["steps"]


def test_no_rules_uploaded_yet(client, monkeypatch):
    pretend_ai(monkeypatch, pick("rules"))  # the search is real here, and finds an empty ChromaDB
    response = say(client, "Can I pause my plan?")
    assert response.status_code == 404
    assert "upload the rules PDF" in response.json()["detail"]


def test_the_rule_answer_is_not_available(client, monkeypatch):
    def no_answer(question):
        raise AINotAvailable("The AI could not answer")

    pretend_ai(monkeypatch, pick("rules"))
    monkeypatch.setattr(graph, "answer_question", no_answer)
    assert say(client).status_code == 503


def test_no_api_key(client, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "")
    response = say(client)
    assert response.status_code == 503
    assert "LLM_API_KEY" in response.json()["detail"]


@pytest.mark.parametrize("reply", [OpenAIError("secret details"), None])
def test_the_ai_fails_or_sends_nothing(client, monkeypatch, reply):
    pretend_ai(monkeypatch, reply)
    response = say(client)
    assert response.status_code == 503
    assert "secret details" not in response.text


@pytest.mark.parametrize("message", ["", "   ", "a" * 5001])
def test_an_empty_or_too_long_message_is_refused(client, message):
    assert say(client, message).status_code == 422


def test_you_must_be_logged_in():
    assert say(TestClient(app)).status_code == 401


def test_the_sample_messages_cover_every_path():
    assert {path for _, path in MESSAGES} == {"rules", "data", "campaign", "off_topic"}
