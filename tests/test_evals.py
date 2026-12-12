import asyncio
import json
import re

import httpx
import pytest

pytest.importorskip("ragas")

from evals.checks import relevant_postings, run_checks, skill_grounding
from evals.driver import run_agent
from evals.metrics import faithfulness_inputs, plan_adherence
from evals.replay import ReplayAdzuna
from evals.report import aggregate, failed_gates, render
from scout.adzuna import AdzunaClient
from scout.config import Settings
from scout.models import BatchExtraction, IntakeAssessment, PostingExtraction, SearchPlan

from .fakes import FakeAdzuna, FakeLLM, clear_intake, fresh_jobs, make_app, plan, unclear_intake

SETTINGS = Settings()


def finished_run():
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()]}, queries=[("Data Analyst", "Bangalore")])
    app = make_app(llm, FakeAdzuna(fresh_jobs(40, salary=1_000_000)))
    return run_agent(app, "Data Analyst, Bangalore")


def ad_refs(messages):
    return [int(r) for r in re.findall(r"^\[ref (\d+)\]", messages[-1].content, flags=re.MULTILINE)]


def failed(checks):
    return [c.name for c in checks if not c.passed]


def test_a_clean_run_passes_every_exact_check():
    run = finished_run()

    assert run.error is None and run.route == "search" and run.pauses == 0
    assert failed(run_checks(run.state, SETTINGS)) == []


def test_a_number_that_is_not_in_the_evidence_is_caught():
    run = finished_run()
    brief = run.state["brief"]
    run.state["brief"] = brief.model_copy(update={"summary": "There are 987 postings and pay is $123k."})

    assert failed(run_checks(run.state, SETTINGS)) == ["every number in the prose is in the evidence"]


def test_a_statistic_that_disagrees_with_the_postings_is_caught():
    run = finished_run()
    brief = run.state["brief"]
    wrong = brief.stats.model_copy(update={"relevant_postings": brief.stats.relevant_postings + 5})
    run.state["brief"] = brief.model_copy(update={"stats": wrong})

    assert "headline numbers match a recount from the postings" in failed(run_checks(run.state, SETTINGS))


def test_a_finding_that_cites_an_unknown_fact_is_caught():
    run = finished_run()
    brief = run.state["brief"]
    insight = brief.insights[0].model_copy(update={"evidence_ids": ["F99"]})
    run.state["brief"] = brief.model_copy(update={"insights": [insight]})

    assert "every finding cites known evidence" in failed(run_checks(run.state, SETTINGS))


def test_an_outlook_that_breaks_the_scoring_rule_is_caught():
    run = finished_run()
    brief = run.state["brief"]
    outlook = brief.hiring_outlook.model_copy(update={"rating": "Favourable", "score": 5})
    run.state["brief"] = brief.model_copy(update={"hiring_outlook": outlook})

    assert "outlook follows the scoring rule" in failed(run_checks(run.state, SETTINGS))


def test_a_run_without_a_brief_fails_instead_of_crashing_the_checks():
    assert failed(run_checks({}, SETTINGS)) == ["the run produced a brief"]


def test_irrelevant_postings_are_left_out_of_the_recount():
    def half_relevant(messages):
        return BatchExtraction(ads=[PostingExtraction(ref=r, relevant=r % 2 == 0, skills=["SQL"]) for r in ad_refs(messages)])

    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BatchExtraction: [half_relevant]}, queries=[("Data Analyst", "Bangalore")])
    run = run_agent(make_app(llm, FakeAdzuna(fresh_jobs(40)), min_postings=10, max_broaden_retries=0), "Data Analyst, Bangalore")

    assert len(relevant_postings(run.state)) == run.state["brief"].stats.relevant_postings < 40
    assert failed(run_checks(run.state, Settings(min_postings=10, max_broaden_retries=0))) == []


def test_skill_grounding_is_complete_because_the_agent_drops_skills_an_ad_does_not_name():
    def invents_a_skill(messages):
        return BatchExtraction(ads=[PostingExtraction(ref=r, relevant=True, skills=["SQL", "Tableau"]) for r in ad_refs(messages)])

    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BatchExtraction: [invents_a_skill]}, queries=[("Data Analyst", "Bangalore")])
    run = run_agent(make_app(llm, FakeAdzuna(fresh_jobs(30))), "Data Analyst, Bangalore")

    assert skill_grounding(run.state) == (30, 30, [])


def test_skill_grounding_reports_a_skill_that_slipped_past_the_agent():
    run = finished_run()
    first = run.state["analyses"][0]
    run.state["analyses"] = [first.model_copy(update={"skills": ["SQL", "Tableau"]})] + list(run.state["analyses"][1:])

    grounded, kept, not_found = skill_grounding(run.state)

    assert kept - grounded == 1 and not_found == [f"Tableau (posting {first.posting_id})"]


def test_the_driver_answers_the_pause_and_records_the_questions():
    llm = FakeLLM(
        {IntakeAssessment: [unclear_intake(), clear_intake("Software Engineer", "Austin", "us")], SearchPlan: [plan(["Software Engineer"], "Austin")]},
        queries=[("Software Engineer", "Austin")],
    )
    run = run_agent(make_app(llm, FakeAdzuna(fresh_jobs(35))), "Engineer, Texas", user_reply="Software, in Austin")

    assert run.route == "ask" and run.pauses == 1
    assert run.questions == ["Which kind of engineer?", "All of Texas or one city?"]
    assert [qa.answer for qa in run.state["qa_log"]] == ["Software, in Austin"] * 2
    assert run.state["brief"].role == "Software Engineer"


def test_first_decision_only_stops_before_any_search():
    adzuna = FakeAdzuna(fresh_jobs(40))
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()]}, queries=[("Data Analyst", "Bangalore")])

    run = run_agent(make_app(llm, adzuna), "Data Analyst, Bangalore", first_decision_only=True)

    assert run.route == "search" and adzuna.requests == [] and "brief" not in run.state


def test_first_decision_only_reports_a_pause_without_answering_it():
    llm = FakeLLM({IntakeAssessment: [unclear_intake()]})

    run = run_agent(make_app(llm, FakeAdzuna(fresh_jobs(40))), "Engineer, Texas", first_decision_only=True)

    assert run.route == "ask" and len(run.questions) == 2 and llm.calls["IntakeAssessment"] == 1


def test_replay_serves_saved_pages_and_returns_nothing_for_unsaved_searches(tmp_path):
    saved = {
        "path": "in/search/1",
        "params": {"results_per_page": 50, "max_days_old": 30, "title_only": "Data Analyst", "where": "Bangalore"},
        "response": {"count": 64, "results": [{"id": "1", "title": "Data Analyst", "redirect_url": "https://x/1", "description": "SQL"}]},
    }
    (tmp_path / "a.json").write_text(json.dumps(saved), encoding="utf-8")
    (tmp_path / "broken.json").write_text("not json", encoding="utf-8")
    replay = ReplayAdzuna(tmp_path)
    client = AdzunaClient("replay", "replay", cache_dir=None, transport=replay.transport(), sleep=lambda _: None)

    hit = client.search("in", "data  analyst", "bangalore")
    miss = client.search("in", "Marine Biologist", "Bangalore")

    assert len(hit.postings) == 1 and hit.total_available == 64
    assert miss.postings == [] and miss.total_available == 0
    assert len(replay.hits) == 1 and len(replay.misses) == 1


def test_replay_with_no_saved_data_still_answers(tmp_path):
    replay = ReplayAdzuna(tmp_path / "missing")
    response = httpx.Client(transport=replay.transport()).get("https://api.adzuna.com/v1/api/jobs/gb/search/1", params={"what": "nurse"})

    assert response.json() == {"count": 0, "results": []}


def test_faithfulness_inputs_grade_the_findings_against_the_evidence_and_leave_advice_out():
    brief = finished_run().state["brief"]

    question, response, contexts = faithfulness_inputs(brief)

    assert brief.role in question and brief.summary in response and brief.insights[0].finding in response
    assert all(tip not in response for tip in brief.recommendations.advice)
    assert all(any(fact.statement in context for context in contexts) for fact in brief.evidence)


def test_plan_adherence_is_perfect_when_the_searches_match_the_plan_and_drops_when_they_do_not():
    on_plan = finished_run()
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()]}, queries=[("Data Analyst", "Bangalore"), ("Chef", "Bangalore")])
    off_plan = run_agent(make_app(llm, FakeAdzuna(fresh_jobs(40))), "Data Analyst, Bangalore")

    good, _ = asyncio.run(plan_adherence(on_plan.state))
    worse, _ = asyncio.run(plan_adherence(off_plan.state))

    assert good == 1.0 and 0 < worse < 1.0
    assert asyncio.run(plan_adherence({}))[0] is None


def _intake_row(**changes):
    row = {
        "id": "x", "request": "Engineer, Texas", "expected_route": "ask", "actual_route": "ask", "route_ok": True,
        "expected_country": "us", "actual_country": "us", "country_ok": True, "questions": ["Which kind?"],
        "question_count_ok": True, "question_quality": "pass", "question_quality_reason": "", "judge_error": "", "error": None,
    }
    return {**row, **changes}


def _e2e_row(**changes):
    row = {
        "id": "s", "request": "Data Analyst, Bangalore", "completed": True, "pauses": 0, "pause_ok": True, "data_ok": True,
        "relevant_postings": 52, "outlook": "Competitive", "findings_in_brief": 5, "removed_by_fact_check": [], "checks": [{"name": "c", "passed": True, "detail": ""}],
        "checks_passed": 1, "checks_total": 1, "faithfulness": 0.9, "unsupported_statements": [], "judge_error": "",
        "plan_adherence_f1": 1.0, "skills_grounded": 10, "skills_extracted": 10, "skills_not_in_ad": [],
        "llm_calls": 10, "seconds": 20.0, "error": None,
    }
    return {**row, **changes}


def test_scores_ignore_cases_a_metric_does_not_apply_to():
    scores = aggregate(
        [_intake_row(), _intake_row(route_ok=False, question_quality=None, country_ok=None)],
        [_e2e_row(skills_grounded=9), _e2e_row(faithfulness=None, plan_adherence_f1=None, skills_grounded=0, skills_extracted=0)],
    )

    assert scores["intake.route_accuracy"] == 0.5
    assert scores["intake.country_accuracy"] == 1.0 and scores["intake.question_quality"] == 1.0
    assert scores["e2e.faithfulness"] == 0.9 and scores["e2e.skill_grounding"] == 0.9


def test_a_score_below_its_gate_fails_and_is_named_in_the_report():
    bad = _e2e_row(checks=[{"name": "every number in the prose is in the evidence", "passed": False, "detail": "summary: 987"}], checks_passed=0)
    scores = aggregate([_intake_row()], [bad])
    meta = {"generated_at": "now", "agent_model": "a", "judge_model": "j", "judged": True, "ragas_version": "0"}

    report = render(scores, [_intake_row()], [bad], meta, baseline={"e2e.faithfulness": 0.8})

    assert failed_gates(scores) == ["e2e.exact_checks_passed"]
    assert "FAILED: 1 gate(s)" in report and "summary: 987" in report and "0.80 (+0.10)" in report
    assert failed_gates(aggregate([_intake_row()], [_e2e_row()])) == []
