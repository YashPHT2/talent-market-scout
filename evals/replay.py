import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import httpx

from scout.adzuna import AdzunaClient
from scout.config import Settings
from scout.graph import Deps
from scout.llm import OpenRouterLLM
from scout.tools import make_search_tool

_PATH = re.compile(r"([a-z]{2})/search/(\d+)$")
Key = Tuple[str, int, str, str, str]


def _key(country: str, page: int, params: Dict[str, str]) -> Key:
    mode = "title" if "title_only" in params else "text"
    keywords = params.get("title_only") or params.get("what") or ""
    return (country, page, mode, " ".join(keywords.lower().split()), " ".join(params.get("where", "").lower().split()))


class ReplayAdzuna:
    def __init__(self, cache_dir: Optional[Path]):
        self.pages: Dict[Key, dict] = {}
        self.hits: List[Key] = []
        self.misses: List[Key] = []
        for file in sorted(Path(cache_dir).glob("*.json")) if cache_dir and Path(cache_dir).is_dir() else []:
            try:
                saved = json.loads(file.read_text(encoding="utf-8"))
                match = _PATH.search(saved["path"])
                if match:
                    self.pages[_key(match.group(1), int(match.group(2)), saved["params"])] = saved["response"]
            except (OSError, ValueError, KeyError, TypeError):
                continue

    def transport(self) -> httpx.MockTransport:
        def handle(request: httpx.Request) -> httpx.Response:
            match = _PATH.search(request.url.path)
            if not match:
                return httpx.Response(404, json={"error": "unknown path"})
            key = _key(match.group(1), int(match.group(2)), dict(request.url.params))
            page = self.pages.get(key)
            (self.hits if page is not None else self.misses).append(key)
            return httpx.Response(200, json=page if page is not None else {"count": 0, "results": []})

        return httpx.MockTransport(handle)


def replay_deps(settings: Settings) -> Tuple[Deps, ReplayAdzuna]:
    replay = ReplayAdzuna(settings.cache_dir)
    client = AdzunaClient("replay", "replay", cache_dir=None, transport=replay.transport(), sleep=lambda _: None)
    return Deps(llm=OpenRouterLLM(settings), search_tool=make_search_tool(client), settings=settings), replay
