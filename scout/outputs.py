import csv
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from .analysis import is_annualised_hourly
from .brief import render_markdown
from .config import PROJECT_ROOT


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "run"


def default_out_dir(state: Dict[str, Any]) -> Path:
    brief = state["brief"]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return PROJECT_ROOT / "runs" / f"{stamp}-{slugify(brief.role + ' ' + brief.location)}"


def write_outputs(state: Dict[str, Any], out_dir: Path) -> Dict[str, Path]:
    brief = state["brief"]
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out_dir / "brief.json",
        "markdown": out_dir / "brief.md",
        "postings": out_dir / "postings.csv",
    }
    paths["json"].write_text(brief.model_dump_json(indent=2), encoding="utf-8")
    paths["markdown"].write_text(render_markdown(brief), encoding="utf-8")

    analyses = {a.posting_id: a for a in state.get("analyses", [])}
    skill_names = state.get("skill_names", {})
    from .analysis import skill_key

    with paths["postings"].open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "id", "title", "company", "location", "created", "salary_min", "salary_max",
                "salary_source", "relevant", "seniority", "work_mode", "skills", "found_by", "url",
            ]
        )
        for p in state.get("postings", []):
            a = analyses.get(p.id)
            if p.salary_min or p.salary_max:
                source = "adzuna_estimate" if p.salary_is_predicted else "employer"
                if is_annualised_hourly(p):
                    source += "_hourly_contract_rate"
            else:
                source = ""
            writer.writerow(
                [
                    p.id, p.title, p.company or "", p.location or "",
                    p.created.date().isoformat() if p.created else "",
                    p.salary_min or "", p.salary_max or "", source,
                    "" if a is None else ("yes" if a.relevant else "no"),
                    a.seniority if a else "", a.work_mode if a else "",
                    "; ".join(skill_names.get(skill_key(s), s) for s in a.skills) if a else "",
                    p.found_by, p.url or "",
                ]
            )
    return paths
