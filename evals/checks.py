import json
import statistics
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from scout.analysis import skill_in_text, skill_key
from scout.brief import allowed_numbers, render_markdown, scope_problem, unsupported_numbers
from scout.config import Settings
from scout.models import MarketBrief, Posting, PostingAnalysis

RATINGS = ("Favourable", "Competitive", "Hard to fill", "Insufficient data")


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


def brief_prose(brief: MarketBrief, with_advice: bool = True) -> List[Tuple[str, str]]:
    parts = [("summary", brief.summary), ("outlook reason", brief.hiring_outlook.reason)]
    parts += [(f"finding {i + 1}", insight.finding) for i, insight in enumerate(brief.insights)]
    if with_advice:
        parts.append(("title reason", brief.recommendations.title_reason))
        parts += [(f"advice {i + 1}", tip) for i, tip in enumerate(brief.recommendations.advice)]
    return [(where, text) for where, text in parts if text]


def relevant_postings(state: Mapping[str, Any]) -> List[Posting]:
    request = state.get("request")
    want_level = getattr(request, "seniority", "any")
    want_mode = getattr(request, "work_mode", "any")
    read: Dict[str, PostingAnalysis] = {a.posting_id: a for a in state.get("analyses", [])}
    kept = []
    for posting in state.get("postings", []):
        analysis = read.get(posting.id)
        if analysis is None:
            kept.append(posting)
            continue
        if not analysis.relevant:
            continue
        if want_level != "any" and analysis.seniority not in (want_level, "unknown"):
            continue
        if want_mode != "any" and analysis.work_mode not in (want_mode, "unknown"):
            continue
        kept.append(posting)
    return kept


def skill_grounding(state: Mapping[str, Any]) -> Tuple[int, int, List[str]]:
    read = {a.posting_id: a for a in state.get("analyses", [])}
    grounded = total = 0
    not_found: List[str] = []
    for posting in relevant_postings(state):
        analysis = read.get(posting.id)
        for skill in analysis.skills if analysis else []:
            total += 1
            if skill_in_text(skill, f"{posting.title} {posting.description}"):
                grounded += 1
            else:
                not_found.append(f"{skill} (posting {posting.id})")
    return grounded, total, not_found


def _check_schema(brief: MarketBrief) -> Check:
    try:
        MarketBrief.model_validate(json.loads(brief.model_dump_json()))
        markdown = render_markdown(brief)
    except Exception as exc:
        return Check("brief is valid JSON and Markdown", False, f"{type(exc).__name__}: {exc}")
    return Check("brief is valid JSON and Markdown", bool(markdown.strip()), "" if markdown.strip() else "empty Markdown")


def _check_numbers(brief: MarketBrief) -> Check:
    allowed = allowed_numbers(brief.evidence, " ".join(brief.hiring_outlook.signals) + f" {brief.role} {brief.location}")
    bad = [f"{where}: {', '.join(nums)}" for where, text in brief_prose(brief) if (nums := unsupported_numbers(text, allowed))]
    return Check("every number in the prose is in the evidence", not bad, "; ".join(bad))


def _check_scope(brief: MarketBrief) -> Check:
    bad = [f"{where}: {why}" for where, text in brief_prose(brief) if (why := scope_problem(text, brief.evidence))]
    return Check("figures about some postings say how many they cover", not bad, "; ".join(bad))


def _check_evidence_links(brief: MarketBrief) -> Check:
    facts = {f.id: f for f in brief.evidence}
    problems = []
    for i, insight in enumerate(brief.insights, 1):
        cited = [facts[e] for e in insight.evidence_ids if e in facts]
        if not cited or len(cited) != len(insight.evidence_ids):
            problems.append(f"finding {i} cites an unknown fact")
        elif insight.postings_behind != min(f.postings_behind for f in cited):
            problems.append(f"finding {i} claims {insight.postings_behind} postings, its facts say otherwise")
    return Check("every finding cites known evidence", not problems, "; ".join(problems))


def _check_recomputed(brief: MarketBrief, state: Mapping[str, Any]) -> Check:
    stats = brief.stats
    relevant = relevant_postings(state)
    by_id = {p.id: p for p in state.get("postings", [])}
    problems = []

    if len(relevant) != stats.relevant_postings:
        problems.append(f"relevant postings: brief {stats.relevant_postings}, recount {len(relevant)}")

    listed = [p for p in relevant if (p.salary_min or p.salary_max) and not p.salary_is_predicted]
    if len(listed) != stats.pay_disclosed:
        problems.append(f"postings stating pay: brief {stats.pay_disclosed}, recount {len(listed)}")

    pay = stats.salary_listed
    missing = [i for i in pay.posting_ids if i not in by_id]
    if missing:
        problems.append(f"{len(missing)} salary posting id(s) are not in the fetched postings")
    elif pay.sample_size and not pay.converted_to_annual:
        points = []
        for posting in (by_id[i] for i in pay.posting_ids):
            values = [v for v in (posting.salary_min, posting.salary_max) if v]
            points.append(sum(values) / len(values))
        if abs(statistics.median(points) - (pay.median or 0)) > 1:
            problems.append(f"median pay: brief {pay.median}, recount {round(statistics.median(points))}")

    if stats.top_skills:
        top = stats.top_skills[0]
        names = state.get("skill_names", {})
        read = {a.posting_id: a for a in state.get("analyses", [])}
        count = sum(
            1 for p in relevant if p.id in read and top.name in {names.get(skill_key(s), s) for s in read[p.id].skills}
        )
        if count != top.count:
            problems.append(f"top skill {top.name}: brief {top.count}, recount {count}")

    return Check("headline numbers match a recount from the postings", not problems, "; ".join(problems))


def _check_postings_real(state: Mapping[str, Any]) -> Check:
    postings: Sequence[Posting] = state.get("postings", [])
    bad = [p.id for p in postings if not p.id or not p.url]
    duplicates = len(postings) - len({p.id for p in postings})
    detail = "; ".join(filter(None, [f"{len(bad)} without an id or link" if bad else "", f"{duplicates} duplicate id(s)" if duplicates else ""]))
    return Check("every posting has an id and a link, with no duplicates", not detail, detail)


def _check_outlook(brief: MarketBrief) -> Check:
    outlook, n = brief.hiring_outlook, brief.stats.relevant_postings
    if outlook.rating not in RATINGS:
        return Check("outlook follows the scoring rule", False, f"unknown rating {outlook.rating!r}")
    expected = "Insufficient data" if n == 0 else "Favourable" if outlook.score <= 1 else "Competitive" if outlook.score <= 3 else "Hard to fill"
    ok = outlook.rating == expected and bool(outlook.reason.strip())
    return Check("outlook follows the scoring rule", ok, "" if ok else f"rating {outlook.rating!r}, score {outlook.score}, {n} postings")


def _check_limits(state: Mapping[str, Any], settings: Settings) -> Check:
    problems = []
    if state.get("attempt", 0) > settings.max_broaden_retries:
        problems.append(f"broadened {state['attempt']} times")
    if state.get("clarify_rounds", 0) > settings.max_clarify_rounds:
        problems.append(f"asked in {state['clarify_rounds']} rounds")
    per_attempt: Dict[int, int] = {}
    for call in state.get("search_log", []):
        per_attempt[call.attempt] = per_attempt.get(call.attempt, 0) + 1
    over = {a: n for a, n in per_attempt.items() if n > settings.search_call_budget}
    if over:
        problems.append(f"search budget exceeded: {over}")
    return Check("retry, question and search limits are respected", not problems, "; ".join(problems))


def _check_run_notes(brief: MarketBrief, state: Mapping[str, Any], settings: Settings) -> Check:
    notes, problems = brief.run_notes, []
    if len(notes.questions_asked) != len(state.get("qa_log", [])):
        problems.append("questions and answers are missing from the run notes")
    if notes.relevant_postings != brief.stats.relevant_postings:
        problems.append("run notes disagree with the statistics on relevant postings")
    if brief.stats.relevant_postings < settings.min_postings and not notes.events:
        problems.append("thin data, but the run notes do not say so")
    return Check("run notes record questions, counts and thin data", not problems, "; ".join(problems))


def run_checks(state: Mapping[str, Any], settings: Settings) -> List[Check]:
    brief: Optional[MarketBrief] = state.get("brief")
    if brief is None:
        return [Check("the run produced a brief", False, "no brief in the final state")]
    return [
        Check("the run produced a brief", True),
        _check_schema(brief),
        _check_numbers(brief),
        _check_scope(brief),
        _check_evidence_links(brief),
        _check_recomputed(brief, state),
        _check_postings_real(state),
        _check_outlook(brief),
        _check_limits(state, settings),
        _check_run_notes(brief, state, settings),
    ]
