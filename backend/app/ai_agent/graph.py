"""The LangGraph graph: which step runs after which (issues #16, #17, #19, #21 and #22).

LangGraph connects steps, like stations on a train line:
- State: a small box of information that travels along. Each step reads it and adds to it.
- Node:  one step, a normal Python function. It returns only what it wants to add to the state.
- Edge:  the arrow from one step to the next.

                                   +-> rules -----+
    START -> input_guard -> router +-> data ------+-> output_guard -> END
                  |                +-> campaign --+                   |
                  |                +-> off_topic ---------------------+
                  +-> blocked ----------------------------------------+

off_topic and blocked give a fixed text, so the output guard has nothing to check there.

The data and campaign steps are AI agents: inside its step, each one runs its own loop with tools.
"""

from dataclasses import dataclass
from operator import add
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.ai_agent.data_agent import ask_data_agent, tool_steps
from app.ai_agent.router import Path, pick_path
from app.guards.input_guard import MOST_CHARACTERS, is_allowed
from app.guards.output_guard import hide_contacts
from app.multi_agent.renewal_team import run_renewal_team
from app.rag.answer import NOT_IN_RULES, Source, answer_question

OFF_TOPIC = (
    "Sorry, I can't help with that. I can answer questions about the gym's rules, "
    "its members and revenue, and help with messages to members."
)

BLOCKED = (
    "Sorry, I can't help with that message. "
    f"Please ask a question about the gym, in at most {MOST_CHARACTERS} characters."
)

# The 4 paths the AI picks from and "blocked", which only the input guard can pick
ChatPath = Path | Literal["blocked"]

# What the user sees in the list of steps, for each path the router can pick
ROUTER_STEPS = {
    "rules": "Decided to look in the gym rules",
    "data": "Decided to look up the gym's numbers",
    "campaign": "Decided to write messages to members",
    "off_topic": "Decided that this is not about the gym",
}


class ChatState(TypedDict, total=False):  # total=False: the box starts nearly empty and fills up
    message: str
    path: ChatPath
    answer: str
    sources: list[Source]  # the exact gym rules behind the answer; only the rules path has them
    data_messages: list[AnyMessage]  # the data path: the question, tool calls, tool results and answer
    campaign_id: int | None  # the campaign path: the saved messages; None if nothing was saved
    # What the assistant did, in plain words. "add" tells LangGraph to put new steps at the end of
    # the list; without it, each node would replace the list of the node before
    steps: Annotated[list[str], add]


@dataclass
class ChatContext:
    """What the steps need to know about the user. Not in the state, so the token is never saved with it."""

    token: str  # the login token


# --- The steps (nodes) --------------------------------------------------------


def input_guard_node(state: ChatState) -> ChatState:
    """Check the message before any AI sees it."""
    if is_allowed(state["message"]):
        return {"steps": ["Checked your message"]}  # go on to the router
    return {"path": "blocked", "steps": ["Checked your message and stopped it"]}


def blocked_node(state: ChatState) -> ChatState:
    return {"answer": BLOCKED}  # a fixed text: no AI call


def router_node(state: ChatState) -> ChatState:
    path = pick_path(state["message"])
    return {"path": path, "steps": [ROUTER_STEPS[path]]}


def rules_node(state: ChatState) -> ChatState:
    result = answer_question(state["message"])
    return {"answer": result.answer, "sources": result.sources, "steps": ["Searched the gym rules"]}


async def data_node(state: ChatState, runtime: Runtime[ChatContext]) -> ChatState:
    """The data agent looks up the numbers with its tools, and writes the answer."""
    messages = await ask_data_agent(state["message"], runtime.context.token)
    return {
        "data_messages": messages,
        "answer": messages[-1].text.strip(),
        "steps": [*tool_steps(messages), "Wrote the answer"],
    }


async def campaign_node(state: ChatState, runtime: Runtime[ChatContext]) -> ChatState:
    """The renewal team writes the messages and saves them as drafts. It never sends them."""
    answer, campaign_id = await run_renewal_team(state["message"], runtime.context.token)
    step = "Did not save any messages" if campaign_id is None else "Wrote the messages and saved them as drafts"
    return {"answer": answer, "campaign_id": campaign_id, "steps": [step]}


def off_topic_node(state: ChatState) -> ChatState:
    return {"answer": OFF_TOPIC}  # a fixed text: no second AI call needed


def output_guard_node(state: ChatState) -> ChatState:
    """Check the answer before the user sees it."""
    if state["path"] == "rules":
        if not state["sources"]:
            # no rule = no proof, so we do not show the answer
            return {"answer": NOT_IN_RULES, "steps": ["Found no rule for this"]}
        # nothing to hide: this AI only sees the rules PDF, so a phone number is the gym's own
        return {"steps": ["Checked that the answer has a rule behind it"]}

    answer = hide_contacts(state["answer"])  # data and campaign are about real members
    step = "Checked the answer" if answer == state["answer"] else "Checked the answer and hid contact details"
    return {"answer": answer, "steps": [step]}


# --- The arrows (edges) -------------------------------------------------------


def after_guard_edge(state: ChatState) -> str:
    """Tell LangGraph where to go after the input guard."""
    return "blocked" if state.get("path") == "blocked" else "router"


def chosen_path_edge(state: ChatState) -> ChatPath:
    """Tell LangGraph which step comes after the router."""
    return state["path"]


def build_graph():
    graph = StateGraph(ChatState, context_schema=ChatContext)

    # 1. Add every node: its name, and the function to run
    graph.add_node("input_guard", input_guard_node)
    graph.add_node("blocked", blocked_node)
    graph.add_node("router", router_node)
    # These names are the paths the AI picks from
    graph.add_node("rules", rules_node)
    graph.add_node("data", data_node)
    graph.add_node("campaign", campaign_node)
    graph.add_node("off_topic", off_topic_node)
    graph.add_node("output_guard", output_guard_node)

    # 2. The chat always starts at the input guard. A blocked message never reaches the router
    graph.add_edge(START, "input_guard")
    graph.add_conditional_edges("input_guard", after_guard_edge, ["router", "blocked"])

    # 3. After the router, go to ONE of these steps; chosen_path_edge says which
    graph.add_conditional_edges("router", chosen_path_edge, ["rules", "data", "campaign", "off_topic"])

    # 4. An answer written by an AI goes past the output guard
    graph.add_edge("rules", "output_guard")
    graph.add_edge("data", "output_guard")
    graph.add_edge("campaign", "output_guard")

    # 5. Then the chat is finished
    graph.add_edge("output_guard", END)
    graph.add_edge("blocked", END)
    graph.add_edge("off_topic", END)

    return graph.compile()


chat_graph = build_graph()
