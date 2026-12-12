import httpx
import pytest

from scout.adzuna import AdzunaAuthError, AdzunaClient, AdzunaError, parse_posting

from .fakes import job


def client_for(handler, **kwargs) -> AdzunaClient:
    kwargs.setdefault("sleep", lambda _: None)
    return AdzunaClient("my-id", "SECRET-KEY", transport=httpx.MockTransport(handler), **kwargs)


def test_rate_limit_is_retried_honouring_retry_after():
    responses = iter(
        [
            httpx.Response(429, headers={"Retry-After": "2"}),
            httpx.Response(200, json={"count": 1, "results": [job(1)]}),
        ]
    )
    sleeps = []
    client = client_for(lambda request: next(responses), sleep=sleeps.append)

    result = client.search("in", "data analyst", "Bangalore")

    assert len(result.postings) == 1
    assert len(sleeps) == 1 and 2 <= sleeps[0] <= 2.5


def test_timeouts_give_up_after_the_retry_limit():
    attempts = []

    def handler(request):
        attempts.append(request)
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(AdzunaError, match="timed out"):
        client_for(handler).search("in", "data analyst", "Bangalore")
    assert len(attempts) == 4


def test_auth_errors_are_not_retried():
    attempts = []

    def handler(request):
        attempts.append(request)
        return httpx.Response(401)

    with pytest.raises(AdzunaAuthError):
        client_for(handler).search("in", "data analyst", "Bangalore")
    assert len(attempts) == 1


def test_error_messages_never_contain_the_api_key():
    client = client_for(lambda request: httpx.Response(400, text=f"bad request {request.url}"))

    with pytest.raises(AdzunaError) as error:
        client.search("in", "data analyst", "Bangalore")
    assert "SECRET-KEY" not in str(error.value)


def test_unsupported_country_is_rejected_before_calling_the_api():
    client = client_for(lambda request: pytest.fail("should not call Adzuna"))
    with pytest.raises(AdzunaError, match="does not cover"):
        client.search("ng", "engineer", "Lagos")


def test_cache_reuses_identical_searches_and_stores_no_key(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"count": 1, "results": [job(1)]})

    client = client_for(handler, cache_dir=tmp_path)
    first = client.search("in", "data analyst", "Bangalore")
    second = client.search("in", "data analyst", "Bangalore")

    assert len(calls) == 1
    assert not first.from_cache and second.from_cache
    assert second.postings[0].id == "1"
    cached = "".join(path.read_text(encoding="utf-8") for path in tmp_path.glob("*.json"))
    assert "SECRET-KEY" not in cached and "my-id" not in cached


def test_title_only_and_full_text_searches_use_different_parameters():
    seen = []

    def handler(request):
        seen.append(dict(request.url.params))
        return httpx.Response(200, json={"count": 0, "results": []})

    client = client_for(handler)
    client.search("gb", "nurse", "Leeds", title_only=True)
    client.search("gb", "nurse", "Leeds", title_only=False)

    assert seen[0]["title_only"] == "nurse" and "what" not in seen[0]
    assert seen[1]["what"] == "nurse" and "title_only" not in seen[1]


def test_parse_posting_cleans_html_and_flags_estimated_salaries():
    raw = job(7, title="<strong>Senior</strong> Data Analyst &amp; BI", salary=1_000_000, predicted=True)
    raw["salary_min"], raw["salary_max"] = 1_200_000, 900_000

    posting = parse_posting(raw, "test")

    assert posting.title == "Senior Data Analyst & BI"
    assert posting.salary_is_predicted is True
    assert (posting.salary_min, posting.salary_max) == (900_000, 1_200_000)
    assert posting.created.year == 2026


def test_parse_posting_skips_unusable_records():
    assert parse_posting({"title": "No id"}, "test") is None
    assert parse_posting({"id": "1", "title": ""}, "test") is None
    assert parse_posting("not a dict", "test") is None

    odd = parse_posting({"id": "2", "title": "Analyst", "company": "Acme", "salary_min": "n/a"}, "test")
    assert odd.company is None and odd.salary_min is None


def test_the_app_id_is_removed_from_posting_links():
    raw = {"id": "1", "title": "Data Analyst", "redirect_url": "https://www.adzuna.com/land/ad/1?se=abc&utm_medium=api&utm_source=12345678&v=XYZ"}

    posting = parse_posting(raw, "test")

    assert posting.url == "https://www.adzuna.com/land/ad/1?se=abc&utm_medium=api&v=XYZ"
    assert parse_posting({"id": "2", "title": "Data Analyst"}, "test").url is None
