import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore

from .adzuna import AdzunaClient
from .config import Settings
from .llm import OpenRouterLLM
from .models import STATE_MODELS
from .nodes import ScoutNodes
from .state import ScoutContext, ScoutState
from .tools import make_search_tool

RECURSION_LIMIT = 150
MAX_CONCURRENCY = 4


@dataclass
class Deps:
    llm: Any
    search_tool: Optional[BaseTool]
    settings: Settings


def default_deps(settings: Optional[Settings] = None) -> Deps:
    settings = settings or Settings.from_env()
    client = AdzunaClient(
        settings.adzuna_app_id,
        settings.adzuna_app_key,
        cache_dir=settings.cache_dir,
        cache_ttl_hours=settings.cache_ttl_hours,
        cache_only=settings.cache_only,
    )
    return Deps(llm=OpenRouterLLM(settings), search_tool=make_search_tool(client), settings=settings)


def make_checkpointer(path: Optional[Path] = None) -> BaseCheckpointSaver:
    allowed = [(model.__module__, model.__name__) for model in STATE_MODELS]
    serde = JsonPlusSerializer(allowed_msgpack_modules=allowed)
    if path is None:
        return MemorySaver(serde=serde)

    from langgraph.checkpoint.sqlite import SqliteSaver

    path.parent.mkdir(parents=True, exist_ok=True)
    saver = SqliteSaver(sqlite3.connect(str(path), check_same_thread=False), serde=serde)
    saver.setup()
    return saver


def make_store(settings: Settings) -> BaseStore:
    from langgraph.store.sqlite import SqliteStore

    settings.preferences_db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(settings.preferences_db), check_same_thread=False, isolation_level=None)
    store = SqliteStore(conn)
    store.setup()
    return store


class UsageCounter(UsageMetadataCallbackHandler):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def on_llm_end(self, response, **kwargs):
        self.calls += 1
        return super().on_llm_end(response, **kwargs)


def run_config(thread_id: str, usage: Optional[UsageCounter] = None) -> dict:
    return {
        "callbacks": [usage] if usage else [],
        "configurable": {"thread_id": thread_id},
        "recursion_limit": RECURSION_LIMIT,
        "max_concurrency": MAX_CONCURRENCY,
    }


def build_graph(deps: Deps, checkpointer: Optional[BaseCheckpointSaver] = None, store: Optional[BaseStore] = None):
    nodes = ScoutNodes(deps.llm, deps.search_tool, deps.settings)
    graph = StateGraph(ScoutState, context_schema=ScoutContext)

    graph.add_node("intake", nodes.intake)
    graph.add_node("clarify", nodes.clarify)
    graph.add_node("plan_search", nodes.plan_search)
    graph.add_node("review_plan", nodes.review_plan)
    graph.add_node("search_agent", nodes.search_agent)
    graph.add_node("run_tools", nodes.run_tools)
    graph.add_node("check_coverage", nodes.check_coverage)
    graph.add_node("broaden", nodes.broaden)
    graph.add_node("analyse_batch", nodes.analyse_batch)
    graph.add_node("merge_analysis", nodes.merge_analysis)
    graph.add_node("write_brief", nodes.write_brief)

    graph.add_edge(START, "intake")
    graph.add_conditional_edges("intake", nodes.route_after_intake, ["clarify", "plan_search", "write_brief"])
    graph.add_edge("clarify", "intake")
    graph.add_conditional_edges("plan_search", nodes.route_after_plan, ["review_plan", "search_agent"])
    graph.add_edge("review_plan", "search_agent")
    graph.add_conditional_edges("search_agent", nodes.route_after_agent, ["run_tools", "check_coverage"])
    graph.add_conditional_edges("run_tools", nodes.route_after_tools, ["search_agent", "check_coverage"])
    graph.add_conditional_edges(
        "check_coverage", nodes.route_after_coverage, ["broaden", "analyse_batch", "merge_analysis"]
    )
    graph.add_edge("broaden", "search_agent")
    graph.add_edge("analyse_batch", "merge_analysis")
    graph.add_conditional_edges("merge_analysis", nodes.route_after_merge, ["broaden", "write_brief"])
    graph.add_edge("write_brief", END)

    return graph.compile(checkpointer=checkpointer or make_checkpointer(), store=store)


GRAPH_DIAGRAM = """flowchart TD
    START([start]) --> intake
    intake -. unclear .-> clarify["clarify · pause"]
    clarify -- answers --> intake
    intake -. clear .-> plan_search
    intake -. cannot search .-> write_brief
    plan_search -. review on .-> review_plan["review_plan · pause"]
    plan_search -. review off .-> search_agent
    review_plan --> search_agent
    search_agent -. tool calls .-> run_tools
    run_tools -. budget left .-> search_agent
    run_tools -. budget used .-> check_coverage
    search_agent -. done .-> check_coverage
    check_coverage -. too few .-> broaden
    broaden --> search_agent
    check_coverage -. Send, one per batch .-> analyse_batch["analyse_batch · parallel"]
    check_coverage -. no postings .-> merge_analysis
    analyse_batch --> merge_analysis
    merge_analysis -. too few relevant .-> broaden
    merge_analysis -. enough, or retries used .-> write_brief
    write_brief --> END([end])"""


def graph_mermaid() -> str:
    return build_graph(Deps(llm=None, search_tool=None, settings=Settings())).get_graph().draw_mermaid()
