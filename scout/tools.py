from typing import Annotated, Tuple

from langchain_core.tools import BaseTool, InjectedToolArg, tool

from .adzuna import AdzunaClient, SearchResult

MAX_PAGE = 5


def make_search_tool(client: AdzunaClient) -> BaseTool:
    @tool(response_format="content_and_artifact", parse_docstring=True)
    def search_jobs(
        keywords: str,
        location: str,
        page: int = 1,
        max_days_old: int = 30,
        title_only: bool = True,
        country: Annotated[str, InjectedToolArg] = "",
    ) -> Tuple[str, SearchResult]:
        """Search live job ads on Adzuna. Each call returns one page of up to 50 ads.

        Args:
            keywords: Job title words to search for, e.g. "data analyst".
            location: City, region or state to search in, e.g. "Bangalore".
            page: Results page from 1 to 5. Ask for page 2 or later only if more ads exist.
            max_days_old: Only ads posted in the last N days, from 1 to 180.
            title_only: True matches the keywords in ad titles only (precise); False also matches the ad text (broader).
            country: Two-letter country code. Set by the agent from the clarified request, never by the model.
        """
        page = min(max(int(page), 1), MAX_PAGE)
        max_days_old = min(max(int(max_days_old), 1), 180)
        result = client.search(
            country, keywords, location, page=page, max_days_old=max_days_old, title_only=title_only
        )
        total = f"{result.total_available:,}" if result.total_available is not None else "an unknown number of"
        summary = f"Adzuna has {total} matching ads; page {page} returned {len(result.postings)}."
        return summary, result

    return search_jobs
