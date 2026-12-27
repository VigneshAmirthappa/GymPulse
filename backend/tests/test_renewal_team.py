"""The renewal team (issue #19): its tools, and what the user gets back.

The tools are tested with the real MCP server, on a throwaway database. The AI is a pretend one, so
no key and no internet are needed. To see the real AI at work: python -m app.multi_agent.check_renewal_team
"""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from agno.run import RunContext, RunStatus
from sqlalchemy import select, update
from sqlalchemy.orm import Session

# url is the address of the running app; engine is its database. pytest finds them by their names here.
from test_mcp import ADMIN, ANNA_NAGAR, MANAGER, TAMBARAM, TODAY, engine, headers, token_for, url  # noqa: F401

from app.ai_agent import graph
from app.multi_agent import renewal_team, renewal_tools
from app.multi_agent.renewal_tools import (
    MOST_MESSAGES,
    find_members,
    find_offers,
    find_problems,
    is_named,
    list_branches,
    read_notes,
    save_drafts,
)
from app.config import settings
from app.helpers.models import Campaign, Member
from app.rag import store
from app.rag.chunk import Chunk


@pytest.fixture(autouse=True)
def setup(monkeypatch, url):
    monkeypatch.setattr(renewal_tools, "get_today", lambda: TODAY)
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "mcp_url", f"{url}/mcp")
    monkeypatch.setattr(graph, "pick_path", lambda message: "campaign")  # the router has its own tests


@pytest.fixture
def members(engine):
    """Three members of Anna Nagar and one of Tambaram, whose membership ends in 3 days.
    The third one is at low risk. Everybody else is at low risk too."""
    with Session(engine) as session:
        before = {m.id: (m.churn_risk, m.expiry_date, m.has_pt) for m in session.scalars(select(Member))}
        session.execute(update(Member).values(churn_risk="low"))
        ours = session.scalars(select(Member).where(Member.branch_id == ANNA_NAGAR).limit(3)).all()
        other = session.scalars(select(Member).where(Member.branch_id == TAMBARAM).limit(1)).one()
        for member in [*ours, other]:
            member.churn_risk, member.expiry_date = "high", TODAY + timedelta(days=3)
        ours[0].has_pt, ours[1].has_pt = True, False
        ours[2].churn_risk = "low"
        ids = [member.id for member in [*ours, other]]
        session.commit()
    yield ids
    with Session(engine) as session:
        for member in session.scalars(select(Member)):
            member.churn_risk, member.expiry_date, member.has_pt = before[member.id]
        session.commit()


@pytest.fixture
def notes():
    """The empty notebook that the agents share."""
    return {"request": "Write renewal messages", "members": {}, "rules": [], "saved": []}


def use(tool, engine, notes, user=MANAGER, **arguments):
    """Call a tool the way Agno does, as the manager of Anna Nagar or another user."""
    dependencies = {"token": token_for(engine, user), "notes": notes}
    context = RunContext(run_id="1", session_id="1", dependencies=dependencies)
    return asyncio.run(tool(context, **arguments))


def campaigns(engine):
    with Session(engine) as session:
        return [
            (c.branch_id, c.campaign_type, c.status, {d.member_id: (d.message, d.status) for d in c.drafts})
            for c in session.scalars(select(Campaign).order_by(Campaign.id))
        ]


# --- The tools --------------------------------------------------------------------


def test_only_high_risk_members_of_the_branch_are_found(engine, members, notes):
    use(find_members, engine, notes, branch_id=ANNA_NAGAR, campaign_type="renewal")
    assert set(notes["members"]) == {members[0], members[1]}


def test_the_ai_gets_no_phone_payments_or_risk(engine, members, notes):
    use(find_members, engine, notes, branch_id=ANNA_NAGAR, campaign_type="renewal")
    for member in use(read_notes, engine, notes)["members"]:
        assert set(member) == {"member_id", "name", "plan", "membership_ends", "days_left", "has_pt"}
        assert member["days_left"] == 3


def test_pt_offers_skip_members_who_have_pt(engine, members, notes):
    use(find_members, engine, notes, branch_id=ANNA_NAGAR, campaign_type="pt")
    assert list(notes["members"]) == [members[1]]


def test_other_kinds_of_messages_are_refused(engine, members, notes):
    with pytest.raises(ValueError, match="We only write"):
        use(find_members, engine, notes, branch_id=ANNA_NAGAR, campaign_type="other")
    assert notes["members"] == {}


def test_at_most_20_members(engine, members, notes):
    with Session(engine) as session:
        many = session.scalars(select(Member).where(Member.branch_id == ANNA_NAGAR).limit(MOST_MESSAGES + 1))
        for member in many:
            member.churn_risk, member.expiry_date = "high", TODAY + timedelta(days=3)
        session.commit()
    answer = use(find_members, engine, notes, branch_id=ANNA_NAGAR, campaign_type="renewal")
    assert len(notes["members"]) == MOST_MESSAGES
    assert "Are there more: True" in answer


def test_a_manager_cannot_reach_another_branch(engine, members, notes):
    before = campaigns(engine)
    assert [branch["branch_id"] for branch in use(list_branches, engine, notes)] == [ANNA_NAGAR]
    with pytest.raises(ValueError, match="own branch"):
        use(find_members, engine, notes, branch_id=TAMBARAM, campaign_type="renewal")
    with pytest.raises(ValueError, match="own branch"):
        notes["members"][members[3]] = {"name": "Asha", "membership_ends": "21 December 2026"}
        use(save_drafts, engine, notes, branch_id=TAMBARAM, campaign_type="renewal",
            drafts=[{"member_id": members[3], "message": "Hi Asha, 21 December 2026"}])
    assert campaigns(engine) == before


def test_offers_come_from_the_gym_rules(engine, monkeypatch, notes):
    store.save_chunks([Chunk("3. Payments and renewal\n3.4 Renew 7 days early for 5% off.", "3. Payments", 1)])
    use(find_offers, engine, notes, campaign_type="renewal")
    assert "5% off" in use(read_notes, engine, notes)["rules"][0]

    monkeypatch.setattr(store, "search_rules", lambda question: [])
    with pytest.raises(ValueError, match="No gym rules yet"):
        use(find_offers, engine, notes, campaign_type="renewal")


def test_messages_are_saved_once_and_as_drafts(engine, members, notes):
    before = campaigns(engine)
    use(find_members, engine, notes, branch_id=ANNA_NAGAR, campaign_type="renewal")
    message = f"Hi {notes['members'][members[0]]['name']}, your membership ends on 21 December 2026."
    drafts = [{"member_id": members[0], "message": message}]
    for _ in range(2):  # the second time, nothing more is saved
        use(save_drafts, engine, notes,
            branch_id=ANNA_NAGAR, campaign_type="renewal", drafts=drafts)
    new = (ANNA_NAGAR, "renewal", "draft", {members[0]: (message, "draft")})
    assert campaigns(engine) == [*before, new]
    assert notes["saved"] == [members[0]]


def test_a_message_for_the_wrong_member_is_not_saved(engine, members, notes):
    """The AI mixed up the ids: nothing may be saved."""
    before = campaigns(engine)
    use(find_members, engine, notes, branch_id=ANNA_NAGAR, campaign_type="renewal")
    message = f"Hi {notes['members'][members[0]]['name']}, your membership ends on 21 December 2026."
    for wrong_id in (members[1], members[2]):  # another member, and one who was never found
        with pytest.raises(ValueError, match="Nothing was saved"):
            use(save_drafts, engine, notes, branch_id=ANNA_NAGAR, campaign_type="renewal",
                drafts=[{"member_id": wrong_id, "message": message}])
    assert campaigns(engine) == before


@pytest.mark.parametrize("bad", [
    "only Rs. 999", "only rs999", "only ₹999", "for 999 rupees",
    "see www.gym.example", "see https://gym.example", "see gympulse.in", "write to hi@gym.example",
    "call 9876543210", "call 98765 43210", "call +91-98765-43210",
])
def test_a_price_link_or_phone_number_is_not_saved(engine, members, notes, bad):
    before = campaigns(engine)
    use(find_members, engine, notes, branch_id=ANNA_NAGAR, campaign_type="renewal")
    message = f"Hi {notes['members'][members[0]]['name']}, your membership ends on 21 December 2026. Renew: {bad}"
    with pytest.raises(ValueError, match="Nothing was saved.*ask the Writer"):
        use(save_drafts, engine, notes, branch_id=ANNA_NAGAR, campaign_type="renewal",
            drafts=[{"member_id": members[0], "message": message}])
    assert campaigns(engine) == before
    assert notes["saved"] == []


ASHA = {"name": "Asha", "membership_ends": "21 December 2026"}


def test_normal_messages_are_allowed():
    for message in [
        "Your membership ends on 21 December 2026. Renew 7 days before for 5% off. Team GymPulse",
        "PT comes in packages of 12 or 24 sessions. Come in. Get 1 free session. Offers for members!",
    ]:
        message = f"Hi Asha, 21 December 2026. {message}"
        assert find_problems(message, ASHA, ["Renew early and get 5% off."]) == []


def test_the_analyst_gets_the_users_own_words(notes):
    notes["request"] = "Suggest personal training to members"
    context = RunContext(run_id="1", session_id="1", dependencies={"token": "secret-token", "notes": notes})
    instructions = renewal_team.analyst_agent.instructions(context)
    assert "Suggest personal training to members" in instructions
    assert "secret-token" not in instructions


NAMES = ["Anna Nagar", "T. Nagar", "Velachery", "Adyar", "Tambaram"]


@pytest.mark.parametrize(("request_text", "named"), [
    ("Write renewal messages for Adyar", {"Adyar"}),
    ("pls writ msgs for adayar membrs", {"Adyar"}),
    ("messages for anna nagar", {"Anna Nagar"}),
    ("messages for T Nagar", {"T. Nagar"}),
    ("messages for T.Nagar this week", {"T. Nagar"}),
    ("messages for tnagar", {"T. Nagar"}),
    ("messages for velacheri and Tambaram", {"Velachery", "Tambaram"}),
    ("messages for nagar", set()),  # which one?
    ("Write renewal messages for members ending this week", set()),
    ("Tell all members about training and a longer annual plan", set()),
])
def test_which_branches_the_user_names(request_text, named):
    assert {name for name in NAMES if is_named(name, request_text)} == named


def test_the_ai_cannot_pick_a_branch_for_the_admin(engine, members, notes):
    notes["request"] = "Write renewal messages for members ending this week"
    with pytest.raises(ValueError, match="ask the user which branch.*Tambaram"):
        use(find_members, engine, notes, user=ADMIN, branch_id=ANNA_NAGAR, campaign_type="renewal")
    notes["request"] = "Write renewal messages for Tambaram"
    with pytest.raises(ValueError, match="They asked for.*Tambaram"):
        use(find_members, engine, notes, user=ADMIN, branch_id=ANNA_NAGAR, campaign_type="renewal")
    assert notes["members"] == {}

    use(find_members, engine, notes, user=ADMIN, branch_id=TAMBARAM, campaign_type="renewal")
    assert list(notes["members"]) == [members[3]]


RULES = ["3.4 Members who renew at least 7 days before the\nexpiry date get 5% off the new plan.\n"
         "5.3 We refund the months that are left, minus a 10% fee."]


@pytest.mark.parametrize(("message", "wrong"), [
    ("Get 5% off your new plan", []), ("Get 5 percent off", []), ("No offer here", []),
    ("Get 10% off PT", ["10%"]),  # 10% is in the rules, but not as a discount
    ("Get 20 per cent off", ["20%"]), ("Get 5% or even 15 % off", ["15%"]),
])
def test_only_discounts_from_the_rules(message, wrong):
    problems = find_problems(f"Hi Asha, 21 December 2026. {message}", ASHA, RULES)
    assert problems == [f"{number} is not a discount in the gym rules" for number in wrong]


def test_an_invented_discount_is_not_saved(engine, members, notes):
    before = campaigns(engine)
    use(find_members, engine, notes, branch_id=ANNA_NAGAR, campaign_type="renewal")
    notes["rules"] = RULES
    message = f"Hi {notes['members'][members[0]]['name']}, your membership ends on 21 December 2026. Get 10% off!"
    with pytest.raises(ValueError, match="Nothing was saved.*10%"):
        use(save_drafts, engine, notes, branch_id=ANNA_NAGAR, campaign_type="renewal",
            drafts=[{"member_id": members[0], "message": message}])
    assert campaigns(engine) == before


def test_no_agent_can_send(engine):
    team = renewal_team.renewal_team
    tools = [*team.tools, *(tool for agent in team.members for tool in agent.tools or [])]
    assert {tool.__name__ for tool in tools} == {
        "list_branches", "find_members", "find_offers", "read_notes", "save_drafts"
    }


# --- POST /chat -------------------------------------------------------------------


def say(url, engine):
    login = headers(token_for(engine, ADMIN))
    return httpx.post(f"{url}/chat", json={"message": "Write renewal messages"}, headers=login, timeout=60)


def pretend_run(monkeypatch, status=RunStatus.completed, saved=()):
    """Replace the manager's run with a pretend one."""

    async def arun(text, dependencies):
        dependencies["notes"]["members"].update({1: {"name": "Asha"}, 2: {"name": "Ravi"}})
        dependencies["notes"]["saved"].extend(saved)
        return SimpleNamespace(content="The manager's words", status=status)

    monkeypatch.setattr(renewal_team, "renewal_team", SimpleNamespace(arun=arun))


def test_the_answer_says_what_was_really_saved(url, engine, monkeypatch):
    pretend_run(monkeypatch, saved=[1])
    answer = say(url, engine).json()["answer"]
    assert "1 draft(s) saved. Nothing was sent" in answer
    assert "No message was saved for: Ravi." in answer

    pretend_run(monkeypatch)
    reply = say(url, engine).json()
    assert "No drafts were saved" in reply["answer"]
    assert reply["steps"][-2:] == ["Did not save any messages", "Checked the answer"]


def test_the_ai_fails(url, engine, monkeypatch):
    pretend_run(monkeypatch, status=RunStatus.error)
    response = say(url, engine)
    assert response.status_code == 503
    assert "The manager's words" not in response.text


def test_no_api_key(url, engine, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "")
    response = say(url, engine)
    assert response.status_code == 503
    assert "LLM_API_KEY" in response.json()["detail"]
