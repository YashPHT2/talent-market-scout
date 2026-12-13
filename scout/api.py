import csv
import hmac
import json
import logging
import re
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Dict, Iterator, List, Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import PROJECT_ROOT
from .graph import GRAPH_DIAGRAM, Deps, UsageCounter, build_graph, default_deps, make_checkpointer, make_store, run_config
from .models import ADZUNA_COUNTRIES, MarketBrief, UserPreferences
from .outputs import default_out_dir, write_outputs
from .progress import describe
from .state import ScoutContext
from .visits import VisitLog

log = logging.getLogger(__name__)

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
BRIEF_FILES = {"brief.json": "application/json", "brief.md": "text/markdown", "postings.csv": "text/csv"}
_SAFE_NAME = re.compile(r"^[\w.-]+$")


class StartRun(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    request: str = Field(min_length=2, max_length=300)
    review_plan: bool = False
    user_id: str = Field(default="default", max_length=64)


class Visit(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    user_id: str = Field(default="default", max_length=64)
    path: str = Field(default="/", max_length=200)


class Resume(BaseModel):
    answers: Optional[List[Annotated[str, Field(max_length=300)]]] = Field(default=None, max_length=5)
    feedback: Optional[str] = Field(default=None, max_length=1000)


@dataclass
class RunInfo:
    run_id: str
    request: str
    user_id: str
    created: str
    status: str = "running"
    pause: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    brief_id: Optional[str] = None
    log: List[Dict[str, str]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)
    usage: UsageCounter = field(default_factory=UsageCounter)

    def public(self) -> Dict[str, Any]:
        return {k: getattr(self, k) for k in ("run_id", "request", "user_id", "created", "status", "pause", "error", "brief_id", "log")}


def _ndjson(event: Dict[str, Any]) -> bytes:
    return (json.dumps(event, default=str) + "\n").encode("utf-8")


def _clean_user(user_id: str) -> str:
    user_id = (user_id or "").strip()
    return user_id if user_id and _SAFE_NAME.match(user_id) else "default"


class _SinglePageApp(StaticFiles):
    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and not path.startswith("api"):
                return await super().get_response("index.html", scope)
            raise


def create_app(
    deps: Optional[Deps] = None,
    store: Optional[BaseStore] = None,
    runs_dir: Optional[Path] = None,
    static_dir: Optional[Path] = FRONTEND_DIST,
    checkpointer: Optional[BaseCheckpointSaver] = None,
) -> FastAPI:
    deps = deps or default_deps()
    store = store if store is not None else make_store(deps.settings)
    checkpointer = checkpointer or make_checkpointer(deps.settings.checkpoint_db)
    graph = build_graph(deps, checkpointer=checkpointer, store=store)
    runs_dir = runs_dir or PROJECT_ROOT / "runs"
    brief_roots = {"runs": runs_dir, "samples": PROJECT_ROOT / "samples"}
    runs: Dict[str, RunInfo] = {}
    settings = deps.settings
    visits = VisitLog(settings.visits_db, settings.admin_token)

    app = FastAPI(title="Talent Market Scout API", version="1.0")
    origins = [o.strip().rstrip("/") for o in settings.allowed_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

    def address(request: Request) -> Optional[str]:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else None


    def drive(info: RunInfo, graph_input: Any) -> Iterator[bytes]:
        if not info.lock.acquire(blocking=False):
            yield _ndjson({"type": "error", "message": "This run is already working."})
            return
        try:
            info.status, info.pause, info.error = "running", None, None
            config = run_config(info.run_id, info.usage)
            config["metadata"] = {"user_id": info.user_id, "created": info.created}
            pause = None
            try:
                for chunk in graph.stream(graph_input, config, context=ScoutContext(user_id=info.user_id, usage=info.usage), stream_mode="updates"):
                    for node, update in chunk.items():
                        if node == "__interrupt__":
                            pause = update[0].value
                            continue
                        for line in describe(node, update or {}):
                            step = {"node": node, "line": line}
                            info.log.append(step)
                            yield _ndjson({"type": "progress", **step})
            except Exception as exc:
                log.exception("Run %s failed", info.run_id)
                info.status, info.error = "error", f"{type(exc).__name__}: {exc}"
                visits.run_update(info.run_id, "error", error=info.error)
                yield _ndjson({"type": "error", "message": info.error})
                return

            if pause is not None:
                info.status, info.pause = "paused", pause
                visits.run_update(info.run_id, "paused")
                yield _ndjson({"type": "pause", "pause": pause})
                return

            state = graph.get_state(config).values
            folder = runs_dir / default_out_dir(state).name
            write_outputs(state, folder)
            info.status, info.brief_id = "done", f"runs/{folder.name}"
            checkpointer.delete_thread(info.run_id)
            visits.run_update(info.run_id, "done", brief_id=info.brief_id)
            yield _ndjson({"type": "done", "brief_id": info.brief_id})
        finally:
            if info.status == "running":
                info.status = "stopped"
                visits.run_update(info.run_id, "stopped")
            info.lock.release()

    def find_run(run_id: str) -> Optional[RunInfo]:
        info = runs.get(run_id)
        if info is not None or not _SAFE_NAME.match(run_id):
            return info
        snapshot = graph.get_state(run_config(run_id))
        if not snapshot.values or not snapshot.next:
            return None
        waiting = [i.value for task in snapshot.tasks for i in task.interrupts]
        saved = snapshot.metadata or {}
        info = RunInfo(
            run_id=run_id,
            request=snapshot.values.get("raw_request", ""),
            user_id=_clean_user(str(saved.get("user_id", "default"))),
            created=str(saved.get("created") or snapshot.created_at or ""),
            status="paused" if waiting else "stopped",
            pause=waiting[0] if waiting else None,
        )
        runs[run_id] = info
        return info

    @app.post("/api/runs")
    def start_run(body: StartRun, request: Request) -> StreamingResponse:
        if settings.daily_run_limit and visits.runs_today() >= settings.daily_run_limit:
            raise HTTPException(429, "This demo has reached its limit for today. Please try again tomorrow.")
        info = RunInfo(
            run_id=uuid.uuid4().hex[:12],
            request=body.request.strip(),
            user_id=_clean_user(body.user_id),
            created=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        runs[info.run_id] = info
        visits.run_started(info.run_id, info.user_id, address(request), info.request)

        def events() -> Iterator[bytes]:
            yield _ndjson({"type": "run", "run_id": info.run_id, "request": info.request})
            yield from drive(info, {"raw_request": info.request, "review_plan": body.review_plan})

        return StreamingResponse(events(), media_type="application/x-ndjson")

    @app.post("/api/runs/{run_id}/resume")
    def resume_run(run_id: str, body: Resume) -> StreamingResponse:
        info = find_run(run_id)
        if info is None:
            raise HTTPException(404, "Unknown run (the server may have restarted).")
        if info.status == "stopped":
            graph_input: Any = None
        elif info.status != "paused" or not info.pause:
            raise HTTPException(409, f"This run is not waiting for input (status: {info.status}).")
        elif info.pause.get("kind") == "plan_review":
            graph_input = Command(resume={"feedback": body.feedback or ""})
            visits.run_answered(run_id, [{"question": "Search plan review", "answer": body.feedback or "approved"}])
        else:
            answers = body.answers or []
            graph_input = Command(resume={"answers": answers})
            questions = [q.get("question", "") for q in info.pause.get("questions", [])]
            visits.run_answered(
                run_id,
                [{"question": q, "answer": answers[i] if i < len(answers) and answers[i] else "(no answer)"} for i, q in enumerate(questions)],
            )
        return StreamingResponse(drive(info, graph_input), media_type="application/x-ndjson")

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> Dict[str, Any]:
        info = find_run(run_id)
        if info is None:
            raise HTTPException(404, "Unknown run (the server may have restarted).")
        return info.public()


    def folder_for(root: str, name: str) -> Path:
        base = brief_roots.get(root)
        if base is None or not _SAFE_NAME.match(name) or name.startswith("."):
            raise HTTPException(404, "Unknown brief.")
        folder = base / name
        if not (folder / "brief.json").is_file():
            raise HTTPException(404, "Unknown brief.")
        return folder

    def summary(root: str, folder: Path) -> Optional[Dict[str, Any]]:
        try:
            b = MarketBrief.model_validate_json((folder / "brief.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return {
            "id": f"{root}/{folder.name}",
            "source": "sample" if root == "samples" else "run",
            "role": b.role,
            "location": b.location,
            "country": b.country,
            "country_name": ADZUNA_COUNTRIES.get(b.country or "", ("", ""))[0],
            "outlook": b.hiring_outlook.rating,
            "relevant_postings": b.stats.relevant_postings,
            "employers": b.stats.distinct_employers,
            "top_skills": [s.name for s in b.stats.top_skills[:5]],
            "summary": b.summary,
            "median_pay": b.recommendations.salary_band.median,
            "currency": b.currency,
            "pay_period": b.pay_period,
            "created": b.run_notes.generated_at,
        }

    @app.get("/api/briefs")
    def list_briefs() -> List[Dict[str, Any]]:
        items = []
        for root, base in brief_roots.items():
            for path in base.glob("*/brief.json") if base.exists() else []:
                item = summary(root, path.parent)
                if item:
                    items.append(item)
        return sorted(items, key=lambda i: i["created"], reverse=True)

    @app.get("/api/briefs/{root}/{name}")
    def get_brief(root: str, name: str) -> Dict[str, Any]:
        folder = folder_for(root, name)
        brief = json.loads((folder / "brief.json").read_text(encoding="utf-8"))
        postings: List[Dict[str, str]] = []
        if (folder / "postings.csv").is_file():
            with (folder / "postings.csv").open(encoding="utf-8", newline="") as f:
                postings = list(csv.DictReader(f))
        return {"id": f"{root}/{name}", "source": "sample" if root == "samples" else "run", "brief": brief, "postings": postings}

    @app.get("/api/briefs/{root}/{name}/files/{filename}")
    def brief_file(root: str, name: str, filename: str) -> FileResponse:
        if filename not in BRIEF_FILES:
            raise HTTPException(404, "Unknown file.")
        path = folder_for(root, name) / filename
        if not path.is_file():
            raise HTTPException(404, "Unknown file.")
        return FileResponse(path, media_type=BRIEF_FILES[filename], filename=filename)


    @app.get("/api/preferences")
    def get_preferences(user_id: str = "default") -> Dict[str, Any]:
        user = _clean_user(user_id)
        item = store.get(("users", user), "preferences") if store is not None else None
        prefs = UserPreferences(**item.value) if item else UserPreferences()
        return {"user_id": user, "saved": item is not None, "preferences": prefs.model_dump()}

    @app.delete("/api/preferences")
    def forget_preferences(user_id: str = "default") -> Dict[str, Any]:
        user = _clean_user(user_id)
        if store is not None:
            store.delete(("users", user), "preferences")
        return {"user_id": user, "deleted": True}

    @app.get("/api/config")
    def get_config() -> Dict[str, Any]:
        s = deps.settings
        return {
            "offline": s.cache_only,
            "model": s.model,
            "fallback_model": s.fallback_model,
            "min_postings": s.min_postings,
            "batch_size": s.analysis_batch_size,
            "countries": [{"code": c, "name": n, "currency": cur} for c, (n, cur) in ADZUNA_COUNTRIES.items()],
        }

    @app.get("/api/graph")
    def get_graph() -> Dict[str, str]:
        return {"mermaid": GRAPH_DIAGRAM}

    @app.post("/api/visit")
    def record_visit(body: Visit, request: Request) -> Dict[str, str]:
        visits.view(_clean_user(body.user_id), address(request), body.path)
        return {"status": "ok"}

    @app.get("/api/admin/overview")
    def admin_overview(x_admin_token: str = Header(default="")) -> Dict[str, Any]:
        if not settings.admin_token:
            raise HTTPException(404, "Not found.")
        if not hmac.compare_digest(x_admin_token.encode("utf-8"), settings.admin_token.encode("utf-8")):
            raise HTTPException(401, "Wrong admin password.")
        return visits.overview()

    @app.get("/api/health")
    def health() -> Dict[str, str]:
        return {"status": "ok"}

    if static_dir is not None and (static_dir / "index.html").is_file():
        app.mount("/", _SinglePageApp(directory=static_dir, html=True), name="web")

    return app
