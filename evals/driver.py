import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from langgraph.types import Command

from scout.graph import UsageCounter, run_config
from scout.state import ScoutContext

MAX_PAUSES = 4


@dataclass
class AgentRun:
    nodes: List[str] = field(default_factory=list)
    questions: List[str] = field(default_factory=list)
    pauses: int = 0
    state: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    seconds: float = 0.0
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def route(self) -> str:
        for node in self.nodes:
            if node == "__interrupt__":
                return "ask"
            if node == "plan_search":
                return "search"
        return "blocked"


def run_agent(
    app: Any, request: str, user_reply: str = "", first_decision_only: bool = False, plan_feedback: Optional[str] = None
) -> AgentRun:
    usage = UsageCounter()
    config = run_config(f"eval-{uuid.uuid4()}", usage)
    context = ScoutContext(user_id="eval", usage=usage)
    run = AgentRun()
    graph_input: Any = {"raw_request": request, "review_plan": plan_feedback is not None}
    started = time.time()
    try:
        while True:
            pause = None
            stop = False
            for chunk in app.stream(graph_input, config, context=context, stream_mode="updates"):
                for node, update in chunk.items():
                    run.nodes.append(node)
                    if node == "__interrupt__":
                        pause = update[0].value
                if first_decision_only and run.route != "blocked":
                    stop = True
                    break
            if pause is not None:
                run.pauses += 1
                run.questions += [q["question"] for q in pause.get("questions", [])]
            if stop or pause is None:
                break
            if run.pauses > MAX_PAUSES:
                run.error = f"The agent paused more than {MAX_PAUSES} times."
                break
            if pause.get("kind") == "plan_review":
                graph_input = Command(resume={"feedback": plan_feedback or ""})
            else:
                graph_input = Command(resume={"answers": [user_reply] * len(pause.get("questions", []))})
    except Exception as exc:
        run.error = f"{type(exc).__name__}: {exc}"

    run.state = dict(app.get_state(config).values)
    run.seconds = round(time.time() - started, 1)
    run.llm_calls = usage.calls
    for counts in (usage.usage_metadata or {}).values():
        run.input_tokens += counts.get("input_tokens", 0)
        run.output_tokens += counts.get("output_tokens", 0)
    return run
