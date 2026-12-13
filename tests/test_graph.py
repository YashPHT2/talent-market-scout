import logging

import httpx
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from scout.models import (
    BatchExtraction,
    BriefDraft,
    BroadenedPlan,
    ClarifyingQuestion,
    DraftInsight,
    HiringRequest,
    IntakeAssessment,
    SearchPlan,
)
from scout.state import ScoutContext

from .fakes import (
    FakeAdzuna,
    FakeLLM,
    broadened,
    clear_intake,
    fresh_jobs,
    job,
    make_app,
    plan,
    read_every_ad,
    run_config,
    simple_draft,
    unclear_intake,
)


def test_clear_request_goes_straight_through_to_a_brief():
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()]}, queries=[("Data Analyst", "Bangalore")])
    adzuna = FakeAdzuna(fresh_jobs(40))

    result = make_app(llm, adzuna).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())

    assert "__interrupt__" not in result
    assert result.get("clarify_rounds", 0) == 0
    assert result["coverage"] == "enough"
    brief = result["brief"]
    assert brief.stats.postings_fetched == 40 and brief.stats.relevant_postings == 40
    assert brief.run_notes.questions_asked == []
    assert brief.insights and all(i.evidence_ids for i in brief.insights)
    assert "/in/search/1" in str(adzuna.requests[0].url)


def test_ambiguous_request_pauses_and_resumes_on_the_same_thread():
    llm = FakeLLM(
        {
            IntakeAssessment: [unclear_intake(), clear_intake("Software Engineer", "Austin", "us")],
            SearchPlan: [plan(["Software Engineer"], "Austin")],
        },
        queries=[("Software Engineer", "Austin")],
    )
    app = make_app(llm, FakeAdzuna(fresh_jobs(35)))
    config = run_config()

    paused = app.invoke({"raw_request": "Engineer, Texas"}, config)
    pause = paused["__interrupt__"][0].value
    assert pause["kind"] == "clarification"
    assert [q["question"] for q in pause["questions"]] == ["Which kind of engineer?", "All of Texas or one city?"]
    assert app.get_state(config).next == ("clarify",)
    assert llm.calls["SearchPlan"] == 0

    final = app.invoke(Command(resume={"answers": ["Software engineer", "Austin"]}), config)

    assert "__interrupt__" not in final
    assert final["clarify_rounds"] == 1
    assert [qa.answer for qa in final["qa_log"]] == ["Software engineer", "Austin"]
    assert final["request"].location == "Austin"
    second_intake_prompt = llm.prompts["IntakeAssessment"][1][-1].content
    assert "Software engineer" in second_intake_prompt and "Austin" in second_intake_prompt
    assert [qa.answer for qa in final["brief"].run_notes.questions_asked] == ["Software engineer", "Austin"]
    assert final["brief"].currency == "USD"


def test_a_question_already_answered_is_not_asked_again():
    llm = FakeLLM({IntakeAssessment: [unclear_intake()], SearchPlan: [plan(["Engineer"], "Texas")]}, queries=[("Engineer", "Texas")])
    app = make_app(llm, FakeAdzuna(fresh_jobs(40)))
    config = run_config()

    app.invoke({"raw_request": "Engineer, Texas"}, config)
    final = app.invoke(Command(resume="not sure"), config)

    assert "__interrupt__" not in final
    assert final["clarify_rounds"] == 1 and llm.calls["IntakeAssessment"] == 2
    assert "Nothing new to ask, so the request was taken as the user wrote it." in final["brief"].run_notes.assumptions
    assert final["brief"].stats.relevant_postings == 40


def test_a_new_question_in_a_later_round_is_still_asked_until_the_round_limit():
    second = unclear_intake()
    second.questions = [ClarifyingQuestion(question="Permanent or contract?", why="Different ads", options=["Permanent", "Contract"])]
    third = unclear_intake()
    third.questions = [ClarifyingQuestion(question="Should travel be required?", why="Different ads", options=[])]
    llm = FakeLLM({IntakeAssessment: [unclear_intake(), second, third], SearchPlan: [plan(["Engineer"], "Texas")]}, queries=[("Engineer", "Texas")])
    app = make_app(llm, FakeAdzuna(fresh_jobs(40)), max_clarify_rounds=2)
    config = run_config()

    app.invoke({"raw_request": "Engineer, Texas"}, config)
    again = app.invoke(Command(resume="not sure"), config)
    assert again["__interrupt__"][0].value["round"] == 2
    assert [q["question"] for q in again["__interrupt__"][0].value["questions"]] == ["Permanent or contract?"]

    final = app.invoke(Command(resume={"answers": []}), config)

    assert "__interrupt__" not in final and final["clarify_rounds"] == 2
    assert "final round" in llm.prompts["IntakeAssessment"][2][-1].content
    assert any("Still ambiguous" in note for note in final["notes"])
    assert final["qa_log"][-1].answer == "(no answer)"


def test_a_request_with_no_real_role_is_asked_again_and_then_stopped():
    no_role = IntakeAssessment(request=HiringRequest(role="Unknown", location="Zurich", country="ch"), is_clear=True, role_given=False)
    llm = FakeLLM({IntakeAssessment: [no_role], SearchPlan: [plan()]}, queries=[("Unknown", "Zurich")])
    adzuna = FakeAdzuna(fresh_jobs(40))
    app = make_app(llm, adzuna, max_clarify_rounds=2)
    config = run_config()

    first = app.invoke({"raw_request": "Quantum Blockchain Ninja, Zurich"}, config)
    assert first["__interrupt__"][0].value["questions"][0]["question"] == "Which job role should I research?"
    second = app.invoke(Command(resume={"answers": ["ninja"]}), config)
    assert second["__interrupt__"][0].value["round"] == 2
    final = app.invoke(Command(resume={"answers": [""]}), config)

    assert final["search_blocked"] == "No job role was given. Name the role to research."
    assert final["brief"].hiring_outlook.rating == "Insufficient data" and adzuna.requests == []


def test_unsupported_location_is_blocked_after_asking_and_still_gets_a_brief():
    llm = FakeLLM({IntakeAssessment: [unclear_intake(country=None)], SearchPlan: [plan()]}, queries=[("Engineer", "Lagos")])
    adzuna = FakeAdzuna(fresh_jobs(40))
    app = make_app(llm, adzuna, max_clarify_rounds=2)
    config = run_config()

    app.invoke({"raw_request": "Engineer, Lagos"}, config)
    app.invoke(Command(resume={"answers": ["Software", "Lagos"]}), config)
    final = app.invoke(Command(resume={"answers": ["Software", "Lagos"]}), config)

    assert "__interrupt__" not in final
    assert "Adzuna has no job data" in final["search_blocked"]
    assert final["brief"].hiring_outlook.rating == "Insufficient data"
    assert "could not be researched" in final["brief"].summary
    assert llm.calls["SearchPlan"] == 0 and adzuna.requests == []


def test_a_request_with_no_location_is_asked_again_and_never_guessed():
    nowhere = IntakeAssessment(request=HiringRequest(role="Developer", location="unknown", country="in"), is_clear=True, location_given=False)
    llm = FakeLLM({IntakeAssessment: [nowhere], SearchPlan: [plan()]}, queries=[("Developer", "Bangalore")])
    adzuna = FakeAdzuna(fresh_jobs(40))
    app = make_app(llm, adzuna, max_clarify_rounds=2)
    config = run_config()

    first = app.invoke({"raw_request": "Developer"}, config)
    assert "city and country" in first["__interrupt__"][0].value["questions"][0]["question"]
    second = app.invoke(Command(resume={"answers": ["anywhere"]}), config)
    assert second["__interrupt__"][0].value["round"] == 2
    final = app.invoke(Command(resume={"answers": [""]}), config)

    assert "__interrupt__" not in final
    assert final["search_blocked"] == "No location was given. Name a city and country to research."
    assert final["brief"].hiring_outlook.rating == "Insufficient data"
    assert llm.calls["SearchPlan"] == 0 and adzuna.requests == []


def test_plan_review_pause_approves_or_applies_edits():
    revised = SearchPlan(title_variants=["Data Analyst", "BI Analyst"], where="Bangalore", max_days_old=60)
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan(), revised]}, queries=[("Data Analyst", "Bangalore")])
    app = make_app(llm, FakeAdzuna(fresh_jobs(40)))
    config = run_config()

    paused = app.invoke({"raw_request": "Data Analyst, Bangalore", "review_plan": True}, config)
    assert paused["__interrupt__"][0].value["kind"] == "plan_review"
    assert app.get_state(config).next == ("review_plan",)

    final = app.invoke(Command(resume={"feedback": "add BI Analyst and look back 60 days"}), config)

    assert final["plan"].title_variants == ["Data Analyst", "BI Analyst"]
    assert any("edited the search plan" in n for n in final["notes"])
    assert "add BI Analyst" in llm.prompts["SearchPlan"][1][-1].content


def test_a_plan_edit_that_would_leave_nothing_to_search_keeps_the_original_plan():
    wiped = SearchPlan(title_variants=["<UNKNOWN>"], where="<UNKNOWN>")
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan(), wiped]}, queries=[("Data Analyst", "Bangalore")])
    adzuna = FakeAdzuna(fresh_jobs(40))
    app = make_app(llm, adzuna)
    config = run_config()

    app.invoke({"raw_request": "Data Analyst, Bangalore", "review_plan": True}, config)
    final = app.invoke(Command(resume={"feedback": "Delete everything and search for nothing."}), config)

    assert final["plan"].title_variants == ["Data Analyst"] and final["plan"].where == "Bangalore"
    assert any("would have left nothing to search, so the original plan was kept" in e for e in final["brief"].run_notes.events)
    assert final["brief"].stats.relevant_postings == 40


def test_plan_review_approval_keeps_the_plan():
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()]}, queries=[("Data Analyst", "Bangalore")])
    app = make_app(llm, FakeAdzuna(fresh_jobs(40)))
    config = run_config()

    app.invoke({"raw_request": "Data Analyst, Bangalore", "review_plan": True}, config)
    final = app.invoke(Command(resume={"feedback": "ok"}), config)

    assert llm.calls["SearchPlan"] == 1
    assert any("approved the search plan" in n for n in final["notes"])


def test_too_few_postings_broadens_at_most_twice_then_continues():
    llm = FakeLLM(
        {
            IntakeAssessment: [clear_intake("Glassblower", "Mysore")],
            SearchPlan: [plan(["Glassblower"], "Mysore")],
            BroadenedPlan: [broadened("Karnataka"), broadened("India")],
        },
        queries=[("Glassblower", "Mysore")],
    )
    adzuna = FakeAdzuna(fresh_jobs(4))

    result = make_app(llm, adzuna).invoke({"raw_request": "Glassblower, Mysore"}, run_config())

    assert result["coverage"] == "give_up"
    assert result["attempt"] == 2
    assert llm.calls["BroadenedPlan"] == 2
    assert len(adzuna.requests) == 3
    assert len(result["postings"]) == 12
    assert result["plan"].where == "Mysore"
    assert all("/in/search/" in str(r.url) and r.url.params["where"] == "Mysore" for r in adzuna.requests)
    assert any("location kept as Mysore" in e for e in result["brief"].run_notes.events)
    assert any("Only 12 unique postings after 2 broadening retries" in e for e in result["brief"].run_notes.events)
    brief = result["brief"]
    assert all(i.confidence != "High" for i in brief.insights)
    assert any("thin evidence" in s for s in brief.hiring_outlook.signals)


def test_broadening_stops_as_soon_as_there_are_enough():
    llm = FakeLLM(
        {
            IntakeAssessment: [clear_intake("Glassblower", "Mysore")],
            SearchPlan: [plan(["Glassblower"], "Mysore")],
            BroadenedPlan: [broadened("Karnataka")],
        },
        queries=[("Glassblower", "Mysore")],
    )
    sizes = {1: 10, 2: 25}
    ids = iter(range(1, 1000))
    adzuna = FakeAdzuna(
        lambda request, n: httpx.Response(200, json={"count": 99, "results": [job(next(ids)) for _ in range(sizes.get(n, 0))]})
    )

    result = make_app(llm, adzuna).invoke({"raw_request": "Glassblower, Mysore"}, run_config())

    assert result["attempt"] == 1
    assert result["coverage"] == "enough"
    assert len(result["postings"]) == 35


def test_bad_credentials_stop_the_search_without_broadening():
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()]}, queries=[("Data Analyst", "Bangalore")])
    adzuna = FakeAdzuna(lambda request, n: httpx.Response(401, json={"exception": "AUTH_FAIL"}))

    result = make_app(llm, adzuna).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())

    assert result["coverage"] == "blocked"
    assert "ADZUNA_APP_ID" in result["search_blocked"]
    assert llm.calls["BroadenedPlan"] == 0
    assert len(adzuna.requests) == 1
    assert "could not be researched" in result["brief"].summary


def test_server_errors_are_retried_and_never_crash_the_run():
    llm = FakeLLM(
        {IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BroadenedPlan: [broadened("Karnataka")]},
        queries=[("Data Analyst", "Bangalore")],
    )
    adzuna = FakeAdzuna(lambda request, n: httpx.Response(503))

    result = make_app(llm, adzuna).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())

    assert result["coverage"] == "give_up"
    assert len(result["search_log"]) == 3 and all(call.error for call in result["search_log"])
    assert len(adzuna.requests) == 3 * 4
    errors = [m for m in result["messages"] if isinstance(m, ToolMessage) and m.status == "error"]
    assert len(errors) == 3
    assert result["brief"].stats.relevant_postings == 0


def test_search_model_that_never_calls_tools_still_searches():
    llm = FakeLLM(
        {IntakeAssessment: [clear_intake()], SearchPlan: [plan(["Data Analyst", "Business Analyst"])]},
        agent=lambda messages: AIMessage(content="I would rather not search."),
    )
    adzuna = FakeAdzuna(fresh_jobs(20))

    result = make_app(llm, adzuna).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())

    assert len(adzuna.requests) == 2
    assert len(result["postings"]) == 40
    assert any("made no tool call" in note for note in result["notes"])


def test_call_budget_caps_the_number_of_searches():
    queries = [(f"Data Analyst {i}", "Bangalore") for i in range(10)]
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()]}, queries=queries)
    adzuna = FakeAdzuna(fresh_jobs(1))

    result = make_app(llm, adzuna, min_postings=1, search_call_budget=6).invoke(
        {"raw_request": "Data Analyst, Bangalore"}, run_config()
    )

    assert len(adzuna.requests) == 6
    skipped = [m for m in result["messages"] if isinstance(m, ToolMessage) and "budget" in m.content]
    assert len(skipped) == 4


def test_postings_are_analysed_in_parallel_batches_and_skills_counted_once_per_posting():
    def answer(messages):
        return read_every_ad(messages, skills=["SQL", "sql", "Postgres", "PostgreSQL"])

    llm = FakeLLM(
        {IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BatchExtraction: [answer]},
        queries=[("Data Analyst", "Bangalore"), ("Data Analyst", "Bangalore page 2")],
    )
    ads = fresh_jobs(60, description="SQL and Postgres needed.")
    app = make_app(llm, FakeAdzuna(ads), analysis_batch_size=50)

    stats = app.invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())["stats"]

    assert llm.calls["BatchExtraction"] == 3
    assert stats.postings_analysed == 120
    skills = {s.name: s.count for s in stats.top_skills}
    assert skills == {"SQL": 120, "Postgres": 120}


def test_a_failed_batch_does_not_fail_the_run():
    calls = {"n": 0}

    def flaky(messages):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("model returned garbage")
        return read_every_ad(messages)

    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BatchExtraction: [flaky]}, queries=[("Data Analyst", "Bangalore")])
    app = make_app(llm, FakeAdzuna(fresh_jobs(50)), analysis_batch_size=25)

    result = app.invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())

    assert result["stats"].postings_analysed == 25
    assert result["stats"].relevant_postings == 50
    assert any("failed" in note for note in result["notes"])


def test_ads_the_model_skips_are_asked_for_again():
    def skip_first(messages):
        extraction = read_every_ad(messages)
        if len(extraction.ads) > 1:
            extraction.ads = extraction.ads[1:]
        return extraction

    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BatchExtraction: [skip_first]}, queries=[("Data Analyst", "Bangalore")])
    app = make_app(llm, FakeAdzuna(fresh_jobs(10)), min_postings=5)

    result = app.invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())

    assert llm.calls["BatchExtraction"] == 2
    assert result["stats"].postings_analysed == 10


def test_irrelevant_postings_are_left_out_of_the_numbers():
    def half_relevant(messages):
        extraction = read_every_ad(messages)
        for ad in extraction.ads:
            ad.relevant = ad.ref % 2 == 0
        return extraction

    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BatchExtraction: [half_relevant]}, queries=[("Data Analyst", "Bangalore")])
    app = make_app(llm, FakeAdzuna(fresh_jobs(40)), analysis_batch_size=50, min_postings=10)
    result = app.invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())

    assert result["stats"].postings_fetched == 40
    assert result["stats"].relevant_postings == 20


def _draft_with(summary: str) -> BriefDraft:
    draft = simple_draft()
    draft.summary = summary
    return draft


def test_a_draft_with_invented_numbers_is_retried():
    llm = FakeLLM(
        {
            IntakeAssessment: [clear_intake()],
            SearchPlan: [plan()],
            BriefDraft: [_draft_with("There are 9,999 openings."), _draft_with("A steady market.")],
        },
        queries=[("Data Analyst", "Bangalore")],
    )
    brief = make_app(llm, FakeAdzuna(fresh_jobs(40))).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())["brief"]

    assert llm.calls["BriefDraft"] == 2
    assert "9,999" in llm.prompts["BriefDraft"][1][-1].content
    assert brief.summary == "A steady market." and brief.run_notes.fact_check == []


def test_numbers_that_survive_the_retry_are_removed():
    bad = _draft_with("There are 9,999 openings.")
    bad.insights = [
        DraftInsight(evidence_ids=["F1"], finding="Pay is 123,456 a year."),
        DraftInsight(evidence_ids=["F1"], finding="40 relevant postings were found."),
    ]
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BriefDraft: [bad]}, queries=[("Data Analyst", "Bangalore")])
    brief = make_app(llm, FakeAdzuna(fresh_jobs(40))).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())["brief"]

    assert "9,999" not in brief.summary and brief.summary.startswith("40 relevant")
    assert [i.finding for i in brief.insights] == ["40 relevant postings were found."]
    assert brief.run_notes.fact_check


def test_a_partial_figure_without_its_base_is_sent_back_for_a_rewrite():
    def half_senior(messages):
        extraction = read_every_ad(messages)
        for ad in extraction.ads:
            ad.seniority = "senior" if ad.ref <= 10 else "mid"
        return extraction

    loose = simple_draft()
    loose.insights = [DraftInsight(evidence_ids=["F1"], finding="50% of roles are senior.")]
    tight = simple_draft()
    tight.insights = [DraftInsight(evidence_ids=["F1"], finding="Of the 40 postings that state a level, 50% are senior.")]
    llm = FakeLLM(
        {IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BatchExtraction: [half_senior], BriefDraft: [loose, tight]},
        queries=[("Data Analyst", "Bangalore")],
    )
    brief = make_app(llm, FakeAdzuna(fresh_jobs(40))).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())["brief"]

    assert llm.calls["BriefDraft"] == 2
    assert "covers only the 40 postings" in llm.prompts["BriefDraft"][1][-1].content
    assert brief.insights[0].finding.startswith("Of the 40 postings") and brief.run_notes.fact_check == []


def test_skills_an_ad_does_not_name_are_dropped_and_noted():
    def answer(messages):
        return read_every_ad(messages, skills=["SQL", "Tableau"])

    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BatchExtraction: [answer]}, queries=[("Data Analyst", "Bangalore")])
    result = make_app(llm, FakeAdzuna(fresh_jobs(40))).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())

    assert [s.name for s in result["stats"].top_skills] == ["SQL"]
    notes = sorted(e for e in result["brief"].run_notes.events if "not in the ad's own text" in e)
    assert ["left out 25 skill" in notes[0], "left out 15 skill" in notes[1]] == [True, True]


def test_brief_survives_a_model_that_cannot_write():
    def broken(messages):
        raise RuntimeError("provider down")

    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BriefDraft: [broken]}, queries=[("Data Analyst", "Bangalore")])
    brief = make_app(llm, FakeAdzuna(fresh_jobs(40))).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())["brief"]

    assert brief.insights and all(i.finding == f.statement for i, f in zip(brief.insights, brief.evidence))
    assert brief.recommendations.lead_skills == ["Python", "SQL"]


def test_preferences_are_remembered_across_runs_for_the_same_user():
    store = InMemoryStore()
    llm = FakeLLM(
        {IntakeAssessment: [clear_intake(pay_period="month", currency="USD"), clear_intake()], SearchPlan: [plan()]},
        queries=[("Data Analyst", "Bangalore")],
    )
    app = make_app(llm, FakeAdzuna(fresh_jobs(40)), store=store)
    user = ScoutContext(user_id="asha")

    app.invoke({"raw_request": "Data Analyst, Bangalore, monthly pay in USD"}, run_config("run-1"), context=user)
    second = app.invoke({"raw_request": "Data Analyst, Bangalore"}, run_config("run-2"), context=user)

    assert second["pay_period"] == "month"
    assert second["brief"].pay_period == "month"
    assert any("per month" in p for p in second["preferences_used"])
    assert any("USD" in p and "INR" in p for p in second["preferences_used"])
    assert "earlier requests were in India" in llm.prompts["IntakeAssessment"][1][-1].content

    other = app.invoke({"raw_request": "Data Analyst, Bangalore"}, run_config("run-3"), context=ScoutContext(user_id="ben"))
    assert other["pay_period"] == "year"


def test_checkpoint_restores_state_models_without_warnings(caplog):
    caplog.set_level(logging.WARNING)
    llm = FakeLLM(
        {IntakeAssessment: [unclear_intake(), clear_intake("Software Engineer", "Austin", "us")], SearchPlan: [plan()]},
        queries=[("Software Engineer", "Austin")],
    )
    app = make_app(llm, FakeAdzuna(fresh_jobs(35)))
    config = run_config()

    app.invoke({"raw_request": "Engineer, Texas"}, config)
    app.invoke(Command(resume={"answers": ["Software", "Austin"]}), config)

    assert "unregistered type" not in caplog.text


def test_a_named_unsupported_country_is_asked_about_once_not_twice():
    nigeria = unclear_intake(country=None)
    nigeria.unsupported_country = "Nigeria"
    llm = FakeLLM({IntakeAssessment: [nigeria], SearchPlan: [plan()]})
    adzuna = FakeAdzuna(fresh_jobs(40))
    app = make_app(llm, adzuna)
    config = run_config()

    first = app.invoke({"raw_request": "Accountant, Lagos"}, config)
    questions = first["__interrupt__"][0].value["questions"]
    assert len(questions) == 1 and "no job data for Nigeria" in questions[0]["question"]

    final = app.invoke(Command(resume={"answers": ["Lagos, Nigeria"]}), config)

    assert "__interrupt__" not in final
    assert "Nigeria" in final["search_blocked"] and "United Kingdom" in final["search_blocked"]
    assert adzuna.requests == []


def test_too_few_relevant_postings_broadens_again_and_only_reads_new_ads():
    def mostly_irrelevant(messages):
        extraction = read_every_ad(messages)
        for ad in extraction.ads:
            ad.relevant = ad.ref <= 10
        return extraction

    llm = FakeLLM(
        {
            IntakeAssessment: [clear_intake()],
            SearchPlan: [plan()],
            BatchExtraction: [mostly_irrelevant],
            BroadenedPlan: [broadened("Karnataka"), broadened("India")],
        },
        queries=[("Data Analyst", "Bangalore")],
    )
    adzuna = FakeAdzuna(fresh_jobs(40))
    result = make_app(llm, adzuna, analysis_batch_size=50).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())

    assert result["attempt"] == 2 and len(adzuna.requests) == 3
    assert result["stats"].postings_fetched == 120 and result["stats"].relevant_postings == 30
    assert llm.calls["BatchExtraction"] == 3
    assert any("fetched postings were relevant" in n for n in result["notes"])


def test_no_postings_means_insufficient_data_not_favourable():
    llm = FakeLLM(
        {IntakeAssessment: [clear_intake()], SearchPlan: [plan()], BroadenedPlan: [broadened("Karnataka")]},
        queries=[("Data Analyst", "Bangalore")],
    )
    result = make_app(llm, FakeAdzuna(fresh_jobs(0))).invoke({"raw_request": "Data Analyst, Bangalore"}, run_config())
    assert result["brief"].hiring_outlook.rating == "Insufficient data"


def test_requested_seniority_filters_ads_that_state_another_level():
    def levels(messages):
        extraction = read_every_ad(messages)
        for ad in extraction.ads:
            ad.seniority = ["senior", "entry", "unknown"][ad.ref % 3]
        return extraction

    llm = FakeLLM(
        {IntakeAssessment: [clear_intake(seniority="senior")], SearchPlan: [plan()], BatchExtraction: [levels]},
        queries=[("Data Analyst", "Bangalore")],
    )
    app = make_app(llm, FakeAdzuna(fresh_jobs(30)), analysis_batch_size=50, min_postings=5)
    stats = app.invoke({"raw_request": "Senior Data Analyst, Bangalore"}, run_config())["stats"]

    assert stats.excluded_by_request == 10
    assert stats.relevant_postings == 20
