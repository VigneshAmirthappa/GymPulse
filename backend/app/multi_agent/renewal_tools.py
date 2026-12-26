"""The tools of the renewal team: plain Python functions that the AI agents may call (issue #19).

The docstring and type hints of a tool tell the AI when and how to call it.
Agno fills in run_context, and the AI never sees it. It carries two things:
    token  the user's login
    notes  a shared notebook: the Analyst's tools write in it, and the other agents read it
"""

import re
from datetime import date
from difflib import get_close_matches
from typing import Literal

from agno.run import RunContext
from pydantic import BaseModel

from app.ai_agent.data_agent import connect_to_tools
from app.management.dashboard import get_today

MOST_MESSAGES = 20  # for one request, so it does not take minutes

CampaignType = Literal["renewal", "pt", "upgrade"]  # pt = personal training

RULE_QUESTIONS = {
    "renewal": "Renewing a membership before the expiry date: discount and offers",
    "pt": "Personal training (PT) packages and sessions",
    "upgrade": "Moving to a longer plan when renewing: free session, discount and offers",
}

# What a message may never have. The AI Reviewer often misses these.
NOT_ALLOWED = {
    "a price": r"₹|\$|\brs\b|\brs\.?\s*\d|\brupees?\b|\binr\b",
    "a link or email address": r"https?:|www\.|\w\.(com|net|org|in)\b|\w@\w",
    "a phone number": r"\d([\s-]?\d){7,}",  # 8 or more digits
}
PERCENTAGE = r"(\d+(?:\.\d+)?)\s*(?:%|per\s?cent)"


# --- Helpers (the AI cannot call these) -------------------------------------------


async def call_mcp(run_context: RunContext, name: str, **arguments):
    """Call our MCP server as the logged-in user, so a manager only reaches their own branch."""
    async with connect_to_tools(run_context.dependencies["token"]) as client:
        result = await client.call_tool(name, arguments)
    if result.is_error:  # Agno shows this reason to the AI
        raise ValueError(" ".join(part.text for part in result.content if part.type == "text"))
    return result.structured_content


def is_named(branch_name: str, request: str) -> bool:
    """Does the user name this branch? Small typing mistakes are fine: "adayar" is Adyar."""
    branch = re.sub(r"[^a-z0-9]", "", branch_name.lower())  # "T. Nagar" -> "tnagar"
    words = re.findall(r"[a-z0-9]+", request.lower())
    # Also join 2 or 3 words, so "t nagar" is found too
    parts = ["".join(words[i : i + length]) for i in range(len(words)) for length in (1, 2, 3)]
    # The first letter must be right, so "nagar" alone is not T. Nagar
    parts = [part for part in parts if part[0] == branch[:1]]
    return bool(get_close_matches(branch, parts, cutoff=0.8))  # 1 = exactly the same


def find_problems(message: str, member: dict, rules: list[str]) -> list[str]:
    """Check one message with normal code, because the AI can make mistakes. Empty = fine."""
    problems = []
    if member["name"] not in message or member["membership_ends"] not in message:
        problems.append("the full name or end date of this member is missing")
    for name, pattern in NOT_ALLOWED.items():
        if re.search(pattern, message, re.IGNORECASE):
            problems.append(f"it has {name}")

    # Only rules about a discount count: a 10% refund fee does not allow "10% off"
    sentences = re.split(r"\.\s+", " ".join(rules))
    discounts = " ".join(s for s in sentences if re.search(r"\boff\b|discount", s, re.IGNORECASE))
    for number in re.findall(PERCENTAGE, message, re.IGNORECASE):
        if number not in re.findall(PERCENTAGE, discounts, re.IGNORECASE):
            problems.append(f"{number}% is not a discount in the gym rules")
    return problems


# --- Tools of the Analyst ---------------------------------------------------------


async def list_branches(run_context: RunContext) -> list[dict]:
    """List the id and name of every branch this user may see."""
    return (await call_mcp(run_context, "list_branches"))["result"]


async def find_members(
    run_context: RunContext, branch_id: int, campaign_type: CampaignType | Literal["other"], days: int = 7
) -> str:
    """Find the members of one branch to write to: their membership ends in the next `days` days.
    Use 7 days, unless the user names another period.
    campaign_type is what the message should suggest to the member:
    - pt: personal training, a trainer or PT sessions
    - upgrade: a longer or bigger plan than they have now
    - renewal: renew or continue the membership, with no word about a trainer or a longer plan
    - other: anything else, such as greetings, wishes or news
    An end date in the request only says which members to find. It does not make it a renewal."""
    notes = run_context.dependencies["notes"]
    if campaign_type == "other":
        raise ValueError("We only write renewal, pt or upgrade messages. Tell the user, and stop.")

    # The AI sometimes picks a branch that the user did not name
    branches = await list_branches(run_context)
    named = [branch for branch in branches if is_named(branch["branch_name"], notes["request"])]
    if len(branches) > 1 and not named:
        raise ValueError(f"The user named no branch. Stop, and ask the user which branch they mean: {branches}")
    if len(branches) > 1 and branch_id not in [branch["branch_id"] for branch in named]:
        raise ValueError(f"The user did not ask for that branch. They asked for: {named}")

    found = await call_mcp(run_context, "get_expiring_members", branch_id=branch_id, days=days, churn_risk="high")
    members = found["members"]
    if campaign_type == "pt":
        members = [member for member in members if not member["has_pt"]]  # the others already have PT

    # Give the AI only what a message needs: no phone, payments or risk of leaving
    for member in members[:MOST_MESSAGES]:
        profile = await call_mcp(run_context, "get_member_profile", member_id=member["member_id"])
        end = date.fromisoformat(member["expiry_date"])
        notes["members"][member["member_id"]] = {
            "member_id": member["member_id"],
            "name": member["full_name"],
            "plan": profile["plan_name"],
            "membership_ends": f"{end:%d %B %Y}",
            "days_left": (end - get_today()).days,
            "has_pt": member["has_pt"],
        }
    there_are_more = len(members) > MOST_MESSAGES or found["total"] > len(found["members"])
    return f"Found {len(notes['members'])} members and wrote them in the notes. Are there more: {there_are_more}"


async def find_offers(run_context: RunContext, campaign_type: CampaignType) -> str:
    """Find the gym rules about discounts and offers for this kind of message."""
    rules = await call_mcp(run_context, "search_rules", question=RULE_QUESTIONS[campaign_type])
    run_context.dependencies["notes"]["rules"] = [rule["text"] for rule in rules["result"]]
    return "Wrote the gym rules in the notes"


# --- Tool of the Writer and Reviewer ----------------------------------------------


async def read_notes(run_context: RunContext) -> dict:
    """Read the facts about every member, and the gym rules about offers."""
    notes = run_context.dependencies["notes"]
    return {"members": list(notes["members"].values()), "rules": notes["rules"]}


# --- Tool of the Manager ----------------------------------------------------------


class Draft(BaseModel):
    """One message for one member."""

    member_id: int
    message: str


async def save_drafts(
    run_context: RunContext, branch_id: int, campaign_type: CampaignType, drafts: list[Draft]
) -> str:
    """Save all approved messages as drafts. Call this once, with all messages together."""
    notes = run_context.dependencies["notes"]
    if notes["saved"]:
        return "Already saved. Do not save again."

    messages = [Draft.model_validate(draft).model_dump() for draft in drafts]
    right_ids = {member["name"]: member_id for member_id, member in notes["members"].items()}
    for draft in messages:
        member = notes["members"].get(draft["member_id"])
        problems = find_problems(draft["message"], member, notes["rules"]) if member else ["unknown member_id"]
        if problems:
            raise ValueError(
                f"Nothing was saved. The message for member_id {draft['member_id']}: {', '.join(problems)}. "
                f"The right ids are: {right_ids}. If the id is right, ask the Writer to fix the message, "
                "and the Reviewer to check it. Then save all messages again."
            )

    campaign = await call_mcp(
        run_context, "save_campaign_drafts", branch_id=branch_id, campaign_type=campaign_type, messages=messages
    )
    notes["saved"] = [draft["member_id"] for draft in messages]
    notes["campaign_id"] = campaign["campaign_id"]
    return f"Saved {campaign['drafts_saved']} drafts as campaign {campaign['campaign_id']}"
