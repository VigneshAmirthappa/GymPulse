"""Ask the real AI questions about the gym's numbers, and compare its answers with the API (issue #17).

The normal tests use a pretend AI, because the real one costs a little money and needs a key.
Fill the database, and make the forecast first (see the README). Then run:

    docker compose exec api python -m app.ai_agent.check_data_agent
"""

import asyncio
import re
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai_agent.data_agent import DataNotAvailable
from app.ai_agent.graph import ChatContext, chat_graph
from app.auth.auth import create_access_token
from app.connection.database import engine
from app.helpers.models import Branch, User
from app.management.dashboard import get_today, revenue_between
from app.rag.store import AINotAvailable

API = "http://localhost:8000"


def make_questions(session: Session) -> list[tuple[str, str, list[float]]]:
    """Each question: the user's token, the question, and the numbers the answer must have.

    The numbers come from the normal API, not from the AI's tools.
    """
    admin = session.scalars(select(User).where(User.role == "admin", User.is_active)).first()
    manager = session.scalars(select(User).where(User.role == "manager", User.is_active)).first()
    if admin is None or manager is None:
        raise SystemExit("This check needs an admin and a manager in the database")
    own = session.get(Branch, manager.branch_id)
    other = session.scalars(select(Branch).where(Branch.id != own.id)).first()
    if other is None:
        raise SystemExit("This check needs at least 2 branches")

    admin_token, manager_token = create_access_token(admin), create_access_token(manager)

    def get(address: str, token: str, **options) -> dict:
        response = httpx.get(API + address, params=options, headers={"Authorization": f"Bearer {token}"})
        if response.status_code != 200:
            raise SystemExit(f"{address} gave {response.status_code}: {response.text}")
        return response.json()

    gym = get("/dashboard/kpis", admin_token)
    own_numbers = get("/dashboard/kpis", manager_token)
    other_numbers = get("/dashboard/kpis", admin_token, branch_id=other.id)
    gym_forecast = get("/forecast/revenue", admin_token)["next_quarter"]
    own_forecast = get("/forecast/revenue", manager_token)["next_quarter"]
    last_month_end = get_today().replace(day=1) - timedelta(days=1)
    last_month = revenue_between(session, None, last_month_end.replace(day=1), last_month_end)

    questions = [
        (admin_token, "How much did we earn this month?", [gym["revenue_this_month"]]),
        (admin_token, "How much did the whole gym earn last month?", [last_month]),
        (admin_token, f"How many active members does {other.name} have?", [other_numbers["active_members"]]),
        (admin_token, f"hw much revnue did {other.name} mak this mnth", [other_numbers["revenue_this_month"]]),
        (admin_token, "What revenue do you expect next quarter?", [gym_forecast["guess"]]),
        (admin_token, "How many members are at high risk of leaving?", [gym["high_risk_members"]]),
        (manager_token, "How many members do we have?", [own_numbers["active_members"]]),
        (manager_token, "How many memberships end in the next 7 days?", [own_numbers["expiring_in_7_days"]]),
        (manager_token, "What is our forecast for next quarter?", [own_forecast["guess"]]),
    ]

    # Only if this branch has a goal
    plan = httpx.get(f"{API}/targets/plan", headers={"Authorization": f"Bearer {manager_token}"})
    if plan.status_code == 200 and plan.json()["target"] is not None:
        numbers = [plan.json()["target"], plan.json()["forecast"]]
        questions.append((manager_token, "Will we reach our target? Give the target and the forecast.", numbers))
    return questions


def has_numbers(answer: str, expected: list) -> bool:
    """Are all the expected numbers in the answer? 417000.00, 417,000 and 4,17,000 count as the same."""
    found = [float(number) for number in re.findall(r"\d+(?:\.\d+)?", answer.replace(",", ""))]
    # Up to 1 rupee of rounding is fine for money. Smaller numbers, such as members, must be exact.
    return all(
        any(abs(number - float(right)) < (1 if float(right) > 10_000 else 0.001) for number in found)
        for right in expected
    )


async def main() -> None:
    with Session(engine) as session:
        questions = make_questions(session)

    three_at_a_time = asyncio.Semaphore(3)

    async def ask(token: str, question: str) -> dict:
        async with three_at_a_time:
            return await chat_graph.ainvoke({"message": question}, context=ChatContext(token=token))

    try:
        results = await asyncio.gather(*(ask(token, question) for token, question, _ in questions))
    except (AINotAvailable, DataNotAvailable) as error:
        raise SystemExit(str(error)) from None

    correct = 0
    for (_, question, expected), result in zip(questions, results):
        ok = result["path"] == "data" and has_numbers(result["answer"], expected)
        correct += ok
        tools = [message.name for message in result.get("data_messages", []) if message.type == "tool"]
        print(f"{'OK   ' if ok else 'WRONG'} {question}")
        print(f"      should have: {', '.join(str(number) for number in expected)}")
        print(f"      tools used:  {', '.join(tools)}")
        print(f"      {result['answer']}\n")
    print(f"{correct} of {len(questions)} correct")


if __name__ == "__main__":
    asyncio.run(main())
