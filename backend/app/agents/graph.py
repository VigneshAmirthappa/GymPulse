"""The LangGraph graph: which step runs after which (issues #16, #17 and #19).

LangGraph connects steps, like stations on a train line:
- State: a small box of information that travels along. Each step reads it and adds to it.
- Node:  one step, a normal Python function. It returns only what it wants to add to the state.
- Edge:  the arrow from one step to the next.

                    +-> rules -----+
    START -> router +-> data ------+-> END
                    +-> campaign --+
                    +-> off_topic -+

The data path is a loop: data -> data_tools -> data -> ... until the AI has its answer.
"""

from dataclasses import dataclass
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.runtime import Runtime

from app.agents.data_agent import ask_data_ai, run_data_tools
from app.agents.router import Path, pick_path
from app.multi_agent.renewal_team import run_renewal_team
from app.rag.answer import Source, answer_question

OFF_TOPIC = (
    "Sorry, I can't help with that. I can answer questions about the gym's rules, "
    "its members and revenue, and help with messages to members."
)


class ChatState(TypedDict, total=False):  # total=False: the box starts nearly empty and fills up
    message: str
    path: Path
    answer: str
    sources: list[Source]  # the exact gym rules behind the answer; only the rules path has them
    # The data path: what the AI asked the tools, and their results. add_messages: a step ADDS its
    # messages to the list, instead of replacing the list.
    data_messages: Annotated[list[AnyMessage], add_messages]


@dataclass
class ChatContext:
    """What the steps need to know about the user. Not in the state, so the token is never saved with it."""

    token: str  # the login token


# --- The steps (nodes) --------------------------------------------------------


def router_node(state: ChatState) -> ChatState:
    return {"path": pick_path(state["message"])}


def rules_node(state: ChatState) -> ChatState:
    result = answer_question(state["message"])
    return {"answer": result.answer, "sources": result.sources}


async def data_node(state: ChatState, runtime: Runtime[ChatContext]) -> ChatState:
    """The AI gives tools calls / writes the final answer."""
    reply = await ask_data_ai(state["message"], state.get("data_messages", []), runtime.context.token)
    if reply.tool_calls:
        return {"data_messages": [reply]}
    return {"data_messages": [reply], "answer": reply.text.strip()}


async def data_tools_node(state: ChatState, runtime: Runtime[ChatContext]) -> ChatState:
    """Run the tools that the AI asked for in its last message."""
    return {"data_messages": await run_data_tools(state["data_messages"][-1], runtime.context.token)}


async def campaign_node(state: ChatState, runtime: Runtime[ChatContext]) -> ChatState:
    """The renewal team writes the messages and saves them as drafts. It never sends them."""
    return {"answer": await run_renewal_team(state["message"], runtime.context.token)}


def off_topic_node(state: ChatState) -> ChatState:
    return {"answer": OFF_TOPIC}  # a fixed text: no second AI call needed


# --- The arrows (edges) -------------------------------------------------------


def chosen_path_edge(state: ChatState) -> Path:
    """Tell LangGraph which step comes after the router."""
    return state["path"]


def after_data_edge(state: ChatState) -> Literal["data_tools", "__end__"]:
    """Did the AI ask for tools? Then run them. If not, it has written the answer."""
    return "data_tools" if state["data_messages"][-1].tool_calls else END


def build_graph():
    graph = StateGraph(ChatState, context_schema=ChatContext)

    # 1. Add every node: its name, and the function to run. The names are the paths the AI picks from
    graph.add_node("router", router_node)
    graph.add_node("rules", rules_node)
    graph.add_node("data", data_node)
    graph.add_node("data_tools", data_tools_node)
    graph.add_node("campaign", campaign_node)
    graph.add_node("off_topic", off_topic_node)

    # 2. The chat always starts at the router
    graph.add_edge(START, "router")

    # 3. After the router, go to ONE of these steps; chosen_path_edge says which
    graph.add_conditional_edges("router", chosen_path_edge, ["rules", "data", "campaign", "off_topic"])

    # 4. The data loop: the AI, its tools, and back to the AI, until it has the answer
    graph.add_conditional_edges("data", after_data_edge, ["data_tools", END])
    graph.add_edge("data_tools", "data")

    # 5. After the other steps, the chat is finished
    graph.add_edge("rules", END)
    graph.add_edge("campaign", END)
    graph.add_edge("off_topic", END)

    return graph.compile()


chat_graph = build_graph()
