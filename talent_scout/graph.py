"""The StateGraph wiring. All routing decisions are visible here."""
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from . import nodes
from .models import ScoutState


def build_graph(checkpointer=None):
    g = StateGraph(ScoutState)
    for name in ("intake", "assess", "clarify", "make_plan", "review_plan", "fetch",
                 "broaden", "analyse_batch", "write_brief"):
        g.add_node(name, getattr(nodes, name))

    g.add_edge(START, "intake")
    g.add_edge("intake", "assess")
    g.add_conditional_edges("assess", nodes.route_after_assess, ["clarify", "make_plan"])
    g.add_edge("clarify", "assess")
    g.add_conditional_edges("make_plan", nodes.route_after_plan, ["review_plan", "fetch", "write_brief"])
    g.add_edge("review_plan", "fetch")
    g.add_conditional_edges("fetch", nodes.route_after_fetch, ["broaden", "analyse_batch", "write_brief"])
    g.add_edge("broaden", "fetch")
    g.add_edge("analyse_batch", "write_brief")
    g.add_edge("write_brief", END)
    return g.compile(checkpointer=checkpointer or MemorySaver())
