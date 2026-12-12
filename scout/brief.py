import re
from datetime import datetime, timezone
from typing import Collection, Dict, Iterable, List, Optional, Sequence, Tuple

from .models import (
    ADZUNA_COUNTRIES,
    BriefDraft,
    Confidence,
    CountShare,
    Evidence,
    HiringOutlook,
    HiringRequest,
    Insight,
    MarketBrief,
    MarketStats,
    Recommendations,
    RunNotes,
    SalaryBand,
    SalaryStats,
)


HIGH_N, MEDIUM_N = 30, 10
PAY_HIGH_N, PAY_MEDIUM_N, PAY_MAX_SPREAD = 20, 8, 1.8
SKILLS_MEDIUM_N = 20

RANK = {"High": 3, "Medium": 2, "Low": 1}


def volume_confidence(n: int) -> Tuple[Confidence, str]:
    if n >= HIGH_N:
        return "High", f"based on {n} postings"
    if n >= MEDIUM_N:
        return "Medium", f"only {n} postings"
    return "Low", f"only {n} postings, so directional"


def pay_confidence(s: SalaryStats) -> Tuple[Confidence, str]:
    if s.basis == "adzuna_estimate":
        return "Low", "Adzuna's model estimates, not salaries employers published"
    spread = (s.p75 / s.p25) if s.p25 else None
    if s.sample_size >= PAY_HIGH_N and spread and spread <= PAY_MAX_SPREAD:
        return "High", f"{s.sample_size} employer pay bands with a consistent spread"
    if s.sample_size >= PAY_MEDIUM_N:
        wide = f"; wide spread ({spread:.1f}x between the 25th and 75th percentile)" if spread and spread > PAY_MAX_SPREAD else ""
        return "Medium", f"{s.sample_size} employer pay bands{wide}"
    return "Low", f"only {s.sample_size} employer pay band(s)"


def skills_confidence(base: int) -> Tuple[Confidence, str]:
    reason = "ads are cut to 500 characters, so shares are lower bounds"
    if base >= SKILLS_MEDIUM_N:
        return "Medium", f"{base} analysed postings; {reason}"
    return "Low", f"only {base} analysed postings; {reason}"


SYMBOLS = {
    "USD": "$", "GBP": "£", "EUR": "€", "INR": "₹", "AUD": "A$", "CAD": "C$", "NZD": "NZ$",
    "SGD": "S$", "ZAR": "R", "BRL": "R$", "MXN": "MX$", "CHF": "CHF ", "PLN": "PLN ",
}


def money(value: Optional[float], currency: str, period: str = "year") -> str:
    if value is None:
        return "n/a"
    v = value / 12 if period == "month" else value
    symbol = SYMBOLS.get(currency, currency + " ")
    if currency == "INR" and v >= 100_000:
        return f"{symbol}{v / 100_000:.1f}L"
    if v >= 10_000:
        return f"{symbol}{round(v / 1000):,}k"
    return f"{symbol}{v:,.0f}"


def pct(part: float, whole: float) -> int:
    return round(100 * part / whole) if whole else 0


def build_evidence(stats: MarketStats, period: str = "year") -> List[Evidence]:
    facts: List[Evidence] = []
    cur = stats.currency

    def add(topic: str, statement: str, n: int, conf: Tuple[Confidence, str]) -> None:
        facts.append(
            Evidence(
                id=f"F{len(facts) + 1}", topic=topic, statement=statement,
                postings_behind=n, confidence=conf[0], confidence_reason=conf[1],
            )
        )

    rel = stats.relevant_postings
    if not rel:
        return facts

    volume = f"{rel} relevant postings were found from the last {stats.window_days} days"
    if stats.widened_to:
        volume += f" across {stats.widened_to}, after too few were found in the requested location"
    if stats.adzuna_total_matches:
        volume += f"; Adzuna reports {stats.adzuna_total_matches:,} ads matching the lead title search"
    add("demand", volume + ".", rel, volume_confidence(rel))

    if stats.dated_postings and stats.median_age_days is not None:
        add(
            "demand",
            f"{stats.posted_last_7_days} of {stats.dated_postings} postings ({pct(stats.posted_last_7_days, stats.dated_postings)}%) "
            f"were posted in the last 7 days; the median posting is {stats.median_age_days:.0f} days old.",
            stats.dated_postings,
            volume_confidence(stats.dated_postings),
        )

    if stats.top_employers:
        names = ", ".join(f"{e.name} ({e.count})" for e in stats.top_employers)
        top_share = pct(sum(e.count for e in stats.top_employers), rel)
        add(
            "employers",
            f"{stats.distinct_employers} different employers are hiring. The {len(stats.top_employers)} most active are {names}; "
            f"those {len(stats.top_employers)} together account for {top_share}% of postings.",
            rel,
            volume_confidence(rel),
        )

    add(
        "pay",
        f"{stats.pay_disclosed} of {rel} postings ({pct(stats.pay_disclosed, rel)}%) state a salary from the employer; "
        f"{stats.pay_estimated_only} more show only an Adzuna estimate and {stats.pay_missing} show none.",
        rel,
        volume_confidence(rel),
    )

    s = stats.salary_listed
    if s.sample_size:
        add(
            "pay",
            f"Employer-listed pay, from {s.sample_size} posting(s) with a distinct employer and salary range "
            f"(one employer repeating the same range counts once): median {money(s.median, cur, period)} per {period}, "
            f"middle 50% {money(s.p25, cur, period)} to {money(s.p75, cur, period)}.",
            s.sample_size,
            pay_confidence(s),
        )
    e = stats.salary_estimated
    if s.sample_size < PAY_MEDIUM_N and e.sample_size >= 5:
        add(
            "pay",
            f"Adzuna's estimated pay for {e.sample_size} postings: median {money(e.median, cur, period)} per {period}, "
            f"middle 50% {money(e.p25, cur, period)} to {money(e.p75, cur, period)} (model estimates, not employer data).",
            e.sample_size,
            pay_confidence(e),
        )
    if s.unreadable:
        if s.units_unreliable:
            text = (
                f"{s.unreadable} posting(s) list employer pay, but the figures are in mixed or unknown units "
                "(for example monthly and annual amounts side by side), so no employer pay figures are reported."
            )
        else:
            text = f"{s.unreadable} posting(s) list pay in a unit that could not be told, and are left out of the salary figures."
        add("pay", text, s.unreadable, ("Low", "the unit of these pay figures is not known"))
    if stats.hourly_contract_rates:
        n = stats.hourly_contract_rates
        add(
            "pay",
            f"{n} posting(s) quote hourly contract rates; they are left out of the salary figures because annualised "
            "contract rates are not comparable with salaries.",
            n,
            volume_confidence(n),
        )

    if stats.top_skills:
        skills = ", ".join(f"{k.name} {k.count} ({pct(k.count, stats.skills_base)}%)" for k in stats.top_skills[:8])
        add(
            "skills",
            f"Most requested skills across {stats.skills_base} analysed postings: {skills}.",
            stats.skills_base,
            skills_confidence(stats.skills_base),
        )

    known = sum(m.count for m in stats.seniority_mix)
    if known >= 5:
        shares = {m.name: m.count for m in stats.seniority_mix}
        coverage = pct(known, stats.skills_base)
        conf = volume_confidence(known)
        if coverage < 50 and conf[0] != "Low":
            conf = ("Low" if conf[0] == "Medium" else "Medium", f"only {coverage}% of postings state a level")
        add(
            "seniority",
            f"Of {known} postings that state a level ({coverage}% of those analysed): senior or lead "
            f"{pct(shares.get('senior', 0) + shares.get('lead', 0), known)}%, mid-level {pct(shares.get('mid', 0), known)}%, "
            f"entry level {pct(shares.get('entry', 0), known)}%.",
            known,
            conf,
        )

    known = sum(m.count for m in stats.work_mode_mix)
    if known >= 5:
        shares = {m.name: m.count for m in stats.work_mode_mix}
        add(
            "work_mode",
            f"Of {known} postings that state a work arrangement: remote {pct(shares.get('remote', 0), known)}%, "
            f"hybrid {pct(shares.get('hybrid', 0), known)}%, on-site {pct(shares.get('onsite', 0), known)}%.",
            known,
            volume_confidence(known),
        )

    if stats.top_titles:
        titles = ", ".join(f"{t.name} ({t.count})" for t in stats.top_titles)
        add("titles", f"Most common job titles: {titles}.", rel, volume_confidence(rel))

    return facts


def score_outlook(stats: MarketStats) -> HiringOutlook:
    if stats.relevant_postings == 0:
        return HiringOutlook(
            rating="Insufficient data", reason="", score=0,
            signals=["no relevant postings were found, so demand could not be measured"],
        )
    score, signals = 0, []
    if stats.adzuna_total_matches is not None:
        per_month = stats.adzuna_total_matches * 30 / max(stats.window_days, 1)
        points = 3 if per_month >= 500 else 2 if per_month >= 200 else 1 if per_month >= 60 else 0
        score += points
        signals.append(f"ad volume: about {round(per_month):,} matching ad{'' if round(per_month) == 1 else 's'} per 30 days (+{points})")
    if stats.relevant_postings >= HIGH_N and stats.distinct_employers >= 0.5 * stats.relevant_postings:
        score += 1
        signals.append(f"many employers competing: {stats.distinct_employers} employers for {stats.relevant_postings} postings (+1)")
    if stats.dated_postings and stats.posted_last_7_days / stats.dated_postings >= 0.4:
        score += 1
        signals.append(f"urgency: {pct(stats.posted_last_7_days, stats.dated_postings)}% posted in the last 7 days (+1)")
    known = sum(m.count for m in stats.seniority_mix)
    senior = sum(m.count for m in stats.seniority_mix if m.name in ("senior", "lead"))
    if known >= 5 and known >= 0.5 * stats.skills_base and senior / known >= 0.5:
        score += 1
        signals.append(f"seniority skew: {pct(senior, known)}% of the {known} postings that state a level are senior or lead (+1)")
    if stats.relevant_postings < HIGH_N:
        signals.append(f"thin evidence: only {stats.relevant_postings} relevant postings, so treat the rating as directional")
    signals.append("demand-side signals only: Adzuna has no data on candidate supply")

    rating = "Favourable" if score <= 1 else "Competitive" if score <= 3 else "Hard to fill"
    return HiringOutlook(rating=rating, reason="", score=score, signals=signals)


_NUMBER = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s*(lakh|LPA|L|k|K|%)?(?![\w])")
_SCALE = {"k": 1e3, "K": 1e3, "L": 1e5, "lakh": 1e5, "LPA": 1e5}


def numbers_in(text: str) -> List[Tuple[str, float]]:
    found = []
    for match in _NUMBER.finditer(text or ""):
        raw, suffix = match.group(1), match.group(2) or ""
        try:
            value = float(raw.replace(",", ""))
        except ValueError:
            continue
        found.append((match.group(0).strip(), value * _SCALE.get(suffix, 1)))
    return found


def allowed_numbers(facts: Iterable[Evidence], extra_text: str = "") -> List[float]:
    values = [v for f in facts for _, v in numbers_in(f.statement)]
    values += [v for _, v in numbers_in(extra_text)]
    return values


def unsupported_numbers(text: str, allowed: Sequence[float]) -> List[str]:
    bad = []
    for raw, value in numbers_in(text):
        if value <= 10 and value == int(value):
            continue
        if not any(abs(value - a) <= max(0.5, 0.005 * abs(a)) for a in allowed):
            bad.append(raw)
    return bad


def draft_parts(draft: BriefDraft) -> List[Tuple[str, str]]:
    parts = [("summary", draft.summary), ("outlook_reason", draft.outlook_reason), ("title_reason", draft.title_reason)]
    parts += [(f"insight {i + 1}", ins.finding) for i, ins in enumerate(draft.insights)]
    parts += [(f"advice {i + 1}", tip) for i, tip in enumerate(draft.advice)]
    return parts


PARTIAL_TOPICS = ("seniority", "work_mode")


def _percentages(text: str) -> List[float]:
    return [value for raw, value in numbers_in(text) if raw.endswith("%")]


def scope_problem(text: str, facts: Sequence[Evidence]) -> str:
    elsewhere = {v for f in facts if f.topic not in PARTIAL_TOPICS for v in _percentages(f.statement)}
    numbers = {value for _, value in numbers_in(text)}
    for fact in facts:
        if fact.topic not in PARTIAL_TOPICS:
            continue
        quoted = [v for v in _percentages(text) if v in _percentages(fact.statement) and v not in elsewhere]
        if quoted and fact.postings_behind not in numbers:
            return (
                f"quotes {quoted[0]:g}% from {fact.id}, which covers only the {fact.postings_behind} postings that state it; "
                f"say so, for example 'of the {fact.postings_behind} postings that state it'"
            )
    return ""


def check_draft(draft: BriefDraft, allowed: Sequence[float], facts: Sequence[Evidence] = ()) -> Dict[str, str]:
    problems = {}
    for where, text in draft_parts(draft):
        bad = unsupported_numbers(text, allowed)
        if bad:
            problems[where] = f"uses numbers not in the facts: {', '.join(bad)}"
        elif scope := scope_problem(text, facts):
            problems[where] = scope
    return problems


def strip_unsupported(draft: BriefDraft, flagged: Collection[str]) -> BriefDraft:
    def keep(where: str, text: str) -> str:
        return "" if where in flagged else text

    return draft.model_copy(
        update={
            "summary": keep("summary", draft.summary),
            "outlook_reason": keep("outlook_reason", draft.outlook_reason),
            "title_reason": keep("title_reason", draft.title_reason),
            "insights": [ins for i, ins in enumerate(draft.insights) if f"insight {i + 1}" not in flagged],
            "advice": [tip for i, tip in enumerate(draft.advice) if f"advice {i + 1}" not in flagged],
        }
    )


def salary_band(stats: MarketStats, period: str) -> SalaryBand:
    cur = stats.currency
    s = stats.salary_listed
    if s.sample_size >= 3:
        basis = f"middle 50% of {s.sample_size} employer-listed pay bands"
    elif stats.salary_estimated.sample_size >= 5:
        s = stats.salary_estimated
        basis = f"middle 50% of {s.sample_size} Adzuna salary estimates (no employer data; low confidence)"
    else:
        why = (
            "no reliable salary data: employer pay is listed in mixed or unknown units"
            if stats.salary_listed.units_unreliable
            else "not enough salary data"
        )
        return SalaryBand(currency=cur, period=period, basis=why, display=why)
    divide = 12 if period == "month" else 1
    confidence, reason = pay_confidence(s)
    return SalaryBand(
        currency=cur,
        period=period,
        low=round(s.p25 / divide),
        median=round(s.median / divide),
        high=round(s.p75 / divide),
        basis=basis,
        confidence=confidence,
        display=(
            f"{money(s.p25, cur, period)} to {money(s.p75, cur, period)} per {period} "
            f"(median {money(s.median, cur, period)}); {confidence} confidence: {reason}"
        ),
    )


def fallback_summary(request: HiringRequest, stats: MarketStats, outlook: HiringOutlook, facts: List[Evidence]) -> str:
    if not stats.relevant_postings:
        return f"No usable job postings were found for {request.role} in {request.location}, so no market picture can be given."
    text = (
        f"{stats.relevant_postings} relevant {request.role} postings in {request.location} over the last "
        f"{stats.window_days} days, from {stats.distinct_employers} employers."
    )
    pay = next((f for f in facts if f.statement.startswith("Employer-listed pay")), None)
    if pay:
        text += " " + pay.statement
    return text + f" Hiring outlook: {outlook.rating}."


def _plain_signals(signals: Sequence[str]) -> str:
    return "; ".join(re.sub(r"\s*\(\+\d+\)", "", signal) for signal in signals)


def assemble_brief(
    *,
    request: HiringRequest,
    stats: MarketStats,
    facts: List[Evidence],
    outlook: HiringOutlook,
    draft: Optional[BriefDraft],
    period: str,
    run_notes: RunNotes,
) -> MarketBrief:
    by_id: Dict[str, Evidence] = {f.id: f for f in facts}
    allowed_skills = {s.name.lower(): s.name for s in stats.top_skills}
    insights: List[Insight] = []

    if draft:
        for d in draft.insights:
            cited = [by_id[i] for i in dict.fromkeys(d.evidence_ids) if i in by_id]
            if not cited or not d.finding.strip():
                run_notes.fact_check.append(f"Dropped a finding that cited no known fact: {d.finding[:80]}")
                continue
            weakest = min(cited, key=lambda f: (RANK[f.confidence], f.postings_behind))
            insights.append(
                Insight(
                    topic=cited[0].topic,
                    finding=d.finding.strip(),
                    confidence=weakest.confidence,
                    postings_behind=min(f.postings_behind for f in cited),
                    evidence_ids=[f.id for f in cited],
                    confidence_reason=weakest.confidence_reason,
                )
            )
    if not insights:
        insights = [
            Insight(
                topic=f.topic, finding=f.statement, confidence=f.confidence, postings_behind=f.postings_behind,
                evidence_ids=[f.id], confidence_reason=f.confidence_reason,
            )
            for f in facts
        ]

    lead_skills = [allowed_skills[s.lower()] for s in (draft.lead_skills if draft else []) if s.lower() in allowed_skills]
    for s in stats.top_skills:
        if len(lead_skills) >= 5:
            break
        if s.name not in lead_skills:
            lead_skills.append(s.name)

    top_title = stats.top_titles[0].name if stats.top_titles else request.role
    job_title = (draft.job_title.strip() if draft and draft.job_title.strip() else top_title)
    title_reason = (
        draft.title_reason.strip()
        if draft and draft.title_reason.strip()
        else f"The most common title in the postings ({stats.top_titles[0].count} uses)." if stats.top_titles else "As requested."
    )

    outlook = outlook.model_copy(
        update={"reason": (draft.outlook_reason.strip() if draft and draft.outlook_reason.strip() else _plain_signals(outlook.signals[:2]))}
    )

    return MarketBrief(
        role=request.role,
        location=request.location,
        country=request.country,
        currency=stats.currency,
        pay_period=period,
        window_days=stats.window_days,
        summary=(draft.summary.strip() if draft and draft.summary.strip() else fallback_summary(request, stats, outlook, facts)),
        insights=insights,
        recommendations=Recommendations(
            job_title=job_title,
            title_reason=title_reason,
            salary_band=salary_band(stats, period),
            lead_skills=lead_skills,
            advice=[a.strip() for a in (draft.advice if draft else []) if a.strip()][:3],
        ),
        hiring_outlook=outlook,
        evidence=facts,
        stats=stats,
        run_notes=run_notes,
    )


def render_markdown(brief: MarketBrief) -> str:
    country = ADZUNA_COUNTRIES.get(brief.country or "", ("unknown country", ""))[0]
    rec = brief.recommendations
    s = brief.stats
    lines = [
        f"# Talent market brief: {brief.role}, {brief.location}",
        "",
        f"*{country} · job ads from the last {brief.window_days} days · pay in {brief.currency} per {brief.pay_period} · "
        f"generated {brief.run_notes.generated_at[:10]} from {s.relevant_postings} relevant Adzuna postings*",
        "",
        "## Summary",
        "",
        brief.summary,
        "",
        f"## Hiring outlook: {brief.hiring_outlook.rating}",
        "",
        brief.hiring_outlook.reason,
        "",
        f"Signals (score {brief.hiring_outlook.score}): " + "; ".join(brief.hiring_outlook.signals) + ".",
        "",
        "## Insights",
        "",
        "| # | Finding | Confidence | Postings | Evidence |",
        "|---|---|---|---|---|",
    ]
    for i, ins in enumerate(brief.insights, 1):
        finding = ins.finding.replace("|", "/")
        lines.append(
            f"| {i} | {finding} | **{ins.confidence}**: {ins.confidence_reason} | {ins.postings_behind} | {', '.join(ins.evidence_ids)} |"
        )
    lines += [
        "",
        "## Recommendations",
        "",
        f"- **Job title:** {rec.job_title}. {rec.title_reason}",
        f"- **Salary band:** {rec.salary_band.display}. Basis: {rec.salary_band.basis}.",
        f"- **Lead the job description with:** {', '.join(rec.lead_skills) if rec.lead_skills else 'not enough skill data'}",
    ]
    lines += [f"- {tip}" for tip in rec.advice]

    lines += ["", "## Evidence", "", "Facts computed from the postings; every insight cites these ids.", ""]
    lines += [f"- **{f.id}** [{f.confidence}, {f.postings_behind} postings] {f.statement}" for f in brief.evidence]
    if s.top_skills:
        lines += ["", "| Skill | Postings | Share |", "|---|---|---|"]
        lines += [f"| {k.name} | {k.count} | {pct(k.count, s.skills_base)}% |" for k in s.top_skills]

    notes = brief.run_notes
    lines += ["", "## Run notes", ""]
    if notes.questions_asked:
        lines.append("**Questions asked**")
        per_round: Dict[int, int] = {}
        for qa in notes.questions_asked:
            per_round[qa.round] = per_round.get(qa.round, 0) + 1
            lines.append(f"- Q{qa.round}.{per_round[qa.round]}: {qa.question} → *{qa.answer}*")
    else:
        lines.append("**Questions asked:** none (the request was clear).")
    if notes.assumptions:
        lines += ["", "**Assumptions**"] + [f"- {a}" for a in notes.assumptions]
    if notes.preferences_used:
        lines += ["", "**Saved preferences**"] + [f"- {p}" for p in notes.preferences_used]
    if notes.search_plan:
        p = notes.search_plan
        lines += [
            "",
            f"**Search plan:** {', '.join(p.title_variants)} in {p.where}, last {p.max_days_old} days, "
            f"{'titles only' if p.title_only else 'titles and ad text'}, target {p.target_postings}.",
        ]
    if notes.searches:
        lines += ["", f"**Adzuna calls ({notes.adzuna_calls})**"] + [f"- {line}" for line in notes.searches]
    lines += [
        "",
        f"**Postings:** {notes.postings_fetched} unique fetched, {notes.postings_analysed} read by the model, "
        f"{notes.relevant_postings} relevant. Full list: `postings.csv`.",
    ]
    if notes.events:
        lines += ["", "**Events**"] + [f"- {e}" for e in notes.events]
    if notes.fact_check:
        lines += ["", "**Fact check**"] + [f"- {e}" for e in notes.fact_check]
    lines += [
        "",
        _run_cost_line(notes),
        "",
        f"*Model: {notes.model}. Confidence: High = 30+ postings (pay: 20+ employer pay bands with a tight spread); "
        "Medium = 10-29 (pay: 8+); Low = fewer. Skills are capped at Medium because ads are cut to 500 characters.*",
        "",
    ]
    return "\n".join(lines).replace("$", "\\$")


def _run_cost_line(notes: RunNotes) -> str:
    if notes.duration_seconds is None:
        return ""
    line = f"**Run:** {notes.duration_seconds:.0f} seconds (time spent waiting for answers included)"
    if notes.llm_calls:
        line += f", {notes.llm_calls} model calls, {notes.input_tokens:,} input and {notes.output_tokens:,} output tokens"
    return line + "."


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
