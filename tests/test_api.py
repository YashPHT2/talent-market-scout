import json

from fastapi.testclient import TestClient
from langgraph.store.memory import InMemoryStore

from scout.adzuna import AdzunaClient
from scout.api import create_app
from scout.config import Settings
from scout.graph import Deps
from scout.models import IntakeAssessment, SearchPlan
from scout.tools import make_search_tool

from .fakes import FakeAdzuna, FakeLLM, clear_intake, fresh_jobs, plan, unclear_intake


def make_client(llm: FakeLLM, tmp_path, store=None, checkpoint_db=None, **extra) -> TestClient:
    settings = Settings(
        openrouter_api_key="test", adzuna_app_id="id", adzuna_app_key="key", cache_dir=None,
        checkpoint_db=checkpoint_db, visits_db=None, **extra,
    )
    adzuna = FakeAdzuna(fresh_jobs(40))
    client = AdzunaClient("id", "key", cache_dir=None, transport=adzuna.transport(), sleep=lambda _: None)
    deps = Deps(llm=llm, search_tool=make_search_tool(client), settings=settings)
    app = create_app(deps=deps, store=store if store is not None else InMemoryStore(), runs_dir=tmp_path, static_dir=None)
    return TestClient(app)


def events(response) -> list:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def test_a_clear_run_streams_progress_and_saves_a_brief(tmp_path):
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()]}, queries=[("Data Analyst", "Bangalore")])
    c = make_client(llm, tmp_path)

    stream = events(c.post("/api/runs", json={"request": "Data Analyst, Bangalore"}))

    assert stream[0]["type"] == "run" and stream[-1]["type"] == "done"
    assert {"intake", "search_agent", "run_tools", "analyse_batch", "write_brief"} <= {e.get("node") for e in stream}
    brief_id = stream[-1]["brief_id"]
    detail = c.get(f"/api/briefs/{brief_id}").json()
    assert detail["brief"]["role"] == "Data Analyst" and len(detail["postings"]) == 40
    assert any(item["id"] == brief_id for item in c.get("/api/briefs").json())
    md = c.get(f"/api/briefs/{brief_id}/files/brief.md")
    assert md.status_code == 200 and "# Talent market brief" in md.text
    assert c.get(f"/api/runs/{stream[0]['run_id']}").json()["status"] == "done"


def test_clarifying_questions_pause_and_resume_over_http(tmp_path):
    llm = FakeLLM(
        {IntakeAssessment: [unclear_intake(), clear_intake("Software Engineer", "Austin", "us")], SearchPlan: [plan()]},
        queries=[("Software Engineer", "Austin")],
    )
    c = make_client(llm, tmp_path)

    first = events(c.post("/api/runs", json={"request": "Engineer, Texas"}))
    run_id = first[0]["run_id"]
    assert first[-1]["type"] == "pause" and first[-1]["pause"]["kind"] == "clarification"
    assert len(first[-1]["pause"]["questions"]) == 2
    assert c.get(f"/api/runs/{run_id}").json()["status"] == "paused"

    second = events(c.post(f"/api/runs/{run_id}/resume", json={"answers": ["Software", "Austin"]}))
    assert second[-1]["type"] == "done"
    brief = c.get(f"/api/briefs/{second[-1]['brief_id']}").json()["brief"]
    assert [q["answer"] for q in brief["run_notes"]["questions_asked"]] == ["Software", "Austin"]

    again = c.post(f"/api/runs/{run_id}/resume", json={"answers": []})
    assert again.status_code == 409


def test_plan_review_pause_over_http(tmp_path):
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()]}, queries=[("Data Analyst", "Bangalore")])
    c = make_client(llm, tmp_path)

    first = events(c.post("/api/runs", json={"request": "Data Analyst, Bangalore", "review_plan": True}))
    assert first[-1]["pause"]["kind"] == "plan_review"
    assert first[-1]["pause"]["plan"]["title_variants"] == ["Data Analyst"]

    second = events(c.post(f"/api/runs/{first[0]['run_id']}/resume", json={"feedback": ""}))
    assert second[-1]["type"] == "done"


def test_failures_are_streamed_as_events(tmp_path):
    def broken(messages):
        raise RuntimeError("provider down")

    c = make_client(FakeLLM({IntakeAssessment: [broken]}), tmp_path)
    stream = events(c.post("/api/runs", json={"request": "Data Analyst, Bangalore"}))

    assert stream[-1]["type"] == "error" and "provider down" in stream[-1]["message"]
    assert c.get(f"/api/runs/{stream[0]['run_id']}").json()["status"] == "error"


def test_bad_ids_and_paths_are_rejected(tmp_path):
    c = make_client(FakeLLM({IntakeAssessment: [clear_intake()]}), tmp_path)
    assert c.post("/api/runs/nope/resume", json={}).status_code == 404
    assert c.get("/api/briefs/samples/%2E%2E").status_code == 404
    assert c.get("/api/briefs/samples/%2E%2E/files/brief.json").status_code == 404
    assert c.get("/api/briefs/etc/passwd").status_code == 404
    assert c.get("/api/briefs/samples/1-clear-data-analyst-bangalore/files/secret.txt").status_code == 404
    assert c.post("/api/runs", json={"request": ""}).status_code == 422
    assert c.post("/api/runs", json={"request": "    "}).status_code == 422
    assert c.post("/api/runs", json={"request": "x" * 301}).status_code == 422
    assert c.post("/api/runs/nope/resume", json={"answers": ["a"] * 6}).status_code == 422
    assert c.post("/api/runs/nope/resume", json={"answers": ["x" * 301]}).status_code == 422
    assert c.get("/.env").status_code == 404


def test_preferences_can_be_read_and_forgotten(tmp_path):
    store = InMemoryStore()
    llm = FakeLLM({IntakeAssessment: [clear_intake(pay_period="month")], SearchPlan: [plan()]}, queries=[("Data Analyst", "Bangalore")])
    c = make_client(llm, tmp_path, store=store)

    events(c.post("/api/runs", json={"request": "Data Analyst, Bangalore, monthly", "user_id": "asha"}))
    saved = c.get("/api/preferences", params={"user_id": "asha"}).json()
    assert saved["saved"] and saved["preferences"]["pay_period"] == "month"
    assert saved["preferences"]["usual_country"] == "in"

    c.delete("/api/preferences", params={"user_id": "asha"})
    assert c.get("/api/preferences", params={"user_id": "asha"}).json()["saved"] is False


def test_config_and_graph_endpoints(tmp_path):
    c = make_client(FakeLLM({IntakeAssessment: [clear_intake()]}), tmp_path)
    config = c.get("/api/config").json()
    assert len(config["countries"]) == 19 and config["offline"] is False
    assert "analyse_batch" in c.get("/api/graph").json()["mermaid"]


def test_a_paused_run_survives_a_server_restart(tmp_path):
    db = tmp_path / "checkpoints.db"
    before = make_client(FakeLLM({IntakeAssessment: [unclear_intake()]}), tmp_path, checkpoint_db=db)
    stream = events(before.post("/api/runs", json={"request": "Engineer, Texas", "user_id": "asha"}))
    run_id = stream[0]["run_id"]
    assert stream[-1]["type"] == "pause"

    llm = FakeLLM(
        {IntakeAssessment: [clear_intake("Software Engineer", "Austin", "us")], SearchPlan: [plan(["Software Engineer"], "Austin")]},
        queries=[("Software Engineer", "Austin")],
    )
    after = make_client(llm, tmp_path, checkpoint_db=db)

    saved = after.get(f"/api/runs/{run_id}").json()
    assert saved["status"] == "paused" and saved["request"] == "Engineer, Texas" and saved["user_id"] == "asha"
    assert [q["question"] for q in saved["pause"]["questions"]] == ["Which kind of engineer?", "All of Texas or one city?"]

    resumed = events(after.post(f"/api/runs/{run_id}/resume", json={"answers": ["Software", "Austin"]}))
    assert resumed[-1]["type"] == "done"
    brief = after.get(f"/api/briefs/{resumed[-1]['brief_id']}").json()["brief"]
    assert brief["role"] == "Software Engineer"
    assert [qa["answer"] for qa in brief["run_notes"]["questions_asked"]] == ["Software", "Austin"]


def test_a_finished_run_leaves_nothing_in_the_checkpoint_store(tmp_path):
    db = tmp_path / "checkpoints.db"
    llm = FakeLLM({IntakeAssessment: [clear_intake()], SearchPlan: [plan()]}, queries=[("Data Analyst", "Bangalore")])
    first = make_client(llm, tmp_path, checkpoint_db=db)
    run_id = events(first.post("/api/runs", json={"request": "Data Analyst, Bangalore"}))[0]["run_id"]

    restarted = make_client(FakeLLM({IntakeAssessment: [clear_intake()]}), tmp_path, checkpoint_db=db)

    assert first.get(f"/api/runs/{run_id}").json()["status"] == "done"
    assert restarted.get(f"/api/runs/{run_id}").status_code == 404
    assert restarted.get("/api/runs/never-existed").status_code == 404


def test_the_admin_overview_is_private_and_records_what_visitors_did(tmp_path):
    llm = FakeLLM(
        {IntakeAssessment: [unclear_intake(), clear_intake("Software Engineer", "Austin", "us")], SearchPlan: [plan(["Software Engineer"], "Austin")]},
        queries=[("Software Engineer", "Austin")],
    )
    c = make_client(llm, tmp_path, admin_token="s3cret")

    c.post("/api/visit", json={"user_id": "guest-1", "path": "/"})
    run_id = events(c.post("/api/runs", json={"request": "Engineer, Texas", "user_id": "guest-1"}))[0]["run_id"]
    done = events(c.post(f"/api/runs/{run_id}/resume", json={"answers": ["Software", ""]}))[-1]

    assert c.get("/api/admin/overview").status_code == 401
    assert c.get("/api/admin/overview", headers={"X-Admin-Token": "wrong"}).status_code == 401
    seen = c.get("/api/admin/overview", headers={"X-Admin-Token": "s3cret"}).json()
    assert seen["totals"] == {"page_views": 1, "visitors": 1, "runs": 1, "briefs": 1}
    run = seen["runs"][0]
    assert (run["visitor"], run["request"], run["status"], run["brief_id"]) == ("guest-1", "Engineer, Texas", "done", done["brief_id"])
    assert run["qa"] == [
        {"question": "Which kind of engineer?", "answer": "Software"},
        {"question": "All of Texas or one city?", "answer": "(no answer)"},
    ]
    assert seen["views"][0]["path"] == "/" and "testclient" not in json.dumps(seen)


def test_the_admin_overview_does_not_exist_without_a_password(tmp_path):
    c = make_client(FakeLLM({IntakeAssessment: [clear_intake()]}), tmp_path)

    assert c.get("/api/admin/overview", headers={"X-Admin-Token": ""}).status_code == 404


def test_the_daily_run_limit_stops_new_runs_with_a_clear_message(tmp_path):
    llm = FakeLLM({IntakeAssessment: [unclear_intake()]})
    c = make_client(llm, tmp_path, daily_run_limit=1)

    assert c.post("/api/runs", json={"request": "Engineer, Texas"}).status_code == 200
    blocked = c.post("/api/runs", json={"request": "Engineer, Texas"})
    assert blocked.status_code == 429 and "limit for today" in blocked.json()["detail"]
