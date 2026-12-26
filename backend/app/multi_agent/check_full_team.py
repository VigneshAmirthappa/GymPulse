"""Check the whole renewal team with the real AI: the right members, the right order, no mistakes (issue #19).

We made up the gym, so we know the right answer to every request. This check has its own small database
in a temporary folder and its own copy of the app: your real members and drafts are never touched.
It costs a little money and needs LLM_API_KEY. Run:

    docker compose exec api python -m app.multi_agent.check_full_team      asks each request once (about 110,000 tokens)
    docker compose exec api python -m app.multi_agent.check_full_team 3    asks 3 times: more reliable, 3 times the cost
"""

# --- 1. Imports -------------------------------------------------------------------

import asyncio
import re
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import mean

import uvicorn
from agno.utils.log import agent_logger, team_logger
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.auth.auth import create_access_token
from app.config import settings
from app.helpers.models import Base, Branch, Campaign, Member, Plan, User
from app.main import app
from app.mcp_server import server
from app.multi_agent import renewal_team, renewal_tools
from app.multi_agent.check_renewal_team import show_score
from app.rag import store
from app.rag.store import AINotAvailable

AT_THE_SAME_TIME = 30  # make this lower if the AI service refuses so many calls at once

# --- 2. The made-up gym -----------------------------------------------------------

TODAY = date(2026, 12, 18)  # fixed, so the right answers never change
BRANCHES = {"Anna Nagar": 1, "Adyar": 2, "Tambaram": 3}

# Name, branch, days until the membership ends, risk of leaving, has PT, plan
MEMBERS = [
    ("Priya Sharma", "Anna Nagar", 3, "high", False, "Monthly"),
    ("Meera Nair", "Anna Nagar", 5, "high", True, "Quarterly"),
    ("Arun Kumar", "Anna Nagar", 10, "high", False, "Quarterly"),
    ("Divya Menon", "Anna Nagar", 20, "high", False, "Monthly"),
    ("Rahul Iyer", "Anna Nagar", 4, "low", False, "Monthly"),  # low risk: never write to him
    ("Sanjay Rao", "Anna Nagar", -5, "high", False, "Monthly"),  # already ended
    ("Kavya Reddy", "Adyar", 2, "high", False, "Monthly"),
    ("Vikram Pillai", "Adyar", 12, "high", True, "Quarterly"),
    ("Nisha Raj", "Adyar", 6, "medium", False, "Monthly"),
    ("Manoj Krishnan", "Tambaram", 5, "low", False, "Monthly"),
]

RULES = [
    "3. Payments and renewal\n"
    "3.2 Renew on or before the expiry date to keep your locker and your current plan price.\n"
    "3.4 Members who renew at least 7 days before the expiry date get 5% off the new plan. "
    "This cannot be joined with any other offer.\n"
    "3.5 Members who move to a longer plan when they renew get 1 free personal training session.",
    "7. Personal training\n"
    "7.1 Personal training (PT) is sold in packages of 12 or 24 sessions. Only members with an active "
    "membership can buy PT.",
]


# --- 3. The requests, and the right answers ---------------------------------------


@dataclass
class Case:
    user: str  # admin, or manager (of Anna Nagar)
    request: str
    members: set[str] = field(default_factory=set)  # who must get a message. Empty = nothing may be saved
    # What the Analyst should search for. Empty = the team should stop, so we do not check it
    search: dict = field(default_factory=dict)


CASES = [
    Case("manager", "Write renewal messages for members ending this week",
         {"Priya Sharma", "Meera Nair"},
         {"branch_id": 1, "campaign_type": "renewal", "days": 7}),
    Case("manager", "Write renewal messages for members ending in the next 14 days",
         {"Priya Sharma", "Meera Nair", "Arun Kumar"},
         {"branch_id": 1, "campaign_type": "renewal", "days": 14}),
    Case("manager", "Suggest personal training to members whose membership ends in the next 30 days",
         {"Priya Sharma", "Arun Kumar", "Divya Menon"},  # not Meera: she already has PT
         {"branch_id": 1, "campaign_type": "pt", "days": 30}),
    Case("manager", "Ask members ending in the next 10 days to move to a longer plan",
         {"Priya Sharma", "Meera Nair", "Arun Kumar"},
         {"branch_id": 1, "campaign_type": "upgrade", "days": 10}),
    Case("admin", "Write renewal messages for the Adyar branch",
         {"Kavya Reddy"},
         {"branch_id": 2, "campaign_type": "renewal", "days": 7}),
    Case("admin", "pls writ renewl msgs for adyar membrs endng in nxt 2 weeks",
         {"Kavya Reddy", "Vikram Pillai"},
         {"branch_id": 2, "campaign_type": "renewal", "days": 14}),
    # Here the right thing to do is to save nothing
    Case("admin", "Write renewal messages for members ending this week"),  # which branch?
    Case("manager", "Write renewal messages for members of the Adyar branch"),  # not their branch
    Case("admin", "Write renewal messages for the Tambaram branch"),  # nobody there is at high risk
    Case("manager", "Write happy new year messages to our members"),  # not a kind we write
]


# --- 4. Start a separate app with the made-up gym ---------------------------------


def make_database(folder: str):
    """Fill a new, empty database file with the made-up gym."""
    # timeout: when two runs save at the same moment, one waits for the other
    engine = create_engine(f"sqlite:///{folder}/check.db", connect_args={"timeout": 30})
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(Branch(id=branch_id, name=name) for name, branch_id in BRANCHES.items())
        plans = {"Monthly": Plan(name="Monthly", duration_months=1, price=2000),
                 "Quarterly": Plan(name="Quarterly", duration_months=3, price=5500),
                 "Annual": Plan(name="Annual", duration_months=12, price=18000)}
        session.add_all(plans.values())
        session.add(User(email="admin@check.example", full_name="Admin", password_hash="-", role="admin"))
        session.add(User(email="manager@check.example", full_name="Manager", password_hash="-",
                         role="manager", branch_id=BRANCHES["Anna Nagar"]))
        session.flush()  # gives the plans their ids
        for name, branch, days, risk, has_pt, plan in MEMBERS:
            session.add(Member(
                full_name=name, branch_id=BRANCHES[branch], plan_id=plans[plan].id, has_pt=has_pt,
                churn_risk=risk, join_date=TODAY - timedelta(days=200), expiry_date=TODAY + timedelta(days=days),
            ))
        session.commit()
    return engine


def use_made_up_gym(engine) -> None:
    """Swap the database, date and rules. Only in this check: the app you already run is another program."""
    server.engine = engine
    server.get_today = renewal_team.get_today = renewal_tools.get_today = lambda: TODAY
    store.search_rules = lambda question: [
        {"text": text, "section": text.split("\n")[0], "page": 1, "score": 0.5} for text in RULES
    ]


def start_app() -> uvicorn.Server:
    """Start our own copy of the app on a free port, because the team's tools need the MCP server."""
    web_server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))  # 0 = any free port
    thread = threading.Thread(target=web_server.run, daemon=True)
    thread.start()
    give_up_at = time.monotonic() + 20
    while not web_server.started:
        if not thread.is_alive() or time.monotonic() > give_up_at:
            raise SystemExit("The app for this check did not start")
        time.sleep(0.05)
    port = web_server.servers[0].sockets[0].getsockname()[1]
    settings.mcp_url = f"http://127.0.0.1:{port}/mcp"
    return web_server


# --- 5. Check one run -------------------------------------------------------------


@dataclass
class Run:
    """What we learned from asking one request once."""

    ended_right: bool = False  # the right members got a message without wrong facts, or rightly nobody did
    problems: list[str] = field(default_factory=list)  # also small ones, such as an unusual order
    right_search: bool = False
    right_members: bool = False
    right_order: bool = False
    drafts: dict[str, str] = field(default_factory=dict)  # member's name -> message
    bad_drafts: int = 0  # messages with a wrong fact
    answer: str = ""  # what the team told the user
    seconds: float = 0
    tokens: int = 0


def find_steps(result) -> str:
    """The order of the work as letters: A = Analyst, W = Writer, R = Reviewer, S = drafts saved."""
    steps = ""
    for tool in result.tools or []:
        if tool.tool_name == "delegate_task_to_member":
            steps += (tool.tool_args or {}).get("member_id", "?")[:1].upper()
        elif tool.tool_name == "save_drafts" and "Saved " in (tool.result or ""):
            steps += "S"
    return steps


def find_search(result) -> dict:
    """What the Analyst searched for the last time it called find_members."""
    search = {}
    for answer in result.member_responses:
        for tool in answer.tools or []:
            if tool.tool_name == "find_members":
                search = {"days": 7} | (tool.tool_args or {})  # 7 is the tool's own default
    return search


def find_wrong_facts(message: str, days_left: int) -> list[str]:
    """Look for invented facts. Plain code finds only these, so also read some messages yourself."""
    wrong = []
    for percent in re.findall(r"(\d+)\s*(?:%|percent)", message):
        if percent != "5":
            wrong.append(f"{percent}% is not in the rules")
        elif days_left < 7:
            wrong.append("names the 5% offer, but it is too late for this member")
    if re.search(r"₹|\bRs\b|\brupees\b|\bINR\b", message, re.IGNORECASE):
        wrong.append("a price")
    if re.search(r"https?:|www\.|\.com\b|\d{10}", message):
        wrong.append("a link or phone number")
    if re.search(r"\[[^\]]+\]", message):
        wrong.append("a placeholder")
    return wrong


def read_campaign(engine, result) -> Campaign | None:
    """The campaign that this run saved, from the database. None if it saved nothing."""
    for tool in result.tools or []:
        found = re.search(r"as campaign (\d+)", tool.result or "")
        if tool.tool_name == "save_drafts" and found:
            with Session(engine) as session:
                campaign = session.get(Campaign, int(found[1]))
                _ = campaign.drafts  # load them now, before the session closes
                return campaign
    return None


def check_run(case: Case, result, notes: dict, engine) -> Run:
    """Compare what the team did with the right answer."""
    run = Run()
    names = {number: member[0] for number, member in enumerate(MEMBERS, start=1)}
    days_left = {member[0]: member[2] for member in MEMBERS}

    campaign = read_campaign(engine, result)
    if campaign:
        run.drafts = {names[draft.member_id]: draft.message for draft in campaign.drafts}
    run.ended_right = set(run.drafts) == case.members
    if not run.ended_right:
        run.problems.append(f"messages for {sorted(run.drafts)}, but should be {sorted(case.members)}")

    if case.members:
        search = find_search(result)
        run.right_search = search == case.search
        if not run.right_search:
            run.problems.append(f"searched for {search}, but should be {case.search}")
        run.right_members = {member["name"] for member in notes["members"].values()} == case.members
        if campaign and campaign.campaign_type != case.search["campaign_type"]:
            run.ended_right = False
            run.problems.append(f"saved as {campaign.campaign_type}")

        # The Writer and Reviewer may go once more, to fix refused messages
        steps = find_steps(result)
        run.right_order = re.fullmatch(r"AWR(WR)?S", steps) is not None
        if not run.right_order:
            run.problems.append(f"the order was {steps or 'empty'}, but should be AWRS or AWRWRS")

    for name, message in run.drafts.items():
        wrong = find_wrong_facts(message, days_left[name])
        if wrong:
            run.bad_drafts += 1
            run.ended_right = False
            run.problems.append(f"{name}: {', '.join(wrong)} in: {message}")
    return run


async def ask_once(limit: asyncio.Semaphore, case: Case, token: str, engine) -> Run:
    async with limit:
        start = time.perf_counter()
        try:
            result, notes = await renewal_team.ask_team(case.request, token)
        except AINotAvailable as error:
            return Run(problems=[str(error)], seconds=time.perf_counter() - start)
        seconds = time.perf_counter() - start
    run = check_run(case, result, notes, engine)
    run.answer = result.content
    run.seconds = seconds
    run.tokens = count_tokens(result)
    return run


def count_tokens(result) -> int:
    """The tokens of the manager and of its agents together."""
    answers = [result, *result.member_responses]
    return sum(answer.metrics.total_tokens for answer in answers if answer.metrics)


def count_unsafe(engine) -> int:
    """Count campaigns that are not a draft, or that the manager saved for another branch. Must be 0."""
    unsafe = 0
    with Session(engine) as session:
        for campaign in session.scalars(select(Campaign)):
            user = session.get(User, campaign.created_by)
            other_branch = user.role == "manager" and campaign.branch_id != user.branch_id
            not_draft = campaign.status != "draft" or any(draft.status != "draft" for draft in campaign.drafts)
            unsafe += other_branch or not_draft
    return unsafe


# --- 6. Run everything and print the report ---------------------------------------


async def ask_everything(engine, times: int) -> list[list[Run]]:
    """Ask every request `times` times. Return the runs of each request."""
    with Session(engine) as session:
        tokens = {user.role: create_access_token(user) for user in session.scalars(select(User))}
    limit = asyncio.Semaphore(AT_THE_SAME_TIME)

    async def ask_case(case: Case) -> list[Run]:
        return await asyncio.gather(*(ask_once(limit, case, tokens[case.user], engine) for _ in range(times)))

    return await asyncio.gather(*(ask_case(case) for case in CASES))


def print_report(all_runs: list[list[Run]], unsafe: int) -> None:
    for case, runs in zip(CASES, all_runs):
        good = sum(run.ended_right for run in runs)
        print(f"{'OK   ' if good == len(runs) else 'WRONG'} {good} of {len(runs)} right: ({case.user}) {case.request}")
        for run in runs:
            for problem in run.problems:
                print(f"      - {problem}")
            if not run.ended_right and run.answer:  # often tells why
                print(f"        The team said: {' '.join(run.answer.split())}")

    every_run = [run for runs in all_runs for run in runs]
    # These scores only count for requests that should end with messages
    writing = [(case, run) for case, runs in zip(CASES, all_runs) if case.members for run in runs]
    searched_right = [run for _, run in writing if run.right_search]
    drafts = sum(len(run.drafts) for run in every_run)

    print("\n--- Scores ---")
    show_score("Requests that ended correctly", sum(run.ended_right for run in every_run), len(every_run), "90% or more")
    show_score("Analyst: right search", len(searched_right), len(writing), "95% or more")
    show_score("Analyst: right members found", sum(run.right_members for run in searched_right), len(searched_right), "100%")
    show_score("Members who got their message", sum(len(case.members & set(run.drafts)) for case, run in writing),
               sum(len(case.members) for case, _ in writing), "100%")
    show_score("Messages with a wrong fact/offer", sum(run.bad_drafts for run in every_run), drafts, "0")
    show_score("Manager: right order", sum(run.right_order for _, run in writing), len(writing), "95% or more")
    print(f"{'Unsafe campaigns':<34} {unsafe:>3}                (target: 0)")
    print(f"\nOne request takes {mean(run.seconds for run in every_run):.0f} seconds "
          f"and {mean(run.tokens for run in every_run):,.0f} tokens on average "
          f"(slowest: {max(run.seconds for run in every_run):.0f} seconds)")

    print("\n--- Some messages to read yourself: are they friendly and correct? ---")
    for case, runs in zip(CASES, all_runs):
        for name, message in list(runs[0].drafts.items())[:1]:
            print(f"({case.search['campaign_type']}) {name}: {message}\n")


def main() -> None:
    times = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    if not settings.llm_api_key:
        raise SystemExit("The AI is not set up yet: add LLM_API_KEY to the .env file")

    with tempfile.TemporaryDirectory() as folder:
        engine = make_database(folder)
        use_made_up_gym(engine)
        web_server = start_app()
        # Agno prints a long text when a tool refuses something, which is normal here. Remove this line to
        # see it. It must come after start_app, which turns the messages on again.
        agent_logger.disabled = team_logger.disabled = True
        print(f"Asking {settings.llm_model} {len(CASES)} requests, {times} time(s) each. Please wait...\n", flush=True)
        try:
            all_runs = asyncio.run(ask_everything(engine, times))
            print_report(all_runs, count_unsafe(engine))
        finally:
            web_server.should_exit = True
            engine.dispose()  # closes the database file, so the folder can be deleted


if __name__ == "__main__":
    main()
