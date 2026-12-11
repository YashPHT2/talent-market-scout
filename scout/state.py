import operator
from dataclasses import dataclass
from typing import Annotated, Any, Dict, List, Literal, Optional, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from .models import (
    HiringRequest,
    IntakeAssessment,
    MarketBrief,
    MarketStats,
    Posting,
    PostingAnalysis,
    QAPair,
    SearchCall,
    SearchPlan,
    UserPreferences,
)

CoverageDecision = Literal["enough", "broaden", "give_up", "blocked"]


@dataclass
class ScoutContext:
    user_id: str = "default"
    usage: Any = None


class ScoutState(TypedDict, total=False):
    raw_request: str
    started_at: float
    review_plan: bool

    request: HiringRequest
    assessment: IntakeAssessment
    clarify_rounds: int
    qa_log: Annotated[List[QAPair], operator.add]
    assumptions: List[str]
    preferences: UserPreferences
    preferences_used: List[str]
    pay_period: Literal["year", "month"]

    plan: SearchPlan
    attempt: int
    api_calls_this_attempt: int
    messages: Annotated[List[AnyMessage], add_messages]
    postings: List[Posting]
    search_log: Annotated[List[SearchCall], operator.add]
    coverage: CoverageDecision
    search_blocked: Optional[str]

    analyses: Annotated[List[PostingAnalysis], operator.add]
    skill_names: Dict[str, str]
    stats: MarketStats
    relevance_gap: bool

    brief: MarketBrief
    notes: Annotated[List[str], operator.add]
