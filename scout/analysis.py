import re
import statistics
from collections import Counter
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .models import (
    CountShare,
    MarketStats,
    Posting,
    PostingAnalysis,
    PostingExtraction,
    SalaryStats,
    SearchCall,
)
from .postings import company_key, top_employers

HOURS_PER_YEAR = 2080
MAX_RANGE_RATIO = 10

ANNUAL_FLOOR = {
    "USD": 15_000, "GBP": 12_000, "EUR": 12_000, "INR": 100_000, "AUD": 20_000,
    "CAD": 20_000, "NZD": 20_000, "SGD": 15_000, "CHF": 30_000, "ZAR": 40_000,
    "BRL": 15_000, "MXN": 60_000, "PLN": 30_000,
}

_HOURLY_HINT = re.compile(r"per hour|/\s?hr\b|/\s?hour|\bhourly\b|\bw2\b|\bc2c\b|\b1099\b", re.IGNORECASE)


_SKILL_ALIASES = {
    "postgres": "postgresql",
    "postgre": "postgresql",
    "msexcel": "excel",
    "microsoftexcel": "excel",
    "advancedexcel": "excel",
    "mspowerbi": "powerbi",
    "microsoftpowerbi": "powerbi",
    "js": "javascript",
    "reactjs": "react",
    "node": "nodejs",
    "golang": "go",
    "k8s": "kubernetes",
    "amazonwebservices": "aws",
    "googlecloudplatform": "gcp",
    "googlecloud": "gcp",
    "microsoftazure": "azure",
    "sklearn": "scikitlearn",
    "mssql": "sqlserver",
    "microsoftsqlserver": "sqlserver",
}


def skill_key(name: str) -> str:
    key = re.sub(r"[^a-z0-9+#]", "", (name or "").lower())
    return _SKILL_ALIASES.get(key, key)


def clean_skills(skills: Iterable[str], limit: int = 25) -> List[str]:
    seen, cleaned = set(), []
    for raw in skills or []:
        name = " ".join(str(raw).split()).strip(" ,;:").rstrip(".")
        key = skill_key(name)
        if name and key and key not in seen and len(name) <= 60:
            seen.add(key)
            cleaned.append(name)
    return cleaned[:limit]


def _squeeze(text: str) -> str:
    return re.sub(r"[^a-z0-9+#]", "", (text or "").lower())


def skill_in_text(skill: str, text: str) -> bool:
    low, name = (text or "").lower(), _squeeze(skill)
    if not name:
        return False
    if len(name) <= 3:
        return bool(re.search(rf"(?<![a-z0-9+#]){re.escape(skill.strip().lower())}(?![a-z0-9+#])", low))
    squeezed = _squeeze(low)
    key = skill_key(skill)
    if name in squeezed or key in squeezed or any(alias in squeezed for alias, canon in _SKILL_ALIASES.items() if canon == key):
        return True
    words = [w for w in re.findall(r"[a-z0-9+#]+", skill.lower()) if len(w) > 2]
    return bool(words) and all(w in low for w in words)


def ground_skills(analyses: Sequence[PostingAnalysis], postings: Sequence[Posting]) -> Tuple[List[PostingAnalysis], int]:
    text = {p.id: f"{p.title} {p.description}" for p in postings}
    grounded, dropped = [], 0
    for a in analyses:
        kept = [s for s in a.skills if skill_in_text(s, text.get(a.posting_id, ""))]
        dropped += len(a.skills) - len(kept)
        grounded.append(a if len(kept) == len(a.skills) else a.model_copy(update={"skills": kept}))
    return grounded, dropped


def skill_display_names(analyses: Sequence[PostingAnalysis]) -> Dict[str, str]:
    spellings: Dict[str, Counter] = {}
    for a in analyses:
        for s in a.skills:
            spellings.setdefault(skill_key(s), Counter())[s] += 1
    return {key: names.most_common(1)[0][0] for key, names in spellings.items()}


def apply_skill_merge(display: Dict[str, str], groups: Iterable[Tuple[str, Sequence[str]]]) -> Dict[str, str]:
    merged = dict(display)
    taken = set()
    for canonical, variants in groups:
        canonical = " ".join(str(canonical).split())
        keys = [skill_key(v) for v in variants if skill_key(v) in display]
        keys = [k for k in dict.fromkeys(keys) if k not in taken]
        if not canonical or len(keys) < 2:
            continue
        for key in keys:
            merged[key] = canonical
            taken.add(key)
    return merged


def align_extractions(extracted: Sequence[PostingExtraction], batch: Sequence[Posting]) -> Tuple[List[PostingAnalysis], List[str]]:
    by_ref = {i + 1: p for i, p in enumerate(batch)}
    analyses: Dict[str, PostingAnalysis] = {}
    for item in extracted:
        posting = by_ref.get(item.ref)
        if posting is None or posting.id in analyses:
            continue
        analyses[posting.id] = PostingAnalysis(
            posting_id=posting.id,
            relevant=item.relevant,
            seniority=item.seniority,
            work_mode=item.work_mode,
            skills=clean_skills(item.skills),
        )
    missing = [p.id for p in batch if p.id not in analyses]
    return list(analyses.values()), missing


def annualise(value: float, currency: str, hourly_signal: bool = False) -> Tuple[Optional[float], str]:
    floor = ANNUAL_FLOOR.get(currency, 10_000)
    if value >= floor:
        return value, "annual"
    if hourly_signal and floor <= value * HOURS_PER_YEAR <= 20 * floor:
        return value * HOURS_PER_YEAR, "hourly"
    readings = [("monthly", 12, 20), ("hourly", HOURS_PER_YEAR, 12), ("thousands", 1_000, 20)]
    if currency == "INR":
        readings.append(("lakhs", 100_000, 100))
    for kind, factor, ceiling in readings:
        if floor <= value * factor <= ceiling * floor:
            return value * factor, kind
    return None, "unclear"


def annualise_range(low: Optional[float], high: Optional[float], currency: str, hourly_signal: bool = False) -> Tuple[Optional[float], str]:
    values = [v for v in (low, high) if v]
    if not values:
        return None, "unclear"
    top = max(values)
    if top > MAX_RANGE_RATIO * min(values):
        return None, "unclear"
    annual_top, kind = annualise(top, currency, hourly_signal)
    if annual_top is None:
        return None, "unclear"
    factor = annual_top / top
    return sum(v * factor for v in values) / len(values), kind


def looks_hourly(posting: Posting) -> bool:
    return posting.contract_type == "contract" or bool(_HOURLY_HINT.search(posting.description or ""))


def is_annualised_hourly(posting: Posting) -> bool:
    values = [v for v in (posting.salary_min, posting.salary_max) if v]
    if not values:
        return False
    multiples = all(abs(v / HOURS_PER_YEAR - round(v / HOURS_PER_YEAR)) < 1e-6 for v in values)
    return multiples and looks_hourly(posting)


def _quartiles(points: List[float]) -> Tuple[float, float, float]:
    if len(points) == 1:
        return points[0], points[0], points[0]
    q1, q2, q3 = statistics.quantiles(points, n=4, method="inclusive")
    return q1, q2, q3


UNRELIABLE_SHARE = 0.8
UNRELIABLE_MIN_POSTINGS = 5
UNRELIABLE_SPREAD = 4.0


def salary_stats(postings: Sequence[Posting], currency: str, predicted: bool) -> SalaryStats:
    points: List[float] = []
    ids: List[str] = []
    seen_bands = set()
    converted = unreadable = 0
    kinds = set()
    for p in postings:
        if not (p.salary_min or p.salary_max) or p.salary_is_predicted != predicted:
            continue
        if is_annualised_hourly(p):
            continue
        band = (company_key(p.company) or p.id, p.salary_min, p.salary_max)
        if band in seen_bands:
            continue
        seen_bands.add(band)
        point, kind = annualise_range(p.salary_min, p.salary_max, currency, looks_hourly(p))
        if point is None:
            unreadable += 1
            continue
        kinds.add(kind)
        converted += kind != "annual"
        points.append(point)
        ids.append(p.id)

    basis = "adzuna_estimate" if predicted else "employer_listed"
    if not points:
        return SalaryStats(basis=basis, currency=currency, unreadable=unreadable, units_unreliable=unreadable >= UNRELIABLE_MIN_POSTINGS)
    points.sort()
    p25, median, p75 = _quartiles(points)

    listed = len(points) + unreadable
    not_annual = converted + unreadable
    mixed = unreadable > 0 or len(kinds - {"annual"}) > 1
    guessed = listed >= UNRELIABLE_MIN_POSTINGS and not_annual / listed >= UNRELIABLE_SHARE and mixed
    scattered = len(points) >= UNRELIABLE_MIN_POSTINGS and p25 > 0 and p75 / p25 > UNRELIABLE_SPREAD
    if guessed or scattered:
        return SalaryStats(basis=basis, currency=currency, unreadable=listed, units_unreliable=True)

    return SalaryStats(
        basis=basis,
        currency=currency,
        sample_size=len(points),
        median=round(median),
        p25=round(p25),
        p75=round(p75),
        low=round(points[0]),
        high=round(points[-1]),
        converted_to_annual=converted,
        unreadable=unreadable,
        posting_ids=ids,
    )


_TITLE_NOISE = re.compile(r"\s*[\(\[].*?[\)\]]\s*|\s+[-|–]\s+.*$")


def _clean_title(title: str) -> str:
    return " ".join(_TITLE_NOISE.sub(" ", title).split()) or title


def ranked(counts: Counter, limit: Optional[int] = None) -> List[Tuple[str, int]]:
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:limit]


def _mix(values: Iterable[str], base_exclude: str = "unknown") -> List[CountShare]:
    counts = Counter(v for v in values if v != base_exclude)
    total = sum(counts.values())
    return [CountShare(name=k, count=n, share=n / total) for k, n in ranked(counts)] if total else []


def broadest_title_total(search_log: Sequence[SearchCall], lead_title: str = "") -> Optional[int]:
    ok = [c for c in search_log if not c.error and c.total_available is not None]
    lead = [c for c in ok if c.keywords.strip().lower() == lead_title.strip().lower()]
    if lead:
        latest = max(c.attempt for c in lead)
        return max(c.total_available for c in lead if c.attempt == latest)
    totals = [c.total_available for c in ok if c.title_only] or [c.total_available for c in ok]
    return max(totals) if totals else None


def compute_stats(
    postings: Sequence[Posting],
    analyses: Sequence[PostingAnalysis],
    skill_names: Dict[str, str],
    *,
    currency: str,
    window_days: int,
    search_log: Sequence[SearchCall] = (),
    now: Optional[datetime] = None,
    want_seniority: str = "any",
    want_work_mode: str = "any",
    lead_title: str = "",
) -> MarketStats:
    now = now or datetime.now(timezone.utc)
    by_id = {a.posting_id: a for a in analyses}

    def fits_request(a: PostingAnalysis) -> bool:
        level_ok = want_seniority == "any" or a.seniority in (want_seniority, "unknown")
        mode_ok = want_work_mode == "any" or a.work_mode in (want_work_mode, "unknown")
        return level_ok and mode_ok

    excluded = sum(1 for p in postings if p.id in by_id and by_id[p.id].relevant and not fits_request(by_id[p.id]))
    relevant = [p for p in postings if p.id not in by_id or (by_id[p.id].relevant and fits_request(by_id[p.id]))]
    analysed_relevant = [by_id[p.id] for p in relevant if p.id in by_id]

    ages = sorted((now - p.created).total_seconds() / 86400 for p in relevant if p.created)
    dates = sorted(p.created for p in relevant if p.created)

    has_pay = [p for p in relevant if p.salary_min or p.salary_max]
    listed = [p for p in has_pay if not p.salary_is_predicted]
    hourly = [p for p in has_pay if is_annualised_hourly(p)]

    skill_counts: Counter = Counter()
    for a in analysed_relevant:
        skill_counts.update({skill_names.get(skill_key(s), s) for s in a.skills})
    base = len(analysed_relevant)

    titles = Counter(_clean_title(p.title) for p in relevant)
    employers = {company_key(p.company) for p in relevant if p.company}

    return MarketStats(
        currency=currency,
        window_days=window_days,
        postings_fetched=len(postings),
        postings_analysed=sum(1 for p in postings if p.id in by_id),
        relevant_postings=len(relevant),
        skills_base=base,
        adzuna_total_matches=broadest_title_total(search_log, lead_title),
        dated_postings=len(ages),
        posted_last_7_days=sum(1 for a in ages if a <= 7),
        median_age_days=round(statistics.median(ages), 1) if ages else None,
        newest=dates[-1].date().isoformat() if dates else None,
        oldest=dates[0].date().isoformat() if dates else None,
        distinct_employers=len(employers),
        top_employers=[
            CountShare(name=e["employer"], count=e["postings"], share=e["postings"] / len(relevant))
            for e in top_employers(relevant, 5)
        ],
        pay_disclosed=len(listed),
        pay_estimated_only=len(has_pay) - len(listed),
        pay_missing=len(relevant) - len(has_pay),
        salary_listed=salary_stats(relevant, currency, predicted=False),
        salary_estimated=salary_stats(relevant, currency, predicted=True),
        hourly_contract_rates=len(hourly),
        excluded_by_request=excluded,
        top_skills=[CountShare(name=k, count=n, share=n / base) for k, n in ranked(skill_counts, 15)] if base else [],
        seniority_mix=_mix(a.seniority for a in analysed_relevant),
        work_mode_mix=_mix(a.work_mode for a in analysed_relevant),
        top_titles=[CountShare(name=k, count=n, share=n / len(relevant)) for k, n in ranked(titles, 5)] if relevant else [],
    )
