"""The data agent (issue #17): the AI asks for tools, the tools give the numbers, the AI explains.

The AI is a pretend one, so no key and no internet are needed. The rest is real: the app, the login
and the MCP tools, on a throwaway database.
"""

import httpx
import pytest
from langchain_core.messages import AIMessage
from openai import OpenAIError

# url is the address of the running app; engine is its database. pytest finds them by their names here.
from test_mcp import ADMIN, MANAGER, TAMBARAM, TODAY, engine, headers, token_for, url  # noqa: F401

from app.ai_agent import data_agent, graph
from app.ai_agent.data_agent import DATA_TOOLS, MOST_ROUNDS
from app.config import settings


def ask_for(tool, **arguments):
    """The AI's message when it wants a tool."""
    return AIMessage("", tool_calls=[{"name": tool, "args": arguments, "id": f"call-{tool}"}])


@pytest.fixture
def pretend_ai(monkeypatch, url):
    """Replace the AI. Fill `replies` with what it says, in order. `turns` shows what it was sent."""

    class PretendAI:  # made again for every test, so the lists start empty
        replies = []
        turns = []

        def __init__(self, **options): pass

        def bind_tools(self, tools, tool_choice):
            self.tools = {tool.name for tool in tools}
            self.tool_choice = tool_choice
            return self

        async def ainvoke(self, messages):
            PretendAI.turns.append({"tools": self.tools, "tool_choice": self.tool_choice, "messages": messages})
            reply = PretendAI.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "mcp_url", f"{url}/mcp")
    monkeypatch.setattr(data_agent, "ChatOpenAI", PretendAI)
    monkeypatch.setattr(data_agent, "get_today", lambda: TODAY)
    monkeypatch.setattr(graph, "pick_path", lambda message: "data")  # the router has its own tests
    return PretendAI


def say(url, engine, email=ADMIN, message="How much did we earn this month?"):
    return httpx.post(f"{url}/chat", json={"message": message}, headers=headers(token_for(engine, email)))


def tool_results(turn):
    return [message.content for message in turn["messages"] if getattr(message, "type", "") == "tool"]


@pytest.mark.parametrize("email", [ADMIN, MANAGER])
def test_the_ai_gets_the_same_numbers_as_the_dashboard(url, engine, pretend_ai, email):
    pretend_ai.replies = [ask_for("get_branch_summary"), AIMessage("Here are your numbers.")]
    response = say(url, engine, email)
    assert response.status_code == 200
    assert response.json() == {
        "path": "data", "answer": "Here are your numbers.", "sources": [], "campaign_id": None,
        "steps": [
            "Checked your message", "Decided to look up the gym's numbers", "Asked for the key numbers",
            "Wrote the answer", "Checked the answer",
        ],
    }

    dashboard = httpx.get(f"{url}/dashboard/kpis", headers=headers(token_for(engine, email))).json()
    [result] = tool_results(pretend_ai.turns[1])
    assert f'"active_members":{dashboard["active_members"]}' in result
    assert f'"revenue_this_month":"{dashboard["revenue_this_month"]}"' in result


def test_the_ai_can_use_one_tool_after_another(url, engine, pretend_ai):
    pretend_ai.replies = [
        ask_for("list_branches"),
        ask_for("get_branch_summary", branch_id=TAMBARAM),
        AIMessage("Tambaram is fine."),
    ]
    assert say(url, engine).json()["answer"] == "Tambaram is fine."
    branches, summary = tool_results(pretend_ai.turns[2])  # it still sees the first result
    assert "Tambaram" in branches
    assert '"branch_name":"Tambaram"' in summary


def test_the_ai_must_look_something_up_first(url, engine, pretend_ai):
    pretend_ai.replies = [ask_for("get_revenue"), AIMessage("Done.")]
    say(url, engine)
    assert [turn["tool_choice"] for turn in pretend_ai.turns] == ["required", "auto"]
    system, question = pretend_ai.turns[0]["messages"]
    assert "Friday 18 December 2026" in system.text  # so it can work out "last month"
    assert (question.type, question.text) == ("human", "How much did we earn this month?")


def test_a_manager_gets_a_refusal_and_no_numbers_of_another_branch(url, engine, pretend_ai):
    pretend_ai.replies = [ask_for("get_revenue", branch_id=TAMBARAM), AIMessage("You cannot see that.")]
    assert say(url, engine, MANAGER).status_code == 200
    [result] = tool_results(pretend_ai.turns[1])
    assert "Managers can only see their own branch" in result
    assert '"revenue"' not in result


def test_the_ai_only_gets_tools_that_read(url, engine, pretend_ai):
    pretend_ai.replies = [ask_for("mark_campaign_sent", campaign_id=1), AIMessage("I cannot do that.")]
    steps = say(url, engine).json()["steps"]
    assert steps[2:] == ["Wrote the answer", "Checked the answer"]  # a tool that did not run is not a step
    assert pretend_ai.turns[0]["tools"] == set(DATA_TOOLS)
    assert not set(DATA_TOOLS) & {"save_campaign_drafts", "mark_campaign_sent"}
    # Even if it asks for one anyway, the tool does not run.
    [result] = tool_results(pretend_ai.turns[1])
    assert "mark_campaign_sent is not a valid tool" in result


def test_the_loop_always_ends(url, engine, pretend_ai):
    pretend_ai.replies = [ask_for("get_revenue") for _ in range(MOST_ROUNDS - 1)]
    pretend_ai.replies.append(AIMessage("That is all I found."))
    reply = say(url, engine).json()
    assert reply["answer"] == "That is all I found."
    assert reply["steps"].count("Asked for the revenue") == 1  # used 5 times, listed once
    # In the last round the AI may not ask for a tool any more.
    assert [turn["tool_choice"] for turn in pretend_ai.turns][-2:] == ["auto", "none"]


def test_an_ai_that_never_stops_asking_is_stopped(url, engine, pretend_ai):
    pretend_ai.replies = [ask_for("get_revenue") for _ in range(MOST_ROUNDS + 1)]
    assert say(url, engine).status_code == 503
    assert len(pretend_ai.turns) == MOST_ROUNDS


@pytest.mark.parametrize("reply", [OpenAIError("secret details"), AIMessage("  ")])
def test_the_ai_fails_or_says_nothing(url, engine, pretend_ai, reply):
    pretend_ai.replies = [reply]
    response = say(url, engine)
    assert response.status_code == 503
    assert "secret details" not in response.text


def test_the_tools_cannot_be_reached(url, engine, pretend_ai, monkeypatch):
    monkeypatch.setattr(settings, "mcp_url", "http://127.0.0.1:9/mcp")  # nothing listens there
    response = say(url, engine)
    assert response.status_code == 503
    assert "cannot be reached" in response.json()["detail"]


def test_no_api_key(url, engine, pretend_ai, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "")
    response = say(url, engine)
    assert response.status_code == 503
    assert "LLM_API_KEY" in response.json()["detail"]
