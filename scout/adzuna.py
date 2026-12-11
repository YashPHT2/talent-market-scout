import hashlib
import html
import json
import logging
import os
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from .models import ADZUNA_COUNTRIES, Posting

log = logging.getLogger(__name__)

BASE_URL = "https://api.adzuna.com/v1/api/jobs/"
RESULTS_PER_PAGE = 50
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class AdzunaError(RuntimeError):
    pass


class AdzunaAuthError(AdzunaError):
    pass


@dataclass
class SearchResult:
    postings: List[Posting]
    total_available: Optional[int]
    from_cache: bool = False


class AdzunaClient:
    def __init__(
        self,
        app_id: str,
        app_key: str,
        *,
        cache_dir: Optional[Path] = None,
        cache_ttl_hours: int = 24,
        max_retries: int = 3,
        timeout: float = 20.0,
        transport: Optional[httpx.BaseTransport] = None,
        sleep: Callable[[float], None] = time.sleep,
        cache_only: bool = False,
    ) -> None:
        if not app_id or not app_key:
            raise AdzunaAuthError("Adzuna app id and app key are both required.")
        self._auth = {"app_id": app_id, "app_key": app_key}
        self._cache_dir = Path(cache_dir) if cache_dir else None
        self._cache_ttl = cache_ttl_hours * 3600
        self._cache_only = cache_only
        self._max_retries = max_retries
        self._sleep = sleep
        self._http = httpx.Client(
            base_url=BASE_URL,
            timeout=timeout,
            transport=transport,
            headers={"Accept": "application/json", "User-Agent": "talent-market-scout/0.1"},
        )


    def search(
        self,
        country: str,
        keywords: str,
        location: str,
        *,
        page: int = 1,
        max_days_old: int = 30,
        title_only: bool = True,
    ) -> SearchResult:
        country = (country or "").lower()
        if country not in ADZUNA_COUNTRIES:
            raise AdzunaError(f"Adzuna does not cover country code {country!r}.")
        if not keywords.strip():
            raise AdzunaError("Search keywords are empty.")

        params: Dict[str, Any] = {
            "results_per_page": RESULTS_PER_PAGE,
            "max_days_old": max_days_old,
            "content-type": "application/json",
            ("title_only" if title_only else "what"): keywords.strip(),
        }
        if location.strip():
            params["where"] = location.strip()

        data, from_cache = self._get(f"{country}/search/{page}", params)
        found_by = f"{'title' if title_only else 'text'}:'{keywords}' in '{location}' p{page}"
        postings = [p for p in (parse_posting(r, found_by) for r in data.get("results") or []) if p]
        total = data.get("count")
        return SearchResult(
            postings=postings,
            total_available=int(total) if isinstance(total, (int, float)) else None,
            from_cache=from_cache,
        )


    def _get(self, path: str, params: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        cache_key = self._cache_key(path, params)
        cached = self._read_cache(cache_key, ignore_ttl=self._cache_only)
        if cached is not None:
            return cached, True
        if self._cache_only:
            raise AdzunaError("Offline mode: this search is not in the local cache (set ADZUNA_CACHE_ONLY=false to call Adzuna).")

        last_error: AdzunaError = AdzunaError("Adzuna request failed.")
        for attempt in range(self._max_retries + 1):
            retry_after: Optional[float] = None
            try:
                response = self._http.get(path, params={**params, **self._auth})
            except httpx.TimeoutException:
                last_error = AdzunaError("Adzuna timed out.")
            except httpx.TransportError as exc:
                last_error = AdzunaError(f"Could not reach Adzuna ({self._scrub(str(exc))}).")
            else:
                status = response.status_code
                if status in (401, 403):
                    raise AdzunaAuthError(
                        f"Adzuna rejected the credentials (HTTP {status}). "
                        "Check ADZUNA_APP_ID and ADZUNA_APP_KEY."
                    )
                if status in RETRYABLE_STATUS:
                    last_error = AdzunaError(
                        "Adzuna rate limit reached (HTTP 429)."
                        if status == 429
                        else f"Adzuna server error (HTTP {status})."
                    )
                    retry_after = _retry_after_seconds(response)
                elif status >= 400:
                    raise AdzunaError(f"Adzuna returned HTTP {status}: {self._scrub(response.text[:200])}")
                else:
                    try:
                        data = response.json()
                    except ValueError as exc:
                        raise AdzunaError("Adzuna returned a response that is not JSON.") from exc
                    if not isinstance(data, dict):
                        raise AdzunaError("Adzuna returned an unexpected response shape.")
                    self._write_cache(cache_key, path, params, data)
                    return data, False

            if attempt < self._max_retries:
                delay = retry_after if retry_after is not None else min(2**attempt, 16)
                delay = min(delay, 30) + random.uniform(0, 0.5)
                log.warning("%s Retrying in %.1fs (retry %d of %d).", last_error, delay, attempt + 1, self._max_retries)
                self._sleep(delay)

        raise last_error

    def _scrub(self, text: str) -> str:
        for secret in self._auth.values():
            text = text.replace(secret, "***")
        return text

    @staticmethod
    def _cache_key(path: str, params: Dict[str, Any]) -> str:
        blob = json.dumps({"path": path, "params": params}, sort_keys=True)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]

    def _read_cache(self, key: str, ignore_ttl: bool = False) -> Optional[Dict[str, Any]]:
        if not self._cache_dir or (self._cache_ttl <= 0 and not ignore_ttl):
            return None
        path = self._cache_dir / f"{key}.json"
        try:
            if not ignore_ttl and time.time() - path.stat().st_mtime > self._cache_ttl:
                return None
            return json.loads(path.read_text(encoding="utf-8"))["response"]
        except (OSError, ValueError, KeyError):
            return None

    def _write_cache(self, key: str, path: str, params: Dict[str, Any], data: Dict[str, Any]) -> None:
        if not self._cache_dir or self._cache_ttl <= 0:
            return
        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            target = self._cache_dir / f"{key}.json"
            tmp = target.with_suffix(".tmp")
            entry = {"path": path, "params": params, "fetched_at": time.time(), "response": data}
            tmp.write_text(json.dumps(entry), encoding="utf-8")
            os.replace(tmp, target)
        except OSError as exc:
            log.warning("Could not write the Adzuna cache: %s", exc)


_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def _clean(text: Any) -> str:
    if not text:
        return ""
    return _SPACE.sub(" ", html.unescape(_TAG.sub(" ", str(text)))).strip()


def _to_float(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _parse_datetime(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _retry_after_seconds(response: httpx.Response) -> Optional[float]:
    try:
        return max(float(response.headers.get("Retry-After", "")), 0.0)
    except ValueError:
        return None


def _public_url(url: Any) -> Optional[str]:
    if not url or not isinstance(url, str):
        return None
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "utm_source"]
    return urlunsplit(parts._replace(query=urlencode(query)))


def parse_posting(raw: Any, found_by: str) -> Optional[Posting]:
    if not isinstance(raw, dict):
        return None
    posting_id = str(raw.get("id") or "").strip()
    title = _clean(raw.get("title"))
    if not posting_id or not title:
        return None

    company = raw.get("company") if isinstance(raw.get("company"), dict) else {}
    location = raw.get("location") if isinstance(raw.get("location"), dict) else {}
    category = raw.get("category") if isinstance(raw.get("category"), dict) else {}

    salary_min, salary_max = _to_float(raw.get("salary_min")), _to_float(raw.get("salary_max"))
    if salary_min and salary_max and salary_min > salary_max:
        salary_min, salary_max = salary_max, salary_min

    return Posting(
        id=posting_id,
        title=title,
        company=_clean(company.get("display_name")) or None,
        location=_clean(location.get("display_name")) or None,
        area=[_clean(a) for a in location.get("area") or [] if a],
        created=_parse_datetime(raw.get("created")),
        salary_min=salary_min,
        salary_max=salary_max,
        salary_is_predicted=str(raw.get("salary_is_predicted", "0")).strip() == "1",
        contract_type=raw.get("contract_type") or None,
        contract_time=raw.get("contract_time") or None,
        category=_clean(category.get("label")) or None,
        description=_clean(raw.get("description")),
        url=_public_url(raw.get("redirect_url")),
        found_by=found_by,
    )
