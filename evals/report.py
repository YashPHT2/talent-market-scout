import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

EVALS_DIR = Path(__file__).resolve().parent
REPORT_PATH = EVALS_DIR / "REPORT.md"
LIVE_REPORT_PATH = EVALS_DIR / "LIVE_REPORT.md"
BASELINE_PATH = EVALS_DIR / "baseline.json"

THRESHOLDS: Dict[str, float] = {
    "intake.route_accuracy": 0.90,
    "intake.country_accuracy": 0.90,
    "intake.question_count_ok": 1.00,
    "intake.question_quality": 0.80,
    "e2e.completed": 1.00,
    "e2e.expectations_met": 1.00,
    "e2e.exact_checks_passed": 1.00,
    "e2e.faithfulness": 0.80,
    "e2e.plan_adherence_f1": 0.80,
    "e2e.skill_grounding": 0.99,
}

LABELS: Dict[str, str] = {
    "intake.route_accuracy": "Asks or searches as expected",
    "intake.country_accuracy": "Country identified correctly",
    "intake.question_count_ok": "Asks 1 to 3 questions when it asks",
    "intake.question_quality": "Questions resolve the ambiguity (Ragas, judged)",
    "e2e.completed": "Run finished with a brief",
    "e2e.expectations_met": "Paused and found data as expected",
    "e2e.exact_checks_passed": "Exact checks passed",
    "e2e.faithfulness": "Faithfulness of the prose (Ragas, judged)",
    "e2e.plan_adherence_f1": "Searches follow the plan (Ragas ToolCallF1)",
    "e2e.skill_grounding": "Skills in the brief are named in their ad",
}


def _rate(values: List[Any]) -> Optional[float]:
    scored = [float(v) for v in values if v is not None]
    return sum(scored) / len(scored) if scored else None


def aggregate(intake: List[Dict[str, Any]], e2e: List[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    scores: Dict[str, Optional[float]] = {}
    if intake:
        scores["intake.route_accuracy"] = _rate([r["route_ok"] for r in intake])
        scores["intake.country_accuracy"] = _rate([r["country_ok"] for r in intake])
        scores["intake.question_count_ok"] = _rate([r["question_count_ok"] for r in intake])
        scores["intake.question_quality"] = _rate(
            [None if r["question_quality"] is None else r["question_quality"] == "pass" for r in intake]
        )
    if e2e:
        scores["e2e.completed"] = _rate([r["completed"] for r in e2e])
        scores["e2e.expectations_met"] = _rate([r["pause_ok"] and r["data_ok"] for r in e2e])
        passed, total = sum(r["checks_passed"] for r in e2e), sum(r["checks_total"] for r in e2e)
        scores["e2e.exact_checks_passed"] = passed / total if total else None
        scores["e2e.faithfulness"] = _rate([r["faithfulness"] for r in e2e])
        scores["e2e.plan_adherence_f1"] = _rate([r["plan_adherence_f1"] for r in e2e])
        grounded, extracted = sum(r["skills_grounded"] for r in e2e), sum(r["skills_extracted"] for r in e2e)
        scores["e2e.skill_grounding"] = grounded / extracted if extracted else None
    return scores


def failed_gates(scores: Dict[str, Optional[float]]) -> List[str]:
    return [name for name, score in scores.items() if score is not None and score < THRESHOLDS.get(name, 0.0) - 1e-9]


def load_baseline() -> Dict[str, float]:
    try:
        return json.loads(BASELINE_PATH.read_text(encoding="utf-8")).get("scores", {})
    except (OSError, ValueError):
        return {}


def save_baseline(scores: Dict[str, Optional[float]], meta: Dict[str, Any]) -> None:
    kept = {name: round(score, 4) for name, score in scores.items() if score is not None}
    BASELINE_PATH.write_text(json.dumps({"meta": meta, "scores": kept}, indent=2) + "\n", encoding="utf-8")


def _cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _score(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def render(
    scores: Dict[str, Optional[float]],
    intake: List[Dict[str, Any]],
    e2e: List[Dict[str, Any]],
    meta: Dict[str, Any],
    baseline: Dict[str, float],
) -> str:
    failed = set(failed_gates(scores))
    lines = [
        "# Evaluation report",
        "",
        f"Generated {meta['generated_at']} by `python -m evals`.",
        "",
        f"- **Agent model:** {meta['agent_model']}",
        f"- **Judge model:** {meta['judge_model']}" + ("" if meta["judged"] else " (not used: run with `--no-judge`)"),
        f"- **Ragas version:** {meta['ragas_version']}",
        f"- **Adzuna calls made:** {meta.get('adzuna_note', '0 (saved responses were replayed)')}",
        f"- **Result:** {'FAILED: ' + str(len(failed)) + ' gate(s) below threshold' if failed else 'all gates passed'}",
        "",
        "## Scores",
        "",
        "| Metric | Score | Gate | Status | Baseline |",
        "|---|---|---|---|---|",
    ]
    for name, score in scores.items():
        status = "n/a" if score is None else "FAIL" if name in failed else "pass"
        before = baseline.get(name)
        change = "" if before is None or score is None else f"{before:.2f} ({score - before:+.2f})"
        lines.append(f"| {LABELS.get(name, name)} | {_score(score)} | {THRESHOLDS.get(name, 0):.2f} | {status} | {change} |")

    if intake:
        lines += [
            "",
            f"## Intake: ask or search ({len(intake)} requests)",
            "",
            "| Request | Expected | Got | Country | Questions asked | Question quality |",
            "|---|---|---|---|---|---|",
        ]
        for r in sorted(intake, key=lambda r: r["id"]):
            got = r["actual_route"] + ("" if r["route_ok"] else " (WRONG)")
            country = (r["actual_country"] or "none") + ("" if r["country_ok"] in (True, None) else f" (expected {r['expected_country']})")
            lines.append(
                f"| {_cell(r['request'])} | {r['expected_route']} | {got} | {country} | "
                f"{_cell('; '.join(r['questions']) or 'none')} | {r['question_quality'] or 'n/a'} |"
            )

    if e2e:
        lines += [
            "",
            f"## Full runs ({len(e2e)} scenarios)",
            "",
            "| Scenario | Request | Fetched | Relevant | Broadened | Outlook | Exact checks | Faithfulness | Plan F1 | Skills grounded | Seconds |",
            "|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in sorted(e2e, key=lambda r: r["id"]):
            grounding = f"{r['skills_grounded']}/{r['skills_extracted']}" if r["skills_extracted"] else "n/a"
            lines.append(
                f"| {r['id']} | {_cell(r['request'])} | {r.get('postings_fetched', '')} | {r['relevant_postings']} | {r.get('broaden_retries', 0)} | "
                f"{r['outlook'] or 'none'} | {r['checks_passed']}/{r['checks_total']} | "
                f"{_score(r['faithfulness'])} | {_score(r['plan_adherence_f1'])} | {grounding} | {r['seconds']} |"
            )

    problems = []
    for r in intake + e2e:
        if r.get("error"):
            problems.append(f"- **{r['id']}** crashed: {_cell(r['error'])}")
        if r.get("judge_error"):
            problems.append(f"- **{r['id']}** was not judged: {_cell(r['judge_error'])}")
    for r in intake:
        if r["question_quality"] == "fail":
            problems.append(f"- **{r['id']}** question quality: {_cell(r['question_quality_reason'])}")
    for r in e2e:
        if not r["pause_ok"]:
            problems.append(f"- **{r['id']}**: paused {r['pauses']} time(s), which is not what the scenario expects")
        if not r["data_ok"]:
            problems.append(f"- **{r['id']}**: found {r['relevant_postings']} relevant postings, which is not what the scenario expects")
        for check in r["checks"]:
            if not check["passed"]:
                problems.append(f"- **{r['id']}** failed \"{check['name']}\": {_cell(check['detail'])}")
        for removed in r.get("removed_by_fact_check", []):
            problems.append(f"- **{r['id']}** the agent cut its own text ({r['findings_in_brief']} findings kept): {_cell(removed)}")
        if r.get("skills_not_in_ad"):
            problems.append(f"- **{r['id']}** skills not found word for word in their ad: {_cell(', '.join(r['skills_not_in_ad']))}")
        for statement in r["unsupported_statements"]:
            problems.append(f"- **{r['id']}** unsupported statement: {_cell(statement)}")
    lines += ["", "## Findings", ""] + (problems or ["No failures."])
    return "\n".join(lines) + "\n"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
