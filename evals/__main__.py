import argparse
import asyncio
import logging
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional

import ragas
from ragas import Dataset, experiment
from ragas.backends.local_jsonl import LocalJSONLBackend

from scout.config import Settings
from scout.graph import build_graph, default_deps

from . import metrics
from .checks import run_checks, skill_grounding
from .driver import run_agent
from .replay import replay_deps
from .report import EVALS_DIR, LIVE_REPORT_PATH, REPORT_PATH, aggregate, failed_gates, load_baseline, now_iso, render, save_baseline

CONCURRENT_RUNS = 3
CONCURRENT_LIVE_RUNS = 2


def build_experiments(settings: Settings, judge: Optional[Any]):
    slots = asyncio.Semaphore(CONCURRENT_RUNS)
    live_slots = asyncio.Semaphore(CONCURRENT_LIVE_RUNS)

    async def agent_run(
        request: str, user_reply: str = "", first_decision_only: bool = False, plan_feedback: Optional[str] = None, live: bool = False
    ):
        deps, replay = (default_deps(settings), None) if live else replay_deps(settings)
        app = build_graph(deps)
        async with live_slots if live else slots:
            run = await asyncio.to_thread(run_agent, app, request, user_reply, first_decision_only, plan_feedback)
        return run, replay

    @experiment()
    async def intake_experiment(row: Dict[str, Any]) -> Dict[str, Any]:
        run, _ = await agent_run(row["request"], first_decision_only=True)
        request = run.state.get("request")
        country = getattr(request, "country", None)
        asked = run.route == "ask"
        quality, reason, judge_error = None, "", ""
        if judge is not None and asked and row["expected_route"] == "ask":
            try:
                quality, reason = await metrics.question_quality(judge, row["request"], row["ambiguity"], run.questions)
            except Exception as exc:
                judge_error = f"question judge failed: {type(exc).__name__}: {exc}"
        return {
            "id": row["id"],
            "request": row["request"],
            "expected_route": row["expected_route"],
            "actual_route": run.route,
            "route_ok": run.route == row["expected_route"],
            "expected_country": row["expected_country"],
            "actual_country": country,
            "country_ok": None if row["expected_country"] is None else country == row["expected_country"],
            "questions": run.questions,
            "question_count_ok": (1 <= len(run.questions) <= 3) if asked else None,
            "question_quality": quality,
            "question_quality_reason": reason,
            "judge_error": judge_error,
            "error": run.error,
        }

    async def full_run(row: Dict[str, Any], live: bool) -> Dict[str, Any]:
        run, replay = await agent_run(row["request"], row["user_reply"], plan_feedback=row.get("plan_feedback"), live=live)
        state, brief = run.state, run.state.get("brief")
        checks = run_checks(state, settings)
        grounded, extracted, not_found = skill_grounding(state)
        relevant = brief.stats.relevant_postings if brief else 0

        faith, unsupported, judge_error, plan_f1 = None, [], "", None
        if brief is not None:
            plan_f1, _ = await metrics.plan_adherence(state)
            if judge is not None:
                try:
                    faith, unsupported = await metrics.faithfulness(judge, brief)
                except Exception as exc:
                    judge_error = f"faithfulness judge failed: {type(exc).__name__}: {exc}"
        return {
            "id": row["id"],
            "request": row["request"],
            "completed": brief is not None and run.error is None,
            "pauses": run.pauses,
            "pause_ok": row["expect_pause"] is None or (run.pauses > 0) == row["expect_pause"],
            "data_ok": row["expect_data"] is None or (relevant > 0) == row["expect_data"],
            "relevant_postings": relevant,
            "outlook": brief.hiring_outlook.rating if brief else None,
            "findings_in_brief": len(brief.insights) if brief else 0,
            "removed_by_fact_check": list(brief.run_notes.fact_check) if brief else [],
            "checks": [c.as_dict() for c in checks],
            "checks_passed": sum(c.passed for c in checks),
            "checks_total": len(checks),
            "faithfulness": faith,
            "unsupported_statements": unsupported,
            "judge_error": judge_error,
            "plan_adherence_f1": plan_f1,
            "skills_grounded": grounded,
            "skills_extracted": extracted,
            "skills_not_in_ad": not_found[:15],
            "replayed_searches": len(replay.hits) if replay else 0,
            "empty_searches": len(replay.misses) if replay else 0,
            "country": brief.country if brief else None,
            "resolved": f"{getattr(state.get('request'), 'role', None)} | {getattr(state.get('request'), 'location', None)}",
            "blocked": state.get("search_blocked"),
            "assumptions": list(brief.run_notes.assumptions) if brief else [],
            "postings_fetched": len(state.get("postings", [])),
            "broaden_retries": state.get("attempt", 0),
            "search_log": [
                f"{c.keywords} | {c.location} | p{c.page} | {'cache' if c.from_cache else 'live'} | {c.error or f'{c.returned} ads'}"
                for c in state.get("search_log", [])
            ],
            "adzuna_calls": sum(1 for c in state.get("search_log", []) if not c.from_cache),
            "salary_band": brief.recommendations.salary_band.display if brief else None,
            "events": list(brief.run_notes.events) if brief else [],
            "questions": run.questions,
            "llm_calls": run.llm_calls,
            "input_tokens": run.input_tokens,
            "output_tokens": run.output_tokens,
            "seconds": run.seconds,
            "error": run.error,
        }

    @experiment()
    async def e2e_experiment(row: Dict[str, Any]) -> Dict[str, Any]:
        return await full_run(row, live=False)

    @experiment()
    async def live_experiment(row: Dict[str, Any]) -> Dict[str, Any]:
        return await full_run(row, live=True)

    return intake_experiment, e2e_experiment, live_experiment


async def run_suite(exp: Any, name: str, stamp: str, limit: Optional[int]) -> List[Dict[str, Any]]:
    store = LocalJSONLBackend(root_dir=str(EVALS_DIR))
    dataset = Dataset.load(name=name, backend=store)
    if limit:
        dataset = Dataset(name=name, backend="inmemory", data=list(dataset)[:limit])
    result = await exp.arun(dataset, name=f"{stamp}-{name}", backend=store)
    rows = [dict(row) for row in result]
    if len(rows) != len(dataset):
        raise RuntimeError(f"{name}: {len(dataset) - len(rows)} case(s) produced no result.")
    return rows


async def main_async(args: argparse.Namespace) -> int:
    settings = Settings.from_env(require_keys=False)
    if not settings.openrouter_api_key:
        print("Setup problem: OPENROUTER_API_KEY is missing. Copy .env.example to .env and fill it in.", file=sys.stderr)
        return 2

    judge = None if args.no_judge else metrics.make_judge(settings)
    intake_experiment, e2e_experiment, live_experiment = build_experiments(settings, judge)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    intake: List[Dict[str, Any]] = []
    e2e: List[Dict[str, Any]] = []
    if args.suite in ("intake", "all"):
        intake = await run_suite(intake_experiment, "intake", stamp, args.limit)
    if args.suite in ("e2e", "all"):
        e2e = await run_suite(e2e_experiment, "scenarios", stamp, args.limit)

    if args.suite in ("live", "stress"):
        if not (settings.adzuna_app_id and settings.adzuna_app_key):
            print("Setup problem: the live suite needs ADZUNA_APP_ID and ADZUNA_APP_KEY.", file=sys.stderr)
            return 2
        e2e = await run_suite(live_experiment, args.suite, stamp, args.limit)

    scores = aggregate(intake, e2e)
    calls = sum(r.get("adzuna_calls", 0) for r in e2e)
    meta = {
        "adzuna_note": f"{calls} ({args.suite} suite)" if args.suite in ("live", "stress") else "0 (saved responses were replayed)",
        "generated_at": now_iso(),
        "agent_model": settings.model,
        "judge_model": metrics.judge_model_name(settings),
        "judged": judge is not None,
        "ragas_version": ragas.__version__,
    }
    full_run = args.suite == "all" and not args.limit and judge is not None
    report = render(scores, intake, e2e, meta, load_baseline())
    if full_run:
        REPORT_PATH.write_text(report, encoding="utf-8")
    if args.suite == "live" and not args.limit:
        LIVE_REPORT_PATH.write_text(report, encoding="utf-8")
    print("\n" + report)

    if args.save_baseline:
        if not full_run:
            print("Baseline not saved: it needs a full run (all suites, no --limit, with the judge).", file=sys.stderr)
            return 2
        save_baseline(scores, meta)
        print("Saved these scores as the new baseline.")

    failed = failed_gates(scores)
    if failed:
        print(f"FAILED {len(failed)} quality gate(s): {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="python -m evals", description="Evaluate the Talent Market Scout agent")
    parser.add_argument(
        "--suite",
        choices=("intake", "e2e", "all", "live", "stress"),
        default="all",
        help="Which suite to run (default: all). 'live' calls Adzuna for real and is never part of 'all'.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N cases of each suite (for a quick check).")
    parser.add_argument("--no-judge", action="store_true", help="Skip the judged Ragas metrics; run exact checks only.")
    parser.add_argument("--save-baseline", action="store_true", help="Save this run's scores as the baseline to compare against.")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
