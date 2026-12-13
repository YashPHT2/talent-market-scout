from datetime import datetime, timezone

from scout.analysis import (
    align_extractions,
    annualise,
    apply_skill_merge,
    clean_skills,
    annualise_range,
    compute_stats,
    ground_skills,
    is_annualised_hourly,
    salary_stats,
    skill_in_text,
    skill_key,
)
from scout.models import Posting, PostingAnalysis, PostingExtraction, SearchCall

NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)


def posting(pid, company="Acme", lo=None, hi=None, predicted=False, days_old=3, **extra) -> Posting:
    return Posting(
        id=pid, title=extra.pop("title", "Data Analyst"), company=company, location="Austin",
        salary_min=lo, salary_max=hi, salary_is_predicted=predicted,
        created=datetime(2026, 12, 12 - days_old, tzinfo=timezone.utc), **extra,
    )


def test_salary_stats_use_midpoints_and_quartiles():
    ps = [posting(str(i), company=f"C{i}", lo=v, hi=v) for i, v in enumerate([100_000, 120_000, 140_000, 160_000, 180_000])]
    s = salary_stats(ps, "USD", predicted=False)
    assert (s.sample_size, s.median, s.p25, s.p75) == (5, 140_000, 120_000, 160_000)
    assert (s.low, s.high) == (100_000, 180_000)


def test_reposted_pay_bands_from_one_employer_count_once():
    ps = [posting(str(i), company="Oracle", lo=143_700, hi=194_400) for i in range(6)]
    ps.append(posting("x", company="Globex", lo=100_000, hi=100_000))
    assert salary_stats(ps, "USD", predicted=False).sample_size == 2


def test_adzuna_estimates_are_kept_apart_from_employer_pay():
    ps = [posting("1", lo=100_000, hi=100_000), posting("2", company="B", lo=50_000, hi=50_000, predicted=True)]
    assert salary_stats(ps, "USD", predicted=False).median == 100_000
    assert salary_stats(ps, "USD", predicted=True).median == 50_000


def test_annualised_hourly_contract_rates_are_detected_and_excluded():
    contract = posting("1", lo=416_000, hi=624_000, contract_type="contract")
    salaried = posting("2", company="B", lo=120_000, hi=150_000)
    round_salary = posting("3", company="C", lo=104_000, hi=104_000)
    assert is_annualised_hourly(contract)
    assert not is_annualised_hourly(salaried)
    assert not is_annualised_hourly(round_salary)
    assert salary_stats([contract, salaried], "USD", predicted=False).sample_size == 1


def test_monthly_and_hourly_figures_are_annualised():
    assert annualise(1_200_000, "INR") == (1_200_000, "annual")
    assert annualise(50_000, "INR") == (600_000, "monthly")
    assert annualise(45, "USD") == (93_600, "hourly")
    s = salary_stats([posting("1", lo=8_000, hi=8_000)], "USD", predicted=False)
    assert s.median == 96_000 and s.converted_to_annual == 1


def test_skill_keys_merge_spelling_variants():
    assert skill_key("Power BI") == skill_key("PowerBI") == skill_key("power-bi")
    assert skill_key("Postgres") == skill_key("PostgreSQL")
    assert skill_key("C++") != skill_key("C#") != skill_key("C")


def test_clean_skills_dedupes_within_a_posting():
    assert clean_skills(["SQL", "sql ", "", "Postgres", "PostgreSQL", "x" * 80]) == ["SQL", "Postgres"]
    assert clean_skills([".NET", "Excel."]) == [".NET", "Excel"]


def test_llm_skill_groups_are_applied_but_cannot_invent_names():
    display = {"ml": "ML", "machinelearning": "Machine Learning", "sql": "SQL"}
    merged = apply_skill_merge(display, [("Machine Learning", ["ML", "Machine Learning"]), ("Databases", ["SQL", "Oracle DB"])])
    assert merged["ml"] == merged["machinelearning"] == "Machine Learning"
    assert merged["sql"] == "SQL"


def test_extractions_are_matched_back_by_ref():
    batch = [posting("a"), posting("b"), posting("c")]
    extracted = [
        PostingExtraction(ref=2, relevant=False),
        PostingExtraction(ref=1, relevant=True, skills=["SQL"]),
        PostingExtraction(ref=1, relevant=False),
        PostingExtraction(ref=9, relevant=True),
    ]
    analyses, missing = align_extractions(extracted, batch)
    assert {a.posting_id: a.relevant for a in analyses} == {"a": True, "b": False}
    assert missing == ["c"]


def test_compute_stats_filters_irrelevant_postings_and_counts_skills_once():
    postings = [posting("1", company="A", days_old=1), posting("2", company="B", days_old=10), posting("3", company="C"), posting("4", company="D")]
    analyses = [
        PostingAnalysis(posting_id="1", relevant=True, seniority="senior", skills=["SQL", "Python"]),
        PostingAnalysis(posting_id="2", relevant=True, seniority="mid", skills=["SQL"]),
        PostingAnalysis(posting_id="3", relevant=False, skills=["Sales"]),
    ]
    log = [SearchCall(attempt=0, keywords="data analyst", location="Austin", page=1, max_days_old=30, title_only=True, total_available=250)]
    stats = compute_stats(postings, analyses, {}, currency="USD", window_days=30, search_log=log, now=NOW)

    assert (stats.postings_fetched, stats.postings_analysed, stats.relevant_postings, stats.skills_base) == (4, 3, 3, 2)
    assert {s.name: s.count for s in stats.top_skills} == {"SQL": 2, "Python": 1}
    assert stats.top_skills[0].share == 1.0
    assert stats.posted_last_7_days == 2 and stats.dated_postings == 3
    assert stats.adzuna_total_matches == 250
    assert {m.name: m.count for m in stats.seniority_mix} == {"senior": 1, "mid": 1}


def test_tied_counts_always_come_out_in_the_same_order():
    from collections import Counter

    from scout.analysis import ranked

    forwards = Counter({"SQL": 3, "Python": 3, "Excel": 5})
    backwards = Counter({"Excel": 5, "Python": 3, "SQL": 3})
    assert ranked(forwards) == ranked(backwards) == [("Excel", 5), ("Python", 3), ("SQL", 3)]


def test_compute_stats_handles_no_postings():
    stats = compute_stats([], [], {}, currency="GBP", window_days=30, now=NOW)
    assert stats.relevant_postings == 0 and stats.salary_listed.sample_size == 0 and stats.top_skills == []


def test_market_volume_uses_the_lead_title_not_a_bigger_side_search():
    from scout.analysis import broadest_title_total

    def call(keywords, total):
        return SearchCall(attempt=0, keywords=keywords, location="Bangalore", page=1, max_days_old=30, title_only=True, total_available=total)

    log = [call("Data Analyst", 64), call("Business Analyst", 147)]
    assert broadest_title_total(log, lead_title="data analyst") == 64
    assert broadest_title_total(log, lead_title="Something Else") == 147


def test_market_volume_after_broadening_comes_from_the_latest_search():
    from scout.analysis import broadest_title_total

    def call(attempt, total, days, title_only):
        return SearchCall(attempt=attempt, keywords="UX Designer", location="Melbourne", page=1, max_days_old=days, title_only=title_only, total_available=total)

    log = [call(0, 4, 45, True), call(1, 55, 90, False), call(1, 55, 90, False)]

    assert broadest_title_total(log, lead_title="UX Designer") == 55


def test_pay_written_in_thousands_or_lakhs_is_not_read_as_an_hourly_rate():
    assert annualise(170, "AUD") == (170_000, "thousands")
    assert annualise(120, "USD") == (120_000, "thousands")
    assert annualise(15, "INR") == (1_500_000, "lakhs")
    assert annualise(45, "USD") == (93_600, "hourly")
    assert annualise(12.5, "GBP") == (26_000, "hourly")
    assert annualise(120, "USD", hourly_signal=True) == (249_600, "hourly")

    salaried = [posting("1", lo=170, hi=230), posting("2", company="B", lo=180, hi=260)]
    assert salary_stats(salaried, "AUD", predicted=False).median == 210_000
    hourly = posting("3", company="C", lo=110, hi=110, description="Contract role, $110 per hour.")
    assert salary_stats([hourly], "USD", predicted=False).median == 228_800


def test_a_skill_counts_as_named_despite_spacing_aliases_and_word_order():
    ad = "Senior Analyst. Must know PowerBI, Postgres and JS. Strong analysis of data. C++ a plus."

    for skill in ("Power BI", "PostgreSQL", "JavaScript", "Data analysis", "C++"):
        assert skill_in_text(skill, ad), skill


def test_a_skill_the_ad_does_not_mention_is_not_named():
    ad = "We use Excel and Java every day. Great communication needed."

    for skill in ("Python", "JavaScript", "Tableau", "C", "R", "Machine Learning", ""):
        assert not skill_in_text(skill, ad), skill
    assert skill_in_text("R", "Experience with R or SAS") and skill_in_text("C", "Embedded C developer")


def test_ground_skills_keeps_named_skills_and_counts_what_it_drops():
    ads = [posting("1", description="SQL and Python required."), posting("2", description="")]
    read = [
        PostingAnalysis(posting_id="1", relevant=True, skills=["SQL", "Python", "Tableau"]),
        PostingAnalysis(posting_id="2", relevant=True, skills=["Excel"]),
        PostingAnalysis(posting_id="3", relevant=True, skills=["Go"]),
    ]

    grounded, dropped = ground_skills(read, ads)

    assert [a.skills for a in grounded] == [["SQL", "Python"], [], []] and dropped == 3
    assert read[0].skills == ["SQL", "Python", "Tableau"]


def test_a_pay_figure_with_no_plausible_reading_is_left_out_not_guessed():
    assert annualise(960, "SGD") == (None, "unclear")
    assert annualise(1_000, "NZD") == (None, "unclear")

    ads = [posting("1", lo=90_000, hi=110_000), posting("2", company="B", lo=1_000, hi=1_000)]
    stats = salary_stats(ads, "NZD", predicted=False)

    assert stats.sample_size == 1 and stats.median == 100_000 and stats.unreadable == 1
    assert not stats.units_unreliable


def test_a_market_whose_pay_is_mostly_in_unknown_or_mixed_units_reports_no_pay():
    figures = [(960, 1440), (1020, 1500), (1020, 1620), (2160, 2880), (4800, 7800), (6000, 7000)]
    ads = [posting(str(i), company=f"Co {i}", lo=lo, hi=hi) for i, (lo, hi) in enumerate(figures)]

    stats = salary_stats(ads, "SGD", predicted=False)

    assert stats.units_unreliable and stats.sample_size == 0 and stats.median is None and stats.unreadable == 6


def test_a_market_that_lists_pay_monthly_throughout_is_still_reported():
    ads = [posting(str(i), company=f"Co {i}", lo=25_000 + 1_000 * i, hi=30_000 + 1_000 * i) for i in range(6)]

    stats = salary_stats(ads, "MXN", predicted=False)

    assert not stats.units_unreliable and stats.sample_size == 6 and stats.converted_to_annual == 6
    assert stats.median == 360_000


def test_wildly_scattered_pay_is_not_reported():
    ads = [posting(str(i), company=f"Co {i}", lo=v, hi=v) for i, v in enumerate([30_000, 32_000, 35_000, 400_000, 420_000, 450_000])]

    assert salary_stats(ads, "USD", predicted=False).units_unreliable


def test_both_ends_of_a_pay_range_are_read_in_the_same_unit():
    assert annualise_range(60_000, 120_000, "INR") == (90_000, "annual")
    assert annualise_range(15_000, 20_000, "INR") == (210_000, "monthly")
    assert annualise_range(None, 180_000, "INR") == (180_000, "annual")
    assert annualise_range(5_000, 7_000, "INR") == (None, "unclear")
    assert annualise_range(None, None, "INR") == (None, "unclear")


def test_a_contract_flag_does_not_turn_a_stipend_into_an_hourly_rate():
    assert annualise(60_000, "INR", hourly_signal=True) == (720_000, "monthly")
    assert annualise(45, "USD", hourly_signal=True) == (93_600, "hourly")

    interns = [
        posting("1", company="A", lo=120_000, hi=240_000, contract_type="contract"),
        posting("2", company="B", lo=60_000, hi=120_000, contract_type="contract"),
        posting("3", company="C", lo=120_000, hi=180_000, contract_type="contract"),
        posting("4", company="D", lo=15_000, hi=20_000),
        posting("5", company="E", lo=100_000, hi=200_000, contract_type="contract"),
        posting("6", company="F", lo=5_000, hi=7_000, contract_type="contract"),
    ]
    stats = salary_stats(interns, "INR", predicted=False)

    assert not stats.units_unreliable and stats.sample_size == 5 and stats.unreadable == 1
    assert stats.median == 150_000


def test_a_pay_range_too_wide_to_be_one_job_is_left_out():
    assert annualise_range(1_440, 216_000, "INR") == (None, "unclear")
    assert annualise_range(30_000, 2_400_000, "INR") == (None, "unclear")
    assert annualise_range(120_000, 1_200_000, "INR") == (660_000, "annual")
    assert annualise_range(500_000, 1_800_000, "INR") == (1_150_000, "annual")
