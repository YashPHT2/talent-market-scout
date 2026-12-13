from scout.models import ClarifyingQuestion, HiringRequest, IntakeAssessment, Posting, SearchPlan
from scout.nodes import ensure_broader, normalise_answers, tidy_assessment, tidy_plan
from scout.nodes import plan_feedback
from scout.postings import merge_postings, top_employers

REQUEST = HiringRequest(role="Data Analyst", location="Bangalore", country="in")


def posting(pid, title="Data Analyst", company="Acme", location="Bangalore", **extra) -> Posting:
    return Posting(id=pid, title=title, company=company, location=location, **extra)


def test_merge_removes_duplicates_by_id_and_by_title_company_location():
    existing = [posting("1")]
    new = [
        posting("1"),
        posting("2", title="DATA ANALYST", location="bangalore"),
        posting("3", company="Globex"),
    ]
    merged, added = merge_postings(existing, new)
    assert [p.id for p in merged] == ["1", "3"]
    assert added == 1


def test_company_spelling_variants_count_as_one_employer():
    postings = [
        posting("1", title="Engineer A", company="Oracle Corporation"),
        posting("2", title="Engineer B", company="Oracle"),
        posting("3", title="Engineer C", company="Oracle"),
        posting("4", title="Engineer D", company="Infosys Pvt. Ltd."),
    ]
    assert top_employers(postings)[0] == {"employer": "Oracle", "postings": 3}
    merged, added = merge_postings([posting("5", company="Acme Inc.")], [posting("6", company="ACME")])
    assert added == 0


def test_postings_without_a_company_are_only_deduplicated_by_id():
    merged, added = merge_postings([], [posting("1", company=None), posting("2", company=None)])
    assert added == 2


def test_normalise_answers_accepts_several_shapes():
    assert normalise_answers({"answers": ["Software", ""]}, 2) == ["Software", "(no answer)"]
    assert normalise_answers(["a", "b", "c"], 2) == ["a", "b"]
    assert normalise_answers("software, in Austin", 2) == ["software, in Austin", "(covered in the answer above)"]
    assert normalise_answers(None, 1) == ["(no answer)"]


def _question(text: str) -> ClarifyingQuestion:
    return ClarifyingQuestion(question=text, why="", options=["a", " ", "b"])


def test_tidy_assessment_caps_questions_and_cleans_options():
    a = IntakeAssessment(request=REQUEST, is_clear=False, questions=[_question(f"Q{i}") for i in range(5)])
    tidy = tidy_assessment(a)
    assert len(tidy.questions) == 3
    assert tidy.questions[0].options == ["a", "b"]


def test_unclear_without_questions_proceeds_with_an_assumption():
    tidy = tidy_assessment(IntakeAssessment(request=REQUEST, is_clear=False))
    assert tidy.is_clear and tidy.assumptions


def test_missing_country_is_never_treated_as_clear():
    request = HiringRequest(role="Engineer", location="Lagos", country=None)
    tidy = tidy_assessment(IntakeAssessment(request=request, is_clear=True))
    assert not tidy.is_clear
    assert "country" in tidy.questions[0].question


def test_tidy_plan_dedupes_variants_and_clamps_numbers():
    raw = SearchPlan(title_variants=['"Data Analyst"', "data analyst", "BI Analyst", ""], where=" ", max_days_old=400, target_postings=5)
    plan = tidy_plan(raw, REQUEST, min_target=30)
    assert plan.title_variants == ["Data Analyst", "BI Analyst"]
    assert plan.where == "Bangalore"
    assert (plan.max_days_old, plan.target_postings) == (180, 30)


def test_tidy_plan_drops_variants_that_repeat_part_of_another_search():
    raw = SearchPlan(
        title_variants=["Senior Data Analyst", "Data Analyst", "Business Analyst", "Analyst Data", "Business Data Analyst"],
        where="Bangalore",
    )
    assert tidy_plan(raw, REQUEST, min_target=30).title_variants == ["Data Analyst", "Business Analyst"]


def test_tidy_plan_removes_a_trailing_country_from_the_location():
    assert tidy_plan(SearchPlan(title_variants=["x"], where="Bangalore, India"), REQUEST, 30).where == "Bangalore"
    us = HiringRequest(role="Software Engineer", location="Austin", country="us")
    assert tidy_plan(SearchPlan(title_variants=["x"], where="Austin, TX, USA"), us, 30).where == "Austin, TX"
    assert tidy_plan(SearchPlan(title_variants=["x"], where="Austin, TX"), us, 30).where == "Austin, TX"
    assert tidy_plan(SearchPlan(title_variants=["x"], where="India"), REQUEST, 30).where == "India"


def test_ensure_broader_forces_a_change_when_the_model_repeats_the_plan():
    old = SearchPlan(title_variants=["Data Analyst"], where="Bangalore", title_only=True, max_days_old=30)

    step1, note1 = ensure_broader(old, old)
    assert step1.title_only is False and note1

    step2, note2 = ensure_broader(step1, step1)
    assert step2.max_days_old == 60 and note2

    maxed = step2.model_copy(update={"max_days_old": 180})
    step3, note3 = ensure_broader(maxed, maxed)
    assert step3 == maxed and step3.where == "Bangalore"
    assert note3 == ["nothing left to widen without leaving Bangalore"]


def test_ensure_broader_never_shortens_the_date_window():
    old = SearchPlan(title_variants=["Data Analyst"], where="Bangalore", max_days_old=60)
    new = SearchPlan(title_variants=["Data Analyst", "BI Analyst"], where="Bangalore", max_days_old=14)
    plan, forced = ensure_broader(old, new)
    assert plan.max_days_old == 60 and not forced


def test_a_missing_location_always_gets_a_location_question():
    nowhere = IntakeAssessment(request=HiringRequest(role="Developer", location="unknown", country="in"), is_clear=True, location_given=False)
    tidy = tidy_assessment(nowhere)
    assert tidy.is_clear is False and "city and country" in tidy.questions[0].question

    asked = nowhere.model_copy(update={"is_clear": False, "questions": [ClarifyingQuestion(question="Which kind of developer?", why="x")]})
    assert [("kind" in q.question, "city" in q.question) for q in tidy_assessment(asked).questions] == [(True, False), (False, True)]


def test_plan_feedback_treats_short_approvals_as_approval():
    for reply in ["", "ok", "Yes!", "LGTM", {"approve": True}, {"feedback": " "}]:
        assert plan_feedback(reply) == ""
    assert plan_feedback({"feedback": "add BI Analyst"}) == "add BI Analyst"


def test_the_code_decides_that_a_named_country_is_unsupported():
    lagos = HiringRequest(role="Accountant", location="Lagos", country=None, country_name="Nigeria")
    tidy = tidy_assessment(IntakeAssessment(request=lagos, is_clear=False))
    assert tidy.unsupported_country == "Nigeria"
    assert "no job data for Nigeria" in tidy.questions[0].question

    unknown = HiringRequest(role="Accountant", location="Springfield", country=None, country_name="unknown")
    assert tidy_assessment(IntakeAssessment(request=unknown, is_clear=False)).unsupported_country is None


def test_a_plural_of_another_title_is_not_searched_twice():
    from scout.nodes import drop_redundant_variants

    assert drop_redundant_variants(["AI Engineer", "AI Engineers", "ML Engineer"]) == ["AI Engineer", "ML Engineer"]
    assert drop_redundant_variants(["Nurses", "Nurse"]) == ["Nurses"]
    assert drop_redundant_variants(["Business Analyst", "Data Analyst"]) == ["Business Analyst", "Data Analyst"]


def test_a_placeholder_role_or_location_is_never_accepted_as_given():
    fake_role = IntakeAssessment(request=HiringRequest(role="<UNKNOWN>", location="Zurich", country="ch"), is_clear=True)
    fake_place = IntakeAssessment(request=HiringRequest(role="Nurse", location="unknown", country="gb"), is_clear=True)

    assert (tidy_assessment(fake_role).role_given, tidy_assessment(fake_role).is_clear) == (False, False)
    assert tidy_assessment(fake_role).questions[0].question == "Which job role should I research?"
    assert (tidy_assessment(fake_place).location_given, tidy_assessment(fake_place).is_clear) == (False, False)
    real = IntakeAssessment(request=HiringRequest(role="Nurse", location="Leeds", country="gb"), is_clear=True)
    assert tidy_assessment(real).is_clear and tidy_assessment(real).role_given


def test_settings_ignore_trailing_comments_and_quotes_in_environment_values(monkeypatch):
    from scout.config import Settings

    monkeypatch.setenv("OPENROUTER_API_KEY", '"key-1"')
    monkeypatch.setenv("ADZUNA_APP_ID", "id-1")
    monkeypatch.setenv("ADZUNA_APP_KEY", "key-2   # from the dashboard")
    monkeypatch.setenv("MIN_POSTINGS", '30            # "enough postings?" threshold')
    monkeypatch.setenv("ADZUNA_CACHE_ONLY", "true  # offline")
    monkeypatch.setenv("OPENROUTER_MODEL", "vendor/model-name")

    settings = Settings.from_env()

    assert (settings.openrouter_api_key, settings.adzuna_app_key, settings.min_postings) == ("key-1", "key-2", 30)
    assert settings.cache_only is True and settings.model == "vendor/model-name"
