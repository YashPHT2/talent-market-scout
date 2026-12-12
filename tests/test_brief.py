from scout.brief import (
    build_evidence,
    money,
    numbers_in,
    pay_confidence,
    render_markdown,
    scope_problem,
    score_outlook,
    skills_confidence,
    unsupported_numbers,
    volume_confidence,
    assemble_brief,
)
from scout.models import CountShare, HiringRequest, MarketStats, QAPair, RunNotes, SalaryStats


def stats(**overrides) -> MarketStats:
    base = dict(
        currency="INR",
        window_days=30,
        postings_fetched=63,
        postings_analysed=63,
        relevant_postings=47,
        skills_base=47,
        adzuna_total_matches=64,
        dated_postings=47,
        posted_last_7_days=16,
        median_age_days=9.0,
        distinct_employers=42,
        top_employers=[CountShare(name="Eurofins", count=3, share=3 / 47)],
        pay_disclosed=3,
        pay_estimated_only=0,
        pay_missing=44,
        salary_listed=SalaryStats(basis="employer_listed", currency="INR", sample_size=3, median=1_450_000, p25=1_020_000, p75=1_700_000),
        salary_estimated=SalaryStats(basis="adzuna_estimate", currency="INR"),
        top_skills=[CountShare(name="SQL", count=20, share=20 / 47), CountShare(name="Power BI", count=12, share=12 / 47)],
        seniority_mix=[CountShare(name="senior", count=15, share=0.6), CountShare(name="mid", count=10, share=0.4)],
        top_titles=[CountShare(name="Data Analyst", count=14, share=14 / 47)],
    )
    base.update(overrides)
    return MarketStats(**base)


def test_confidence_thresholds():
    assert volume_confidence(30)[0] == "High" and volume_confidence(29)[0] == "Medium" and volume_confidence(9)[0] == "Low"
    tight = SalaryStats(basis="employer_listed", currency="USD", sample_size=20, p25=100, p75=150, median=120)
    wide = tight.model_copy(update={"p75": 250})
    assert pay_confidence(tight)[0] == "High"
    assert pay_confidence(wide)[0] == "Medium"
    assert pay_confidence(tight.model_copy(update={"sample_size": 3}))[0] == "Low"
    assert pay_confidence(tight.model_copy(update={"basis": "adzuna_estimate"}))[0] == "Low"
    assert skills_confidence(500)[0] == "Medium"


def test_money_formats_lakhs_thousands_and_months():
    assert money(1_450_000, "INR") == "₹14.5L"
    assert money(1_200_000, "INR", "month") == "₹1.0L"
    assert money(145_000, "USD") == "$145k"
    assert money(8_000, "GBP") == "£8,000"


def test_evidence_states_numbers_with_confidence():
    facts = build_evidence(stats())
    by_topic = {}
    for f in facts:
        by_topic.setdefault(f.topic, f)
    assert facts[0].statement.startswith("47 relevant postings") and facts[0].confidence == "High"
    assert by_topic["pay"].statement.startswith("3 of 47 postings (6%)")
    salary = next(f for f in facts if f.statement.startswith("Employer-listed pay"))
    assert "₹14.5L" in salary.statement and salary.confidence == "Low"
    assert by_topic["skills"].confidence == "Medium"


def test_seniority_from_a_minority_of_ads_is_downgraded():
    few = stats(seniority_mix=[CountShare(name="senior", count=17, share=0.9), CountShare(name="entry", count=2, share=0.1)])
    fact = next(f for f in build_evidence(few) if f.topic == "seniority")
    assert "(40% of those analysed)" in fact.statement and fact.confidence == "Low"


def test_outlook_scores_and_ratings():
    quiet = score_outlook(stats(adzuna_total_matches=20, distinct_employers=10, posted_last_7_days=2))
    assert quiet.rating == "Favourable" and quiet.score <= 1
    busy = score_outlook(stats(adzuna_total_matches=900, relevant_postings=100, distinct_employers=80, posted_last_7_days=30, dated_postings=60))
    assert busy.rating == "Hard to fill"
    assert any("candidate supply" in s for s in busy.signals)


def test_numbers_are_parsed_with_units():
    values = dict(numbers_in("Median ₹14.5L, $145k, 62%, 1,234 ads, 12 lakh"))
    assert values == {"14.5L": 1_450_000, "145k": 145_000, "62%": 62, "1,234": 1234, "12 lakh": 1_200_000}


def test_unsupported_numbers_are_flagged():
    allowed = [v for _, v in numbers_in("47 postings, median ₹14.5L, 6%")]
    assert unsupported_numbers("47 postings pay ₹14.5L; top 3 employers", allowed) == []
    assert unsupported_numbers("48 postings pay ₹15.0L", allowed) == ["48", "15.0L"]


def test_markdown_has_every_section_and_the_questions():
    s = stats()
    facts = build_evidence(s)
    notes = RunNotes(questions_asked=[QAPair(round=1, question="Which city?", answer="Bangalore")], model="test", generated_at="2026-12-12T00:00:00+00:00")
    brief = assemble_brief(
        request=HiringRequest(role="Data Analyst", location="Bangalore", country="in"),
        stats=s, facts=facts, outlook=score_outlook(s), draft=None, period="year", run_notes=notes,
    )
    md = render_markdown(brief)
    for heading in ("## Summary", "## Hiring outlook", "## Insights", "## Recommendations", "## Evidence", "## Run notes"):
        assert heading in md
    assert "Q1.1: Which city?" in md and "Bangalore" in md
    assert brief.recommendations.salary_band.confidence == "Low"


def test_markdown_escapes_dollar_signs_so_they_are_not_read_as_maths():
    s = stats(currency="USD", salary_listed=SalaryStats(basis="employer_listed", currency="USD", sample_size=20, median=168_000, p25=128_000, p75=186_000))
    brief = assemble_brief(
        request=HiringRequest(role="Software Engineer", location="Austin", country="us"),
        stats=s, facts=build_evidence(s), outlook=score_outlook(s), draft=None, period="year",
        run_notes=RunNotes(model="test", generated_at="2026-12-12T00:00:00+00:00"),
    )
    md = render_markdown(brief)
    assert "\\$128k to \\$186k" in md and " $1" not in md


def test_a_percentage_about_some_postings_must_say_how_many_it_covers():
    facts = build_evidence(stats())
    level = next(f for f in facts if f.topic == "seniority")
    assert level.postings_behind == 25 and "60%" in level.statement

    assert "covers only the 25 postings" in scope_problem("Demand skews senior: 60% of roles are senior or lead.", facts)
    assert scope_problem("Of the 25 postings that state a level, 60% are senior or lead.", facts) == ""
    assert scope_problem("Demand skews senior among the ads that state a level.", facts) == ""


def test_a_percentage_that_also_describes_the_whole_market_is_not_treated_as_partial():
    facts = build_evidence(stats(posted_last_7_days=28, dated_postings=47))

    assert scope_problem("60% of postings went up in the last 7 days.", facts) == ""


def test_the_seniority_signal_carries_its_own_base():
    outlook = score_outlook(stats())

    assert any("60% of the 25 postings that state a level" in signal for signal in outlook.signals)


def test_unreliable_pay_is_stated_as_a_fact_and_gives_no_band():
    unreadable = SalaryStats(basis="employer_listed", currency="SGD", unreadable=73, units_unreliable=True)
    facts = build_evidence(stats(currency="SGD", salary_listed=unreadable))
    brief = assemble_brief(
        request=HiringRequest(role="Product Manager", location="Singapore", country="sg"),
        stats=stats(currency="SGD", salary_listed=unreadable), facts=facts, outlook=score_outlook(stats()),
        draft=None, period="year", run_notes=RunNotes(),
    )

    assert any("73 posting(s) list employer pay" in f.statement and "no employer pay figures are reported" in f.statement for f in facts)
    assert not any(f.statement.startswith("Employer-listed pay") for f in facts)
    assert brief.recommendations.salary_band.display == "no reliable salary data: employer pay is listed in mixed or unknown units"
    assert brief.recommendations.salary_band.median is None


def test_a_widened_search_area_is_stated_in_the_first_fact():
    facts = build_evidence(stats(widened_to="Scotland"))

    assert "across Scotland, after too few were found in the requested location" in facts[0].statement
    assert "across" not in build_evidence(stats())[0].statement
