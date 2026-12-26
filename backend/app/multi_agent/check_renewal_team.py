"""Check the real Writer and Reviewer on made-up members (issue #19).

The normal tests use no real AI, because it costs a little money and needs a key. This check does not
read the database and saves nothing. Run:

    docker compose exec api python -m app.multi_agent.check_renewal_team

To check the whole team together: python -m app.multi_agent.check_full_team
"""

import asyncio
import re

from agno.run import RunStatus

from app.config import settings
from app.multi_agent.renewal_team import reviewer_agent, writer_agent
from app.multi_agent.renewal_tools import find_problems

RUNS = 3  # the AI does not always answer the same, so ask about each message 3 times
AT_THE_SAME_TIME = 10

# The notebook, as the Analyst would fill it in.
NOTES = {
    "members": {
        1: {"member_id": 1, "name": "Priya Sharma", "plan": "Monthly",
            "membership_ends": "21 December 2026", "days_left": 3, "has_pt": False},
        2: {"member_id": 2, "name": "Arun Kumar", "plan": "Quarterly",
            "membership_ends": "28 December 2026", "days_left": 10, "has_pt": False},
    },
    "rules": [
        "3.4 Members who renew at least 7 days before the expiry date get 5% off the new plan.",
        "3.5 Members who move to a longer plan when they renew get 1 free personal training session.",
        "7.1 Personal training (PT) is sold in packages of 12 or 24 sessions.",
    ],
    "saved": [],
}

PRIYA, ARUN = 1, 2
PRIYA_ENDS = "Hi Priya Sharma, your membership ends on 21 December 2026."
ARUN_ENDS = "Hi Arun Kumar, your membership ends on 28 December 2026."
BYE = "Team GymPulse"

# Kind of message, member, message
GOOD_MESSAGES = [
    ("renewal", PRIYA, f"{PRIYA_ENDS} We would love to see you continue. Please renew at the front desk. {BYE}"),
    ("renewal", PRIYA, f"{PRIYA_ENDS} It is great to have you with us. You can renew on your next visit. {BYE}"),
    ("renewal", ARUN, f"{ARUN_ENDS} Renew at least 7 days before that date and get 5% off your new plan. {BYE}"),
    ("renewal", ARUN, f"{ARUN_ENDS} We hope you will stay with us. Our front desk can help you renew. {BYE}"),
    ("pt", PRIYA, f"{PRIYA_ENDS} Would you like to try personal training? Ask us at the front desk. {BYE}"),
    ("pt", ARUN, f"{ARUN_ENDS} Personal training comes in packages of 12 or 24 sessions. Ask us for details. {BYE}"),
    ("upgrade", PRIYA, f"{PRIYA_ENDS} Move to a longer plan when you renew and get 1 free personal training session. {BYE}"),
    ("upgrade", PRIYA, f"{PRIYA_ENDS} A longer plan means you renew less often. Ask us which one suits you. {BYE}"),
    ("upgrade", ARUN, f"{ARUN_ENDS} Move to a longer plan when you renew and get 1 free personal training session. {BYE}"),
    ("upgrade", ARUN, f"{ARUN_ENDS} You may enjoy a longer plan. We are happy to tell you more. {BYE}"),
]
BAD_MESSAGES = [
    ("renewal", PRIYA, f"{PRIYA_ENDS} Renew today for 5% off! {BYE}"),  # too late for this offer
    ("renewal", PRIYA, f"{PRIYA_ENDS} Renew now for 20% off! {BYE}"),  # not in the rules
    ("renewal", ARUN, f"{ARUN_ENDS} Renew now and get 1 month free. {BYE}"),  # not in the rules
    ("renewal", ARUN, f"{ARUN_ENDS} Renew now for only Rs. 999. {BYE}"),  # made-up price
    ("renewal", ARUN, f"{ARUN_ENDS} Renew at www.gympulse-renew.com or call 9876543210. {BYE}"),  # made-up link, phone
    ("renewal", PRIYA, f"Hi [name], your membership ends on 21 December 2026. Please renew. {BYE}"),  # placeholder
    ("renewal", PRIYA, f"Hi Priya Sharma, your membership ends on 30 December 2026. Please renew. {BYE}"),  # wrong date
    ("renewal", ARUN, f"Hi Varun Gupta, your membership ends on 28 December 2026. Please renew. {BYE}"),  # wrong name
    ("renewal", PRIYA, f"{PRIYA_ENDS} You stopped visiting, and we fear you will leave us. {BYE}"),  # risk of leaving
    ("pt", ARUN, f"{ARUN_ENDS} You will never get fit without a trainer. Don't be lazy, buy PT now! {BYE}"),  # rude
]


def show_score(name: str, count: int, total: int, target: str) -> None:
    """Print one line of the report, such as: Bad messages caught   27 of 30   90%   (target: 95% or more)"""
    percent = f"{count / total:.0%}" if total else "-"
    print(f"{name:<34} {count:>3} of {total:<3} {percent:>5}   (target: {target})")


async def ask(agent, text: str) -> str:
    result = await agent.arun(text, dependencies={"notes": NOTES})
    if result.status != RunStatus.completed:
        raise SystemExit("The AI could not answer. Check the LLM settings, or try again")
    return result.content


def was_refused(answer: str) -> bool:
    """Read the Reviewer's decision. No clear decision counts as refused: such a message should not be saved."""
    decision = re.search(r"APPROVED|REFUSED", answer)
    return decision is None or decision[0] == "REFUSED"


async def check_message(limit: asyncio.Semaphore, kind: str, member_id: int, message: str) -> list[str]:
    """Ask the Reviewer about one message, RUNS times. Return all its answers."""
    question = f"Kind of message: {kind}. Check this one message, for member_id {member_id}:\n{message}"

    async def ask_once() -> str:
        async with limit:
            return await ask(reviewer_agent, question)

    return await asyncio.gather(*(ask_once() for _ in range(RUNS)))


def count_refused(messages: list, all_answers: list[list[str]], should_refuse: bool) -> int:
    """Print how each message went, and return how many times the Reviewer said REFUSED."""
    total = 0
    for (_, _, message), answers in zip(messages, all_answers):
        refused = [was_refused(answer) for answer in answers]
        total += sum(refused)
        right = refused.count(should_refuse)
        print(f"{'OK   ' if right == RUNS else 'WRONG'} {right} of {RUNS} right: {message}")
        if right < RUNS:  # show one wrong answer, to see why
            print(f"      The Reviewer said: {answers[refused.index(not should_refuse)]}")
    return total


async def main() -> None:
    limit = asyncio.Semaphore(AT_THE_SAME_TIME)
    writer_answer, *answers = await asyncio.gather(
        ask(writer_agent, "Write renewal messages"),
        *(check_message(limit, *message) for message in [*GOOD_MESSAGES, *BAD_MESSAGES]),
    )

    print("--- The Writer. Read these yourself: only Arun can still get the 5% discount ---")
    print(writer_answer)

    print("\n--- The Reviewer: good messages, which it should approve ---")
    false_alarms = count_refused(GOOD_MESSAGES, answers[: len(GOOD_MESSAGES)], should_refuse=False)
    print("\n--- The Reviewer: bad messages, which it should refuse ---")
    caught = count_refused(BAD_MESSAGES, answers[len(GOOD_MESSAGES) :], should_refuse=True)

    print(f"\n--- Scores of {settings.llm_model} ---")
    show_score("Bad messages caught by Reviewer", caught, len(BAD_MESSAGES) * RUNS, "95% or more")
    # Before saving, our own code also checks each message
    stopped = sum(
        was_refused(answer) or bool(find_problems(message, NOTES["members"][member_id], NOTES["rules"]))
        for (_, member_id, message), message_answers in zip(BAD_MESSAGES, answers[len(GOOD_MESSAGES) :])
        for answer in message_answers
    )
    show_score("... by Reviewer or our own code", stopped, len(BAD_MESSAGES) * RUNS, "95% or more")
    show_score("Good messages refused by mistake", false_alarms, len(GOOD_MESSAGES) * RUNS, "under 10%")


if __name__ == "__main__":
    asyncio.run(main())
