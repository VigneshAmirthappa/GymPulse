"""Rule answers with citation (issue #13). A pretend AI is used, so no key and no internet are needed."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openai import OpenAIError
from pydantic import ValidationError

from app.auth.auth import get_current_user
from app.config import settings
from app.helpers.models import User
from app.main import app
from app.rag import answer
from app.rag.answer import NOT_IN_RULES, RuleAnswer, Source, split_rules
from app.rag.check_answers import is_correct
from app.rag.chunk import Chunk, read_pages, read_rules
from app.rag.store import save_chunks

SAMPLE_PDF = Path(__file__).parent.parent / "samples" / "gym_rules.pdf"
RULES = [
    Chunk("4. Freezing\n4.1 Freezing pauses a\nmembership.\n4.2 Annual plans get 30 days.", "4. Freezing", 1),
    Chunk("5. Refunds\n5.1 Cancel within 3 days.", "5. Refunds", 2),
]
RULE_4_1 = {"rule": "4.1", "section": "4. Freezing", "page": 1, "text": "4.1 Freezing pauses a membership."}
RULE_5_1 = {"rule": "5.1", "section": "5. Refunds", "page": 2, "text": "5.1 Cancel within 3 days."}


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: User(role="manager")
    yield TestClient(app)
    app.dependency_overrides.clear()


def pretend_ai(monkeypatch, verdict, text, picked):
    """An AI that fills in the form like this."""
    def ask_ai(question, rules):
        form = answer.make_reply_form(list(rules))
        return form(meaning="", thinking="", rules=picked, verdict=verdict, answer=text)
    monkeypatch.setattr(answer, "ask_ai", ask_ai)


def ask(client, question="Can I pause my plan?"):
    return client.post("/rules/ask", json={"question": question})


def test_the_answer_shows_the_exact_rule(client, monkeypatch):
    save_chunks(RULES)
    pretend_ai(monkeypatch, "yes", "Yes, you can freeze it.", ["4.1"])
    response = ask(client)
    assert response.status_code == 200
    assert response.json() == {"found": True, "answer": "Yes, you can freeze it.", "sources": [RULE_4_1]}


def test_an_answer_from_two_rules_shows_each_rule_once(client, monkeypatch):
    save_chunks(RULES)
    pretend_ai(monkeypatch, "depends", "It depends.", ["5.1", "4.1", "5.1"])
    assert ask(client).json()["sources"] == [RULE_5_1, RULE_4_1]


@pytest.mark.parametrize("verdict, picked", [("not_in_rules", []), ("not_in_rules", ["4.1"]), ("yes", [])])
def test_not_in_the_rules_or_no_proof(client, monkeypatch, verdict, picked):
    save_chunks(RULES)
    pretend_ai(monkeypatch, verdict, "Yes, there is a pool.", picked)
    assert ask(client, "Is there a pool?").json() == {"found": False, "answer": NOT_IN_RULES, "sources": []}


def test_the_ai_cannot_pick_a_rule_that_does_not_exist():
    form = answer.make_reply_form(["4.1", "4.2"])
    with pytest.raises(ValidationError):
        form(meaning="", thinking="", rules=["9.9"], verdict="yes", answer="Yes.")


def test_every_sample_rule_is_word_for_word_from_its_page():
    pdf = SAMPLE_PDF.read_bytes()
    pages = [" ".join(page.split()) for page in read_pages(pdf)]
    rules = split_rules([vars(chunk) for chunk in read_rules(pdf)])
    assert len([rule for rule in rules.values() if rule.rule]) == 54
    for rule in rules.values():
        assert rule.text in pages[rule.page - 1]


def test_rules_without_numbers_can_be_shown_too():
    rules = split_rules([
        {"text": "Be kind to each other.", "section": "", "page": 1},
        {"text": "1. Wear clean shoes", "section": "1. Wear clean shoes", "page": 2},
    ])
    assert [(rule.rule, rule.text, rule.page) for rule in rules.values()] == [
        ("", "Be kind to each other.", 1), ("", "1. Wear clean shoes", 2)]


def test_a_rule_that_was_cut_off_in_the_overlap_is_shown_complete():
    chunks = [{"text": text, "section": "5. Refunds", "page": 1}
              for text in ("5. Refunds\n5.3 Bring a letter", "5. Refunds\n5.3 Bring a letter from a doctor.")]
    assert split_rules(chunks)["5.3"].text == "5.3 Bring a letter from a doctor."


def test_no_rules_uploaded_yet(client):
    assert ask(client).status_code == 404


def test_no_api_key(client, monkeypatch):
    save_chunks(RULES)
    monkeypatch.setattr(settings, "llm_api_key", "")
    response = ask(client)
    assert response.status_code == 503
    assert "LLM_API_KEY" in response.json()["detail"]


def test_the_ai_cannot_be_reached(client, monkeypatch):
    class BrokenAI:
        def __init__(self, **options): pass
        def with_structured_output(self, *args, **options): return self
        def invoke(self, messages): raise OpenAIError("secret details")

    save_chunks(RULES)
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(answer, "ChatOpenAI", BrokenAI)
    response = ask(client)
    assert response.status_code == 503
    assert "secret details" not in response.text


@pytest.mark.parametrize("question", ["", "   ", "a" * 501])
def test_an_empty_or_too_long_question_is_refused(client, question):
    assert ask(client, question).status_code == 422


def test_you_must_be_logged_in():
    assert ask(TestClient(app)).status_code == 401


def test_how_check_answers_marks_an_answer():
    opening = RuleAnswer(found=True, answer="No, it closes at 1 pm.", sources=[
        Source(rule="1.1", section="1. Opening hours", page=1, text="1.1 Open until 1:00 pm.")])
    not_found = RuleAnswer(found=False, answer=NOT_IN_RULES, sources=[])
    assert is_correct(opening, 1, "no")
    assert not is_correct(opening, 1, "yes")  # the wrong answer
    assert not is_correct(opening, 11, "no")  # the wrong section
    assert is_correct(not_found, None, "") and not is_correct(opening, None, "")
