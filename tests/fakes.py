import itertools
import re
import threading
from collections import defaultdict
from typing import Callable, Dict, Iterable, List, Optional, Tuple

import httpx
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.runnables import RunnableLambda

from scout.adzuna import AdzunaClient
from scout.config import Settings
from scout.graph import Deps, build_graph, run_config as graph_run_config
from scout.models import (
    BatchExtraction,
    BriefDraft,
    BroadenedPlan,
    ClarifyingQuestion,
    DraftInsight,
    HiringRequest,
    IntakeAssessment,
    PostingExtraction,
    SearchPlan,
    SkillMerge,
)
from scout.tools import make_search_tool


Agent = Callable[[List[BaseMessage]], AIMessage]

_REF = re.compile(r"^\[ref (\d+)\]", re.MULTILINE)


def read_every_ad(messages, skills=("SQL", "Python"), relevant=True) -> BatchExtraction:
    refs = [int(r) for r in _REF.findall(messages[-1].content)]
    return BatchExtraction(
        ads=[PostingExtraction(ref=r, relevant=relevant, seniority="mid", work_mode="hybrid", skills=list(skills)) for r in refs]
    )


def simple_draft(messages=None) -> BriefDraft:
    return BriefDraft(
        summary="A steady market for this role.",
        insights=[DraftInsight(evidence_ids=["F1"], finding="Demand is steady.")],
        job_title="Data Analyst",
        title_reason="It is the most common title.",
        lead_skills=["SQL", "Python"],
        advice=["Show the salary in the ad."],
        outlook_reason="Based on the listed signals.",
    )


DEFAULT_ANSWERS = {
    BatchExtraction: [read_every_ad],
    SkillMerge: [SkillMerge(groups=[])],
    BriefDraft: [simple_draft],
}


class FakeLLM:
    def __init__(self, structured: Dict[type, list], queries: Iterable[Tuple[str, str]] = (), agent: Optional[Agent] = None):
        self._answers = {**{k: list(v) for k, v in DEFAULT_ANSWERS.items()}, **{k: list(v) for k, v in structured.items()}}
        self._agent = agent or scripted_agent(list(queries))
        self._lock = threading.Lock()
        self.calls: Dict[str, int] = defaultdict(int)
        self.prompts: Dict[str, List[List[BaseMessage]]] = defaultdict(list)

    def structured(self, schema):
        def answer(messages):
            with self._lock:
                self.calls[schema.__name__] += 1
                self.prompts[schema.__name__].append(messages)
                queue = self._answers[schema]
                item = queue.pop(0) if len(queue) > 1 else queue[0]
            result = item(messages) if callable(item) else item
            return result.model_copy(deep=True)

        return RunnableLambda(answer)

    def with_tools(self, tools):
        def answer(messages):
            with self._lock:
                self.calls["search_agent"] += 1
            return self._agent(messages)

        return RunnableLambda(answer)


def scripted_agent(queries: List[Tuple[str, str]]) -> Agent:
    ids = itertools.count()

    def agent(messages):
        if isinstance(messages[-1], HumanMessage):
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": "search_jobs", "args": {"keywords": kw, "location": loc}, "id": f"call_{next(ids)}"}
                    for kw, loc in queries
                ],
            )
        return AIMessage(content="Done searching.")

    return agent


def clear_intake(role="Data Analyst", location="Bangalore", country="in", **request) -> IntakeAssessment:
    return IntakeAssessment(request=HiringRequest(role=role, location=location, country=country, **request), is_clear=True)


def unclear_intake(country: Optional[str] = "us") -> IntakeAssessment:
    return IntakeAssessment(
        request=HiringRequest(role="Engineer", location="Texas", country=country),
        is_clear=False,
        ambiguities=["'Engineer' spans unrelated jobs", "Texas is a whole state"],
        questions=[
            ClarifyingQuestion(question="Which kind of engineer?", why="Changes the job titles searched", options=["Software", "Civil", "Mechanical"]),
            ClarifyingQuestion(question="All of Texas or one city?", why="Pay differs by city", options=["All of Texas", "Austin", "Houston"]),
        ],
    )


def plan(variants=("Data Analyst",), where="Bangalore") -> SearchPlan:
    return SearchPlan(title_variants=list(variants), where=where)


def broadened(where: str) -> BroadenedPlan:
    return BroadenedPlan(
        plan=SearchPlan(title_variants=["Glassblower", "Glass Artist"], where=where, title_only=False, max_days_old=60),
        changes=[f"Location widened to {where}"],
    )


def job(i: int, title="Data Analyst", company: Optional[str] = None, location="Bangalore", salary: Optional[float] = None, predicted=False, **extra) -> dict:
    record = {
        "id": str(i),
        "title": title,
        "company": {"display_name": company or f"Company {i}"},
        "location": {"display_name": location, "area": ["India", location]},
        "created": "2026-12-01T09:00:00Z",
        "salary_is_predicted": "1" if predicted else "0",
        "redirect_url": f"https://www.adzuna.in/details/{i}",
        "description": "We need SQL and Python.",
    }
    if salary:
        record.update(salary_min=salary, salary_max=salary * 1.2)
    record.update(extra)
    return record


Responder = Callable[[httpx.Request, int], httpx.Response]


class FakeAdzuna:
    def __init__(self, responder: Responder):
        self._responder = responder
        self.requests: List[httpx.Request] = []

    def transport(self) -> httpx.MockTransport:
        def handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self._responder(request, len(self.requests))

        return httpx.MockTransport(handle)


def fresh_jobs(per_call: int, **job_fields) -> Responder:
    ids = itertools.count(1)

    def respond(request, n):
        results = [job(next(ids), **job_fields) for _ in range(per_call)]
        return httpx.Response(200, json={"count": per_call * 10, "results": results})

    return respond


def make_app(llm: FakeLLM, adzuna: FakeAdzuna, store=None, **settings):
    config = Settings(openrouter_api_key="test", adzuna_app_id="id", adzuna_app_key="key", cache_dir=None, **settings)
    client = AdzunaClient("id", "key", cache_dir=None, transport=adzuna.transport(), sleep=lambda _: None)
    return build_graph(Deps(llm=llm, search_tool=make_search_tool(client), settings=config), store=store)


def run_config(thread: str = "t1") -> dict:
    return graph_run_config(thread)
