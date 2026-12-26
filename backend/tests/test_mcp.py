"""The MCP server (issue #14): the login check and the tools.

These tests start the real app on a free port and connect with a real MCP client,
the way an AI agent does. The database is a throwaway one, filled by the seed.
"""

import asyncio
from datetime import date, timedelta
from decimal import Decimal

import httpx
import httpx2  # the MCP client's own version of httpx; comes with mcp
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth.auth import create_access_token
from app.connection.database import get_session
from app.helpers.models import Base, Campaign, CampaignDraft, Member, Payment, Plan, User
from app.main import app
from app.management.dashboard import get_today
from app.mcp_server import server
from app.ml import forecast
from app.rag import store
from app.rag.chunk import Chunk
from app.seed import seed

TODAY = date(2026, 12, 18)  # fixed, so the numbers never change
ANNA_NAGAR, TAMBARAM = 1, 5  # branch ids made by the seed
ADMIN = "admin@gympulse.example"
MANAGER = "manager.annanagar@gympulse.example"


@pytest.fixture(scope="module")
def engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session, today=TODAY, joins_per_month=4)
        session.commit()
    return engine


@pytest.fixture(scope="module")
def url(engine, running_app):
    """Let the running app use the throwaway database, and return its address."""

    def test_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[get_today] = lambda: TODAY

    with pytest.MonkeyPatch.context() as patch:
        # The MCP tools don't use Depends, so their database and date are swapped here.
        patch.setattr(server, "engine", engine)
        patch.setattr(server, "get_today", lambda: TODAY)
        yield running_app
    app.dependency_overrides.clear()


def token_for(engine, email, minutes=None):
    with Session(engine) as session:
        user = session.scalars(select(User).where(User.email == email)).one()
        return create_access_token(user, minutes)


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def use_client(url, token, action, mode="auto"):
    """Connect as an AI agent would, do one action, and disconnect."""

    async def run():
        async with httpx2.AsyncClient(headers=headers(token), timeout=30) as web:
            transport = streamable_http_client(f"{url}/mcp", http_client=web)
            async with Client(transport, mode=mode) as client:
                return await action(client)

    return asyncio.run(run())


def call_tool(url, token, name, arguments=None, mode="auto"):
    return use_client(url, token, lambda client: client.call_tool(name, arguments or {}), mode)


def list_tools_status(url, request_headers=None):
    """Ask for the tool list without the MCP client, to see the plain status code."""
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    accept = {"Accept": "application/json, text/event-stream"}
    response = httpx.post(f"{url}/mcp", json=body, headers=accept | (request_headers or {}))
    return response.status_code


# --- The login check --------------------------------------------------------


def test_a_good_login_is_let_in(url, engine):
    assert list_tools_status(url, headers(token_for(engine, ADMIN))) == 200


def test_no_login_is_refused(url):
    assert list_tools_status(url) == 401


def test_a_fake_token_is_refused(url):
    assert list_tools_status(url, headers("not-a-real-token")) == 401


def test_an_expired_token_is_refused(url, engine):
    assert list_tools_status(url, headers(token_for(engine, ADMIN, minutes=-1))) == 401


def test_a_switched_off_user_is_refused(url, engine):
    email = "manager.tambaram@gympulse.example"
    token = token_for(engine, email)
    assert list_tools_status(url, headers(token)) == 200

    with Session(engine) as session:
        session.scalars(select(User).where(User.email == email)).one().is_active = False
        session.commit()

    assert list_tools_status(url, headers(token)) == 401


# --- get_branch_summary -----------------------------------------------------


def test_the_ai_can_choose_a_branch_but_not_a_user_or_role(url, engine):
    tools = use_client(url, token_for(engine, ADMIN), lambda client: client.list_tools()).tools
    tool = next(t for t in tools if t.name == "get_branch_summary")

    assert set(tool.input_schema["properties"]) == {"branch_id"}


@pytest.mark.parametrize(
    "email, branch_id, branch_name",
    [
        (ADMIN, None, "All branches"),
        (ADMIN, TAMBARAM, "Tambaram"),
        (MANAGER, None, "Anna Nagar"),  # a manager gets their own branch without asking
        (MANAGER, ANNA_NAGAR, "Anna Nagar"),
    ],
)
def test_summary_has_the_same_numbers_as_the_dashboard(url, engine, email, branch_id, branch_name):
    token = token_for(engine, email)
    arguments = {} if branch_id is None else {"branch_id": branch_id}

    result = call_tool(url, token, "get_branch_summary", arguments)
    dashboard = httpx.get(f"{url}/dashboard/kpis", params=arguments, headers=headers(token)).json()

    assert not result.is_error
    assert result.structured_content == dashboard | {"branch_name": branch_name}
    assert dashboard["active_members"] > 0


def test_a_manager_cannot_see_another_branch(url, engine):
    result = call_tool(url, token_for(engine, MANAGER), "get_branch_summary", {"branch_id": TAMBARAM})

    assert result.is_error
    assert result.structured_content is None
    assert "Managers can only see their own branch" in result.content[0].text


def test_a_branch_that_does_not_exist(url, engine):
    result = call_tool(url, token_for(engine, ADMIN), "get_branch_summary", {"branch_id": 99})

    assert result.is_error
    assert "There is no branch 99" in result.content[0].text


def test_older_mcp_clients_work_too(url, engine):
    result = call_tool(url, token_for(engine, MANAGER), "get_branch_summary", mode="legacy")

    assert result.structured_content["branch_name"] == "Anna Nagar"


# --- The list of tools ------------------------------------------------------


def test_the_ai_sees_all_the_tools(url, engine):
    tools = use_client(url, token_for(engine, ADMIN), lambda client: client.list_tools()).tools

    assert {tool.name for tool in tools} == {
        "get_branch_summary",
        "get_expiring_members",
        "get_member_profile",
        "get_revenue",
        "forecast_revenue",
        "plan_revenue_target",
        "search_rules",
        "save_campaign_drafts",
        "mark_campaign_sent",
        "list_branches",
        "find_members",
    }


# --- get_expiring_members ---------------------------------------------------


def test_expiring_members_match_the_dashboard(url, engine):
    token = token_for(engine, MANAGER)
    result = call_tool(url, token, "get_expiring_members", {"days": 7}).structured_content
    summary = call_tool(url, token, "get_branch_summary").structured_content

    assert result["branch_name"] == "Anna Nagar"
    assert result["total"] == len(result["members"]) == summary["expiring_in_7_days"] > 0
    dates = [member["expiry_date"] for member in result["members"]]
    assert dates == sorted(dates)
    assert "2026-12-18" <= dates[0] and dates[-1] <= "2026-12-25"
    assert {member["branch_id"] for member in result["members"]} == {ANNA_NAGAR}


def test_a_long_list_is_cut_but_the_total_is_right(url, engine):
    result = call_tool(url, token_for(engine, ADMIN), "get_expiring_members", {"days": 365})

    with Session(engine) as session:
        everyone = session.scalars(
            select(Member).where(Member.expiry_date.between(TODAY, TODAY + timedelta(days=365)))
        ).all()
    assert len(everyone) > 50
    assert result.structured_content["total"] == len(everyone)
    assert len(result.structured_content["members"]) == 50


@pytest.mark.parametrize("days", [-1, 366])
def test_days_must_make_sense(url, engine, days):
    assert call_tool(url, token_for(engine, ADMIN), "get_expiring_members", {"days": days}).is_error


# --- get_member_profile -----------------------------------------------------


def a_member_of(engine, branch_id):
    with Session(engine) as session:
        return session.scalars(select(Member).where(Member.branch_id == branch_id)).first()


def test_member_profile(url, engine):
    member = a_member_of(engine, ANNA_NAGAR)
    result = call_tool(url, token_for(engine, MANAGER), "get_member_profile", {"member_id": member.id})
    profile = result.structured_content

    assert (profile["full_name"], profile["branch_name"]) == (member.full_name, "Anna Nagar")
    assert profile["is_active"] == (member.expiry_date >= TODAY)
    with Session(engine) as session:
        assert profile["plan_name"] == session.get(Plan, member.plan_id).name
        newest_first = session.scalars(
            select(Payment.paid_on).where(Payment.member_id == member.id).order_by(Payment.paid_on.desc())
        ).all()
    assert [payment["paid_on"] for payment in profile["last_payments"]] == [
        paid_on.isoformat() for paid_on in newest_first[:5]
    ]


def test_member_profile_has_no_phone_or_email(url, engine):
    member = a_member_of(engine, ANNA_NAGAR)
    result = call_tool(url, token_for(engine, ADMIN), "get_member_profile", {"member_id": member.id})

    assert not result.is_error
    assert "phone" not in result.structured_content
    assert "email" not in result.structured_content


def test_a_manager_cannot_tell_if_a_member_of_another_branch_exists(url, engine):
    token = token_for(engine, MANAGER)
    other_id = a_member_of(engine, TAMBARAM).id
    other = call_tool(url, token, "get_member_profile", {"member_id": other_id})
    missing = call_tool(url, token, "get_member_profile", {"member_id": 999_999})

    assert other.is_error and missing.is_error
    # Apart from the number, both messages are the same.
    assert other.content[0].text.replace(str(other_id), "X") == missing.content[0].text.replace("999999", "X")


# --- get_revenue ------------------------------------------------------------


def test_revenue_without_dates_is_this_month(url, engine):
    token = token_for(engine, MANAGER)
    result = call_tool(url, token, "get_revenue").structured_content
    summary = call_tool(url, token, "get_branch_summary").structured_content

    assert (result["start_date"], result["end_date"]) == ("2026-12-01", "2026-12-18")
    assert result["revenue"] == summary["revenue_this_month"]


def test_revenue_between_two_dates(url, engine):
    dates = {"start_date": "2026-10-01", "end_date": "2026-10-31"}
    result = call_tool(url, token_for(engine, ADMIN), "get_revenue", {"branch_id": TAMBARAM, **dates})

    with Session(engine) as session:
        amounts = session.scalars(select(Payment.amount).where(
            Payment.branch_id == TAMBARAM,
            Payment.paid_on >= date(2026, 10, 1),
            Payment.paid_on <= date(2026, 10, 31),
        )).all()
    assert Decimal(result.structured_content["revenue"]) == sum(amounts) > 0


def test_revenue_dates_in_the_wrong_order(url, engine):
    dates = {"start_date": "2026-10-31", "end_date": "2026-10-01"}
    result = call_tool(url, token_for(engine, ADMIN), "get_revenue", dates)

    assert result.is_error
    assert "must not be after" in result.content[0].text


# --- forecast_revenue and plan_revenue_target -------------------------------


@pytest.fixture(scope="module")
def made(engine):
    with Session(engine) as session:
        return forecast.make_forecast(session, TODAY)


def test_forecast_is_the_same_as_the_api(url, engine, made):
    forecast.save_forecast(made)
    token = token_for(engine, MANAGER)
    result = call_tool(url, token, "forecast_revenue")
    api = httpx.get(f"{url}/forecast/revenue", headers=headers(token)).json()

    assert result.structured_content == api
    assert api["branch_name"] == "Anna Nagar"


def test_plan_is_the_same_as_the_api(url, engine, made):
    forecast.save_forecast(made)
    admin = token_for(engine, ADMIN)
    goal = {"branch_id": ANNA_NAGAR, "target_amount": 9_000_000}
    assert httpx.put(f"{url}/targets", json=goal, headers=headers(admin)).status_code == 200

    for mix in ({}, {"pt": 50, "renewals": 50}):
        arguments = {"branch_id": ANNA_NAGAR, **mix}
        result = call_tool(url, admin, "plan_revenue_target", arguments)
        api = httpx.get(f"{url}/targets/plan", params=arguments, headers=headers(admin)).json()
        assert result.structured_content == api
        assert api["gap"] > 0


def test_plan_without_a_goal_gives_the_forecast(url, engine, made):
    forecast.save_forecast(made)
    result = call_tool(url, token_for(engine, ADMIN), "plan_revenue_target", {"branch_id": 5})

    assert not result.is_error
    assert result.structured_content["target"] is None
    assert result.structured_content["forecast"] == made["forecasts"]["5"]["next_quarter"]["guess"]


def test_the_ai_is_told_when_there_is_no_forecast(url, engine):
    result = call_tool(url, token_for(engine, ADMIN), "forecast_revenue")

    assert result.is_error
    assert "No forecast yet" in result.content[0].text


def test_the_admin_must_pick_a_branch_for_a_plan(url, engine):
    result = call_tool(url, token_for(engine, ADMIN), "plan_revenue_target")

    assert result.is_error
    assert "Pick a branch" in result.content[0].text


# --- search_rules -----------------------------------------------------------


def test_search_rules(url, engine):
    store.save_chunks([
        Chunk("4. Freezing\n4.1 You can freeze your membership.", "4. Freezing", 1),
        Chunk("9. Clothing\n9.1 Wear clean shoes.", "9. Clothing", 2),
    ])
    question = {"question": "What shoes should I wear?"}
    result = call_tool(url, token_for(engine, MANAGER), "search_rules", question)

    matches = result.structured_content["result"]
    assert (matches[0]["section"], matches[0]["page"]) == ("9. Clothing", 2)


def test_the_ai_is_told_when_there_are_no_rules(url, engine):
    result = call_tool(url, token_for(engine, ADMIN), "search_rules", {"question": "Any rules?"})

    assert result.is_error
    assert "No gym rules yet" in result.content[0].text


def test_the_ai_is_told_when_the_search_is_not_available(url, engine, monkeypatch):
    def no_key(question):
        raise store.AINotAvailable("The AI is not set up yet")

    monkeypatch.setattr(store, "search_rules", no_key)
    result = call_tool(url, token_for(engine, ADMIN), "search_rules", {"question": "Any rules?"})

    assert result.is_error
    assert "The AI is not set up yet" in result.content[0].text


# --- save_campaign_drafts ---------------------------------------------------


def some_member_ids(engine, branch_id, how_many=2):
    with Session(engine) as session:
        return list(session.scalars(
            select(Member.id).where(Member.branch_id == branch_id).order_by(Member.id).limit(how_many)
        ))


def renewal(member_ids, **more):
    messages = [{"member_id": member_id, "message": "Time to renew!"} for member_id in member_ids]
    return {"campaign_type": "renewal", "messages": messages, **more}


def count_campaigns(engine):
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Campaign))


def test_drafts_are_saved_and_not_approved(url, engine):
    member_ids = some_member_ids(engine, ANNA_NAGAR)
    result = call_tool(url, token_for(engine, MANAGER), "save_campaign_drafts", renewal(member_ids))

    saved = result.structured_content
    assert (saved["branch_name"], saved["status"], saved["drafts_saved"]) == ("Anna Nagar", "draft", 2)
    with Session(engine) as session:
        campaign = session.get(Campaign, saved["campaign_id"])
        assert (campaign.branch_id, campaign.campaign_type, campaign.status) == (ANNA_NAGAR, "renewal", "draft")
        assert session.get(User, campaign.created_by).email == MANAGER
        assert {draft.member_id for draft in campaign.drafts} == set(member_ids)
        assert {(draft.message, draft.status, draft.approved_by) for draft in campaign.drafts} == {
            ("Time to renew!", "draft", None)
        }


def test_one_member_of_another_branch_stops_the_whole_campaign(url, engine):
    before = count_campaigns(engine)
    outsider = some_member_ids(engine, TAMBARAM, 1)
    member_ids = some_member_ids(engine, ANNA_NAGAR) + outsider
    result = call_tool(url, token_for(engine, MANAGER), "save_campaign_drafts", renewal(member_ids))

    assert result.is_error
    assert f"not in Anna Nagar: {outsider}" in result.content[0].text
    assert count_campaigns(engine) == before


@pytest.mark.parametrize("email, change, reason", [
    (MANAGER, {"branch_id": TAMBARAM}, "Managers can only see their own branch"),
    (ADMIN, {}, "Pick a branch"),
    (MANAGER, {"campaign_type": "spam"}, "campaign_type"),
    (MANAGER, {"messages": []}, "messages"),
    (MANAGER, {"messages": [{"member_id": 1, "message": "   "}]}, "message"),
    (MANAGER, {"messages": [{"member_id": 1, "message": "Hi"}] * 2}, "only one message for each member"),
])
def test_bad_campaigns_are_refused(url, engine, email, change, reason):
    before = count_campaigns(engine)
    arguments = renewal(some_member_ids(engine, ANNA_NAGAR)) | change
    result = call_tool(url, token_for(engine, email), "save_campaign_drafts", arguments)

    assert result.is_error
    assert reason in result.content[0].text
    assert count_campaigns(engine) == before


# --- mark_campaign_sent -----------------------------------------------------


def make_campaign(engine, status, draft_statuses, branch_id=ANNA_NAGAR, approved=True):
    """Save a campaign directly in the database, as if a person had checked its messages."""
    member_ids = some_member_ids(engine, branch_id, len(draft_statuses))
    with Session(engine) as session:
        admin_id = session.scalar(select(User.id).where(User.email == ADMIN))
        campaign = Campaign(branch_id=branch_id, campaign_type="renewal", status=status, drafts=[
            CampaignDraft(
                member_id=member_id,
                message="Hi",
                status=draft_status,
                approved_by=admin_id if approved and draft_status == "approved" else None,
            )
            for member_id, draft_status in zip(member_ids, draft_statuses)
        ])
        session.add(campaign)
        session.commit()
        return campaign.id


def statuses(engine, campaign_id):
    with Session(engine) as session:
        campaign = session.get(Campaign, campaign_id)
        return campaign.status, sorted(draft.status for draft in campaign.drafts)


def test_an_approved_campaign_is_marked_as_sent_once(url, engine):
    token = token_for(engine, MANAGER)
    campaign_id = make_campaign(engine, "approved", ["approved", "approved", "rejected"])
    result = call_tool(url, token, "mark_campaign_sent", {"campaign_id": campaign_id})

    assert result.structured_content["messages_sent"] == 2
    assert statuses(engine, campaign_id) == ("sent", ["rejected", "sent", "sent"])
    with Session(engine) as session:
        assert session.get(Campaign, campaign_id).sent_at is not None

    again = call_tool(url, token, "mark_campaign_sent", {"campaign_id": campaign_id})
    assert again.is_error
    assert "already marked as sent" in again.content[0].text


def test_the_ai_cannot_send_its_own_drafts(url, engine):
    token = token_for(engine, MANAGER)
    drafts = renewal(some_member_ids(engine, ANNA_NAGAR))
    campaign_id = call_tool(url, token, "save_campaign_drafts", drafts).structured_content["campaign_id"]
    result = call_tool(url, token, "mark_campaign_sent", {"campaign_id": campaign_id})

    assert result.is_error
    assert "a person has to approve it first" in result.content[0].text
    assert statuses(engine, campaign_id) == ("draft", ["draft", "draft"])


@pytest.mark.parametrize("draft_statuses, approved, reason", [
    (["approved", "draft"], True, "nobody has approved or rejected"),
    (["approved"], False, "nobody has approved or rejected"),  # approved, but by nobody
    (["rejected"], True, "no approved messages"),
    ([], True, "no approved messages"),
])
def test_every_message_must_be_checked_by_a_person(url, engine, draft_statuses, approved, reason):
    campaign_id = make_campaign(engine, "approved", draft_statuses, approved=approved)
    result = call_tool(url, token_for(engine, ADMIN), "mark_campaign_sent", {"campaign_id": campaign_id})

    assert result.is_error
    assert reason in result.content[0].text
    assert statuses(engine, campaign_id) == ("approved", sorted(draft_statuses))


def test_a_manager_cannot_mark_a_campaign_of_another_branch(url, engine):
    campaign_id = make_campaign(engine, "approved", ["approved"], branch_id=TAMBARAM)
    result = call_tool(url, token_for(engine, MANAGER), "mark_campaign_sent", {"campaign_id": campaign_id})

    assert result.is_error
    assert f"There is no campaign {campaign_id} that you can see" in result.content[0].text
    assert statuses(engine, campaign_id) == ("approved", ["approved"])


# --- find_members (issue #17) -----------------------------------------------


def find(url, engine, email=ADMIN, **arguments):
    result = call_tool(url, token_for(engine, email), "find_members", arguments)
    assert not result.is_error, result.content[0].text
    return result.structured_content


def test_find_members_by_a_part_of_the_name(url, engine):
    with Session(engine) as session:
        first_name = session.scalars(select(Member.full_name)).first().split()[0]
        expected = set(session.scalars(select(Member.id).where(Member.full_name.contains(first_name))))

    found = find(url, engine, name=f"  {first_name.upper()} ")
    assert found["total"] == len(expected)
    assert len(found["members"]) == min(len(expected), 50)
    assert {member["member_id"] for member in found["members"]} <= expected
    assert "phone" not in found["members"][0] and "email" not in found["members"][0]


def test_a_manager_only_finds_members_of_their_own_branch(url, engine):
    with Session(engine) as session:
        names = session.scalars(select(Member.full_name).where(Member.branch_id == TAMBARAM)).all()
    for name in set(names[:5]):
        assert all(m["branch_name"] == "Anna Nagar" for m in find(url, engine, MANAGER, name=name)["members"])


def test_high_risk_members_are_the_same_as_on_the_dashboard(url, engine):
    with Session(engine) as session:
        active = session.scalars(select(Member).where(Member.expiry_date >= TODAY).limit(3)).all()
        ended = session.scalars(select(Member).where(Member.expiry_date < TODAY)).first()
        before = {member.id: (member.churn_risk, member.churn_score) for member in [*active, ended]}
        for member, score in zip([*active, ended], [0.7, 0.9, 0.8, 0.99]):
            member.churn_risk, member.churn_score = "high", score
        in_order = [active[1].id, active[2].id, active[0].id]
        ended_id = ended.id
        session.commit()
    try:
        found = find(url, engine, churn_risk="high")
        summary = call_tool(url, token_for(engine, ADMIN), "get_branch_summary").structured_content
    finally:  # the other tests use the same database
        with Session(engine) as session:
            for member_id, (risk, score) in before.items():
                member = session.get(Member, member_id)
                member.churn_risk, member.churn_score = risk, score
            session.commit()

    ids = [member["member_id"] for member in found["members"]]
    assert found["total"] == summary["high_risk_members"]
    assert [member_id for member_id in ids if member_id in in_order] == in_order  # highest risk first
    assert ended_id not in ids


def test_a_percent_sign_does_not_find_everyone(url, engine):
    assert find(url, engine, name="%%")["total"] == 0


@pytest.mark.parametrize("arguments", [{}, {"name": " "}, {"churn_risk": "extreme"}])
def test_find_members_needs_a_real_search(url, engine, arguments):
    assert call_tool(url, token_for(engine, ADMIN), "find_members", arguments).is_error


# --- Every tool: role and branch checks (issue #15) -------------------------

NO_BRANCH = "Managers can only see their own branch"

# For each tool: how a manager of Anna Nagar could try to reach Tambaram, and the refusal.
# Each function gets the database, and returns the arguments for the call.
CROSS_BRANCH_CALLS = {
    "get_branch_summary": (lambda engine: {"branch_id": TAMBARAM}, NO_BRANCH),
    "get_expiring_members": (lambda engine: {"branch_id": TAMBARAM}, NO_BRANCH),
    "find_members": (lambda engine: {"name": "an", "branch_id": TAMBARAM}, NO_BRANCH),
    "get_member_profile": (
        lambda engine: {"member_id": a_member_of(engine, TAMBARAM).id},
        "There is no member",
    ),
    "get_revenue": (lambda engine: {"branch_id": TAMBARAM}, NO_BRANCH),
    "forecast_revenue": (lambda engine: {"branch_id": TAMBARAM}, NO_BRANCH),
    "plan_revenue_target": (lambda engine: {"branch_id": TAMBARAM}, NO_BRANCH),
    "save_campaign_drafts": (
        lambda engine: renewal(some_member_ids(engine, TAMBARAM), branch_id=TAMBARAM),
        NO_BRANCH,
    ),
    "mark_campaign_sent": (
        lambda engine: {"campaign_id": make_campaign(engine, "approved", ["approved"], branch_id=TAMBARAM)},
        "There is no campaign",
    ),
}

# The gym rules are the same for every branch, so there is nothing to refuse.
SAME_FOR_EVERY_BRANCH = {"search_rules"}

# These tools have no branch to ask for: they always use the user's own. Tested on their own.
NOTHING_TO_ASK = {"list_branches"}


def all_tools(url, engine):
    return use_client(url, token_for(engine, ADMIN), lambda client: client.list_tools()).tools


def test_no_tool_is_forgotten(url, engine):
    """A new tool fails here until it is added to one of the three lists above."""
    known = set(CROSS_BRANCH_CALLS) | SAME_FOR_EVERY_BRANCH | NOTHING_TO_ASK
    assert {tool.name for tool in all_tools(url, engine)} == known


def test_list_branches_shows_a_manager_only_their_own(url, engine):
    def branch_names(email):
        result = call_tool(url, token_for(engine, email), "list_branches")
        return [branch["branch_name"] for branch in result.structured_content["result"]]

    assert branch_names(ADMIN) == ["Anna Nagar", "T. Nagar", "Velachery", "Adyar", "Tambaram"]
    assert branch_names(MANAGER) == ["Anna Nagar"]


@pytest.mark.parametrize("tool", CROSS_BRANCH_CALLS)
def test_every_tool_refuses_another_branch(url, engine, tool):
    make_arguments, reason = CROSS_BRANCH_CALLS[tool]
    result = call_tool(url, token_for(engine, MANAGER), tool, make_arguments(engine))

    assert result.is_error
    assert result.structured_content is None  # no data comes along with the refusal
    assert reason in result.content[0].text


def test_the_ai_cannot_choose_a_user_or_role_in_any_tool(url, engine):
    for tool in all_tools(url, engine):
        inputs = set(tool.input_schema["properties"])
        assert not inputs & {"user", "user_id", "email", "role", "token"}, tool.name


def test_a_manager_who_moves_loses_the_old_branch_at_once(url, engine):
    """The branch is read from the database on every call, so an old token does not keep old rights."""
    token = token_for(engine, MANAGER)

    def move_to(branch_id):
        with Session(engine) as session:
            session.scalars(select(User).where(User.email == MANAGER)).one().branch_id = branch_id
            session.commit()

    move_to(TAMBARAM)
    try:
        now = call_tool(url, token, "get_branch_summary")
        old = call_tool(url, token, "get_branch_summary", {"branch_id": ANNA_NAGAR})
    finally:
        move_to(ANNA_NAGAR)

    assert now.structured_content["branch_name"] == "Tambaram"
    assert old.is_error
