"""The LangGraph graph: which step runs after which (issue #16).

LangGraph connects steps, like stations on a train line:
- State: a small box of information that travels along. Each step reads it and adds to it.
- Node:  one step, a normal Python function. It returns only what it wants to add to the state.
- Edge:  the arrow from one step to the next.

                    +-> rules -----+
    START -> router +-> data ------+-> END
                    +-> campaign --+
                    +-> off_topic -+
"""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.router import Path, pick_path
from app.rag.answer import Source, answer_question

OFF_TOPIC = (
    "Sorry, I can't help with that. I can answer questions about the gym's rules, "
    "its members and revenue, and help with messages to members."
)
DATA_NOT_READY = "This is a question about the gym's numbers. I can't look those up yet."
CAMPAIGN_NOT_READY = "You want to write to members. I can't write those messages yet."


class ChatState(TypedDict, total=False):  # total=False: the box starts nearly empty and fills up
    message: str
    path: Path
    answer: str
    sources: list[Source]  # the exact gym rules behind the answer; only the rules path has them


# --- The steps (nodes) --------------------------------------------------------


def router_node(state: ChatState) -> ChatState:
    return {"path": pick_path(state["message"])}


def rules_node(state: ChatState) -> ChatState:
    result = answer_question(state["message"])
    return {"answer": result.answer, "sources": result.sources}


def data_node(state: ChatState) -> ChatState:
    return {"answer": DATA_NOT_READY}  # issue #17 puts the data agent here


def campaign_node(state: ChatState) -> ChatState:
    return {"answer": CAMPAIGN_NOT_READY}  # issue #19 puts the renewal team here


def off_topic_node(state: ChatState) -> ChatState:
    return {"answer": OFF_TOPIC}  # a fixed text: no second AI call needed


# --- The arrows (edges) -------------------------------------------------------


def chosen_path_edge(state: ChatState) -> Path:
    """Tell LangGraph which step comes after the router."""
    return state["path"]


def build_graph():
    graph = StateGraph(ChatState)

    # 1. Add every node: its name, and the function to run. The names are the paths the AI picks from
    graph.add_node("router", router_node)
    graph.add_node("rules", rules_node)
    graph.add_node("data", data_node)
    graph.add_node("campaign", campaign_node)
    graph.add_node("off_topic", off_topic_node)

    # 2. The chat always starts at the router
    graph.add_edge(START, "router")

    # 3. After the router, go to ONE of these steps; chosen_path_edge says which
    graph.add_conditional_edges("router", chosen_path_edge, ["rules", "data", "campaign", "off_topic"])

    # 4. After that step, the chat is finished
    graph.add_edge("rules", END)
    graph.add_edge("data", END)
    graph.add_edge("campaign", END)
    graph.add_edge("off_topic", END)

    return graph.compile()


chat_graph = build_graph()
