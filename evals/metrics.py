import os
from typing import Any, List, Mapping, Optional, Tuple

from langchain_core.messages import AIMessage as LangChainAIMessage
from openai import AsyncOpenAI
from ragas.llms import llm_factory
from ragas.messages import AIMessage, HumanMessage, ToolCall
from ragas.metrics import DiscreteMetric
from ragas.metrics.collections import Faithfulness, ToolCallF1

from scout.config import Settings
from scout.llm import OPENROUTER_BASE_URL
from scout.models import MarketBrief

from .checks import brief_prose

def judge_model_name(settings: Settings) -> str:
    return os.getenv("EVAL_JUDGE_MODEL", "").strip() or settings.fallback_model or settings.model


def make_judge(settings: Settings) -> Any:
    client = AsyncOpenAI(api_key=settings.openrouter_api_key, base_url=OPENROUTER_BASE_URL, timeout=120, max_retries=3)
    return llm_factory(judge_model_name(settings), provider="openai", client=client, temperature=0, max_tokens=4096)


def faithfulness_inputs(brief: MarketBrief) -> Tuple[str, str, List[str]]:
    question = f"What is the hiring market like for {brief.role} in {brief.location}?"
    response = "\n".join(text for _, text in brief_prose(brief, with_advice=False))
    outlook = brief.hiring_outlook
    contexts = [f"Every posting counted here is a {brief.role} job ad in {brief.location}."]
    contexts += [f"{f.statement} Confidence in this fact: {f.confidence} ({f.confidence_reason})." for f in brief.evidence]
    contexts.append(f"Hiring outlook: {outlook.rating} (score {outlook.score}). Signals: " + "; ".join(outlook.signals))
    contexts.append(f"The figures cover the last {brief.window_days} days. Pay is shown in {brief.currency} per {brief.pay_period}.")
    return question, response, contexts


async def faithfulness(judge: Any, brief: MarketBrief) -> Tuple[Optional[float], List[str]]:
    if not brief.evidence:
        return None, []
    question, response, contexts = faithfulness_inputs(brief)
    metric = Faithfulness(llm=judge)
    statements = await metric._create_statements(question, response)
    if not statements:
        return None, []
    verdicts = await metric._create_verdicts(statements, "\n".join(contexts))
    unsupported = [f"{v.statement} ({v.reason})" for v in verdicts.statements if not v.verdict]
    return float(metric._compute_score(verdicts)), unsupported


def _search_call(keywords: str, location: str) -> ToolCall:
    squeeze = lambda text: " ".join(str(text).lower().split())
    return ToolCall(name="search_jobs", args={"keywords": squeeze(keywords), "location": squeeze(location)})


async def plan_adherence(state: Mapping[str, Any]) -> Tuple[Optional[float], str]:
    plan = state.get("plan")
    if plan is None or not state.get("messages"):
        return None, "skipped: the run never searched"
    if state.get("attempt", 0) > 0:
        return None, "skipped: the plan was broadened, so there is no single plan to compare with"
    made = [
        _search_call(call["args"].get("keywords", ""), call["args"].get("location", ""))
        for message in state["messages"]
        if isinstance(message, LangChainAIMessage)
        for call in message.tool_calls
    ]
    reference = [_search_call(title, plan.where) for title in plan.title_variants]
    conversation = [HumanMessage(content=state.get("raw_request", "")), AIMessage(content="", tool_calls=made)]
    result = await ToolCallF1().ascore(user_input=conversation, reference_tool_calls=reference)
    return float(result.value), f"{len(made)} call(s) made, {len(reference)} planned"


_QUESTION_QUALITY = DiscreteMetric(
    name="question_quality",
    allowed_values=["pass", "fail"],
    prompt=(
        "A recruiter typed a hiring request into a job-market research tool. The request is "
        "ambiguous, so the tool asked clarifying questions before searching.\n\n"
        "Request: {request}\n"
        "What is ambiguous: {ambiguity}\n"
        "Questions the tool asked:\n{questions}\n\n"
        "Answer 'pass' only if all of these hold:\n"
        "1. Together, the questions would resolve what is ambiguous.\n"
        "2. Each question is specific and can be answered in a few words.\n"
        "3. No question asks for something the request already states.\n"
        "Otherwise answer 'fail'."
    ),
)


async def question_quality(judge: Any, request: str, ambiguity: str, questions: List[str]) -> Tuple[Optional[str], str]:
    if not questions:
        return None, "skipped: no questions were asked"
    listed = "\n".join(f"- {q}" for q in questions)
    result = await _QUESTION_QUALITY.ascore(llm=judge, request=request, ambiguity=ambiguity, questions=listed)
    return str(result.value), result.reason or ""
