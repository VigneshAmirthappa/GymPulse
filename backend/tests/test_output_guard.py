"""The output guard (issue #22). It uses no AI, so these tests use the real guard."""

import pytest
from fastapi.testclient import TestClient

from app.ai_agent import graph
from app.auth.auth import get_current_user
from app.guards.output_guard import EMAIL_HIDDEN, PHONE_HIDDEN, hide_contacts
from app.helpers.models import User
from app.main import app
from app.rag.answer import NOT_IN_RULES, RuleAnswer, Source

RULE = Source(rule="4.1", section="4. Freezing", page=1, text="4.1 Freezing pauses a membership.")
SECRET = "Call Priya on 98765 43210 or write to priya.sharma12@example.com."
HIDDEN = f"Call Priya on {PHONE_HIDDEN} or write to {EMAIL_HIDDEN}."


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: User(role="manager")
    yield TestClient(app, headers={"Authorization": "Bearer test-token"})
    app.dependency_overrides.clear()


@pytest.mark.parametrize("phone", [
    "9876543210", "98765 43210", "98765-43210", "+91 98765 43210", "+91-9876543210", "+919876543210",
    "09876543210", "(98765) 43210", "987.654.3210", "044-24345678",
])
def test_phone_numbers_are_hidden(phone):
    assert hide_contacts(f"Her number is {phone}, call her.") == f"Her number is {PHONE_HIDDEN}, call her."


@pytest.mark.parametrize("email", ["priya@example.com", "Priya.S+gym@mail.example.co.in", "a_b-c@x.org"])
def test_emails_are_hidden(email):
    assert hide_contacts(f"Write to {email}.") == f"Write to {EMAIL_HIDDEN}."


def test_all_of_them_are_hidden():
    text = "Priya: 9876543210, p@example.com\nArun: 9123456780, a@example.com"
    line = f"{PHONE_HIDDEN}, {EMAIL_HIDDEN}"
    assert hide_contacts(text) == f"Priya: {line}\nArun: {line}"


@pytest.mark.parametrize("answer", [
    "We earned ₹1530000.00 this month so far, through 2026-12-26.",
    "The forecast range is ₹3581528 to ₹6361029, for 2027-01 through 2027-03.",
    "The target is ₹4,17,00,000 or ₹98765432.50.",
    "Member 12345 joined on 26/12/2026 and the membership ends on 05 January 2027.",
    "It costs Rs. 500, and we are open from 5:30 am to 10:30 pm.",
])
def test_normal_answers_do_not_change(answer):
    assert hide_contacts(answer) == answer


@pytest.mark.parametrize("path", ["data", "campaign"])
def test_answers_about_members_go_past_the_guard(client, monkeypatch, path):
    class Message:  # the last message of the data agent
        text = SECRET

    async def data_agent(question, token):
        return [Message()]

    async def renewal_team(request, token):
        return SECRET, 7

    monkeypatch.setattr(graph, "pick_path", lambda message: path)
    monkeypatch.setattr(graph, "ask_data_agent", data_agent)
    monkeypatch.setattr(graph, "run_renewal_team", renewal_team)
    response = client.post("/chat", json={"message": "Hello"})
    assert response.status_code == 200
    assert response.json()["answer"] == HIDDEN
    assert response.json()["steps"][-1] == "Checked the answer and hid contact details"


def test_the_gyms_own_phone_number_in_the_rules_is_shown(client, monkeypatch):
    text = "To freeze your plan, call 98765 43210."
    monkeypatch.setattr(graph, "pick_path", lambda message: "rules")
    monkeypatch.setattr(graph, "answer_question", lambda q: RuleAnswer(found=True, answer=text, sources=[RULE]))
    assert client.post("/chat", json={"message": "How do I freeze?"}).json()["answer"] == text


def test_a_rule_answer_without_a_rule_is_not_shown(client, monkeypatch):
    monkeypatch.setattr(graph, "pick_path", lambda message: "rules")
    monkeypatch.setattr(graph, "answer_question", lambda q: RuleAnswer(found=True, answer="Yes!", sources=[]))
    reply = client.post("/chat", json={"message": "Is there a pool?"}).json()
    assert reply["answer"] == NOT_IN_RULES
    assert reply["sources"] == []
    assert reply["steps"][-1] == "Found no rule for this"
