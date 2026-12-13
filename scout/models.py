from datetime import datetime
from typing import List, Literal, Optional, get_args

from pydantic import BaseModel, Field

ADZUNA_COUNTRIES = {
    "at": ("Austria", "EUR"),
    "au": ("Australia", "AUD"),
    "be": ("Belgium", "EUR"),
    "br": ("Brazil", "BRL"),
    "ca": ("Canada", "CAD"),
    "ch": ("Switzerland", "CHF"),
    "de": ("Germany", "EUR"),
    "es": ("Spain", "EUR"),
    "fr": ("France", "EUR"),
    "gb": ("United Kingdom", "GBP"),
    "in": ("India", "INR"),
    "it": ("Italy", "EUR"),
    "mx": ("Mexico", "MXN"),
    "nl": ("Netherlands", "EUR"),
    "nz": ("New Zealand", "NZD"),
    "pl": ("Poland", "PLN"),
    "sg": ("Singapore", "SGD"),
    "us": ("United States", "USD"),
    "za": ("South Africa", "ZAR"),
}

CountryCode = Literal[
    "at", "au", "be", "br", "ca", "ch", "de", "es", "fr", "gb",
    "in", "it", "mx", "nl", "nz", "pl", "sg", "us", "za",
]
assert set(get_args(CountryCode)) == set(ADZUNA_COUNTRIES)


class HiringRequest(BaseModel):
    """What the user wants researched, as understood so far."""

    role: str = Field(
        description="The occupation as job ads title it, in title case, e.g. 'Data Analyst'."
    )
    location: str = Field(
        description="Where to search, spelled the way job boards write it, e.g. 'Bangalore', 'Austin', 'Texas'."
    )
    country: Optional[CountryCode] = Field(
        default=None,
        description="Two-letter Adzuna country code for the location. Null if unknown or not a supported country.",
    )
    country_name: str = Field(
        default="unknown",
        description="ALWAYS fill this: the English name of the country the location is in (e.g. 'India', 'Nigeria'), "
        "whether or not it is supported. Use 'unknown' only if you truly cannot tell.",
    )
    seniority: Literal["any", "entry", "mid", "senior", "lead"] = Field(
        default="any", description="Seniority if the user gave one, otherwise 'any'."
    )
    work_mode: Literal["any", "remote", "hybrid", "onsite"] = Field(
        default="any", description="Remote / hybrid / on-site if the user gave it, otherwise 'any'."
    )
    currency: Optional[str] = Field(
        default=None,
        description="ISO 4217 code only if the user asked for one; otherwise null (the country's currency is used).",
    )
    pay_period: Optional[Literal["year", "month"]] = Field(
        default=None, description="Only if the user asked to see pay per month or per year; otherwise null."
    )
    other_details: Optional[str] = Field(
        default=None, description="Any other detail the user gave that matters, in a few words."
    )


class ClarifyingQuestion(BaseModel):
    question: str = Field(description="One short question for the user.")
    why: str = Field(description="What the answer changes in the search, in a few words.")
    options: List[str] = Field(
        default_factory=list, description="2-4 likely answers the user can pick from."
    )


class IntakeAssessment(BaseModel):
    """The intake step's verdict: the parsed request, and whether we must ask before searching."""

    request: HiringRequest
    is_clear: bool = Field(
        description="True if a job search would return one coherent kind of job in one place."
    )
    ambiguities: List[str] = Field(
        default_factory=list, description="Each thing that is unclear and why it matters. Empty when clear."
    )
    questions: List[ClarifyingQuestion] = Field(
        default_factory=list, description="At most 3 questions, one per ambiguity. Empty when clear."
    )
    assumptions: List[str] = Field(
        default_factory=list,
        description="Interpretations you made without asking, e.g. how you read a vague answer.",
    )
    unsupported_country: Optional[str] = Field(
        default=None,
        description="Name of the country, if the location is in a country outside the supported list; otherwise null.",
    )
    role_given: bool = Field(
        default=True,
        description="False only if the user has named no real job role at all, in the request or in any answer (random words, a made-up title, nothing). A broad family word such as 'Engineer' counts as named.",
    )
    location_given: bool = Field(
        default=True,
        description="False only if the user has named no place at all, in the request or in any answer. A wide area such as a state or country counts as named.",
    )


class QAPair(BaseModel):
    """One clarifying question and the user's answer (kept for the run notes)."""

    round: int
    question: str
    answer: str


class SearchPlan(BaseModel):
    title_variants: List[str] = Field(
        description="2-4 job-ad titles for this same occupation, most common first."
    )
    where: str = Field(description="The location string to search.")
    title_only: bool = Field(
        default=True,
        description="True: match keywords in ad titles only (precise). False: also match the ad text (broader).",
    )
    max_days_old: int = Field(default=30, description="Only ads posted within this many days (1-180).")
    target_postings: int = Field(
        default=100, description="How many unique postings to aim for (30-200)."
    )
    rationale: str = Field(default="", description="One sentence on why this plan.")


class BroadenedPlan(BaseModel):
    plan: SearchPlan
    changes: List[str] = Field(
        description="Each change from the previous plan, in plain words, e.g. 'Added the title BI Analyst'."
    )


class Posting(BaseModel):
    """One job ad, normalised from Adzuna. Every number in the brief must trace back to these."""

    id: str
    title: str
    company: Optional[str] = None
    location: Optional[str] = None
    area: List[str] = Field(default_factory=list)
    created: Optional[datetime] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_is_predicted: bool = False
    contract_type: Optional[str] = None
    contract_time: Optional[str] = None
    category: Optional[str] = None
    description: str = ""
    url: Optional[str] = None
    found_by: str = ""


class SearchCall(BaseModel):
    """One Adzuna call made by the search agent (kept for traceability and run notes)."""

    attempt: int
    keywords: str
    location: str
    page: int
    max_days_old: int
    title_only: bool
    total_available: Optional[int] = None
    returned: int = 0
    new_unique: int = 0
    from_cache: bool = False
    error: Optional[str] = None


class UserPreferences(BaseModel):
    """Remembered across runs for each user."""

    currency: Optional[str] = None
    pay_period: Optional[Literal["year", "month"]] = None
    usual_country: Optional[CountryCode] = None


class PostingExtraction(BaseModel):
    """What the LLM reads out of one ad."""

    ref: int = Field(description="The ad's ref number exactly as given.")
    relevant: bool = Field(description="True if the ad is for the requested occupation, at any seniority.")
    seniority: Literal["entry", "mid", "senior", "lead", "unknown"] = Field(
        default="unknown", description="Seniority the ad asks for; 'unknown' if not stated."
    )
    work_mode: Literal["remote", "hybrid", "onsite", "unknown"] = Field(
        default="unknown", description="Only if the ad states it; otherwise 'unknown'."
    )
    skills: List[str] = Field(
        default_factory=list,
        description="Skills, tools and qualifications the ad asks for, as short canonical names, each once.",
    )


class BatchExtraction(BaseModel):
    ads: List[PostingExtraction] = Field(description="One entry for every ad in the batch.")


class SkillGroup(BaseModel):
    canonical: str = Field(description="The skill's name as professionals write it, e.g. 'PostgreSQL'.")
    variants: List[str] = Field(description="Input names that mean this same skill.")


class SkillMerge(BaseModel):
    groups: List[SkillGroup] = Field(
        default_factory=list, description="Only groups that merge two or more input names."
    )


class PostingAnalysis(BaseModel):
    """An extraction matched back to its posting (kept in state)."""

    posting_id: str
    relevant: bool
    seniority: str = "unknown"
    work_mode: str = "unknown"
    skills: List[str] = Field(default_factory=list)


class CountShare(BaseModel):
    name: str
    count: int
    share: float


class SalaryStats(BaseModel):
    """Pay statistics, annual, in the country's currency."""

    basis: Literal["employer_listed", "adzuna_estimate"]
    currency: str
    sample_size: int = 0
    median: Optional[float] = None
    p25: Optional[float] = None
    p75: Optional[float] = None
    low: Optional[float] = None
    high: Optional[float] = None
    converted_to_annual: int = 0
    unreadable: int = 0
    units_unreliable: bool = False
    posting_ids: List[str] = Field(default_factory=list)


class MarketStats(BaseModel):
    """Every number in the brief comes from here, computed in Python from the postings."""

    currency: str
    window_days: int
    postings_fetched: int = 0
    postings_analysed: int = 0
    relevant_postings: int = 0
    skills_base: int = 0
    adzuna_total_matches: Optional[int] = None
    dated_postings: int = 0
    posted_last_7_days: int = 0
    median_age_days: Optional[float] = None
    newest: Optional[str] = None
    oldest: Optional[str] = None
    distinct_employers: int = 0
    top_employers: List[CountShare] = Field(default_factory=list)
    pay_disclosed: int = 0
    pay_estimated_only: int = 0
    pay_missing: int = 0
    salary_listed: SalaryStats
    salary_estimated: SalaryStats
    hourly_contract_rates: int = 0
    excluded_by_request: int = 0
    top_skills: List[CountShare] = Field(default_factory=list)
    seniority_mix: List[CountShare] = Field(default_factory=list)
    work_mode_mix: List[CountShare] = Field(default_factory=list)
    top_titles: List[CountShare] = Field(default_factory=list)


Confidence = Literal["High", "Medium", "Low"]
Topic = Literal["demand", "employers", "pay", "skills", "seniority", "work_mode", "titles"]


class Evidence(BaseModel):
    """A fact built in Python from MarketStats; the LLM may only cite these."""

    id: str
    topic: Topic
    statement: str
    postings_behind: int
    confidence: Confidence
    confidence_reason: str


class DraftInsight(BaseModel):
    evidence_ids: List[str] = Field(description="Ids of the facts this finding rests on, e.g. ['F2'].")
    finding: str = Field(
        description="One or two sentences on what the fact means for hiring. Only numbers from those facts, written the same way."
    )


class BriefDraft(BaseModel):
    """The parts of the brief the LLM writes."""

    summary: str = Field(description="2-3 sentences on the market for this role and location.")
    insights: List[DraftInsight] = Field(description="4-7 findings, most useful to the client first.")
    job_title: str = Field(description="The job title to advertise, chosen from the common titles listed.")
    title_reason: str = Field(description="One short reason for that title.")
    lead_skills: List[str] = Field(description="3-6 skills to lead the job description with, from the skills listed.")
    advice: List[str] = Field(description="1-3 practical tips for the job ad, each grounded in a fact.")
    outlook_reason: str = Field(description="One line explaining the given hiring outlook from its signals.")


class Insight(BaseModel):
    topic: Topic
    finding: str
    confidence: Confidence
    postings_behind: int
    evidence_ids: List[str]
    confidence_reason: str


class SalaryBand(BaseModel):
    currency: str
    period: Literal["year", "month"]
    low: Optional[float] = None
    median: Optional[float] = None
    high: Optional[float] = None
    basis: str
    confidence: Confidence = "Low"
    display: str


class Recommendations(BaseModel):
    job_title: str
    title_reason: str
    salary_band: SalaryBand
    lead_skills: List[str]
    advice: List[str] = Field(default_factory=list)


class HiringOutlook(BaseModel):
    rating: Literal["Favourable", "Competitive", "Hard to fill", "Insufficient data"]
    reason: str
    score: int
    signals: List[str]


class RunNotes(BaseModel):
    questions_asked: List[QAPair] = Field(default_factory=list)
    assumptions: List[str] = Field(default_factory=list)
    preferences_used: List[str] = Field(default_factory=list)
    search_plan: Optional[SearchPlan] = None
    searches: List[str] = Field(default_factory=list)
    adzuna_calls: int = 0
    postings_fetched: int = 0
    postings_analysed: int = 0
    relevant_postings: int = 0
    events: List[str] = Field(default_factory=list)
    fact_check: List[str] = Field(default_factory=list)
    model: str = ""
    generated_at: str = ""
    duration_seconds: Optional[float] = None
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


class MarketBrief(BaseModel):
    role: str
    location: str
    country: Optional[str] = None
    currency: str
    pay_period: Literal["year", "month"] = "year"
    window_days: int
    summary: str
    insights: List[Insight]
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    evidence: List[Evidence]
    stats: MarketStats
    run_notes: RunNotes


STATE_MODELS = tuple(
    obj
    for obj in list(globals().values())
    if isinstance(obj, type) and issubclass(obj, BaseModel) and obj.__module__ == __name__
)
