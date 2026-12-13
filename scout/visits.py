import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class VisitLog:
    def __init__(self, path: Optional[Path], salt: str = "") -> None:
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path) if path is not None else ":memory:", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._salt = salt
        with self._lock, self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS views (id INTEGER PRIMARY KEY, at TEXT, visitor TEXT, network TEXT, path TEXT)"
            )
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, started TEXT, finished TEXT, visitor TEXT, "
                "network TEXT, request TEXT, status TEXT, brief_id TEXT, error TEXT, qa TEXT)"
            )

    def network(self, address: Optional[str]) -> str:
        if not address:
            return ""
        return hashlib.sha256(f"{self._salt}|{address}".encode("utf-8")).hexdigest()[:10]

    def view(self, visitor: str, address: Optional[str], path: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO views (at, visitor, network, path) VALUES (?, ?, ?, ?)",
                (_now(), visitor[:64], self.network(address), path[:200]),
            )

    def run_started(self, run_id: str, visitor: str, address: Optional[str], request: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO runs (run_id, started, visitor, network, request, status, qa) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run_id, _now(), visitor[:64], self.network(address), request[:300], "running", "[]"),
            )

    def run_update(self, run_id: str, status: str, brief_id: Optional[str] = None, error: Optional[str] = None) -> None:
        finished = _now() if status in ("done", "error") else None
        with self._lock, self._db:
            self._db.execute(
                "UPDATE runs SET status = ?, brief_id = COALESCE(?, brief_id), error = ?, finished = COALESCE(?, finished) WHERE run_id = ?",
                (status, brief_id, (error or "")[:500] or None, finished, run_id),
            )

    def run_answered(self, run_id: str, exchange: List[Dict[str, str]]) -> None:
        with self._lock, self._db:
            row = self._db.execute("SELECT qa FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is None:
                return
            qa = json.loads(row["qa"] or "[]") + exchange
            self._db.execute("UPDATE runs SET qa = ? WHERE run_id = ?", (json.dumps(qa), run_id))

    def runs_today(self) -> int:
        today = datetime.now(timezone.utc).date().isoformat()
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM runs WHERE started >= ?", (today,)).fetchone()[0]

    def overview(self, limit: int = 200) -> Dict[str, Any]:
        with self._lock:
            runs = [dict(r) for r in self._db.execute("SELECT * FROM runs ORDER BY started DESC LIMIT ?", (limit,))]
            views = [dict(r) for r in self._db.execute("SELECT at, visitor, network, path FROM views ORDER BY id DESC LIMIT ?", (limit,))]
            totals = {
                "page_views": self._db.execute("SELECT COUNT(*) FROM views").fetchone()[0],
                "visitors": self._db.execute(
                    "SELECT COUNT(*) FROM (SELECT visitor FROM views UNION SELECT visitor FROM runs)"
                ).fetchone()[0],
                "runs": self._db.execute("SELECT COUNT(*) FROM runs").fetchone()[0],
                "briefs": self._db.execute("SELECT COUNT(*) FROM runs WHERE status = 'done'").fetchone()[0],
            }
        for run in runs:
            run["qa"] = json.loads(run.get("qa") or "[]")
        return {"totals": totals, "runs": runs, "views": views}
