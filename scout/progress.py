from typing import Any, Dict, List


def describe(node: str, update: Dict[str, Any]) -> List[str]:
    lines: List[str] = []
    if node == "intake":
        a = update["assessment"]
        r = a.request
        verdict = "clear" if a.is_clear else "needs clarification"
        place = f"{r.location} ({r.country or '?'})" if a.location_given and "unknown" not in r.location.lower() else "no location yet"
        lines.append(f"intake: {r.role} in {place} -> {verdict}")
        lines += [f"  (memory) {used}" for used in update.get("preferences_used", [])]
    elif node in ("plan_search", "review_plan") and "plan" in update:
        p = update["plan"]
        label = "plan" if node == "plan_search" else "revised plan"
        lines.append(f"{label}: {', '.join(p.title_variants)} | {p.where} | last {p.max_days_old} days | target {p.target_postings}")
    elif node == "search_agent":
        msg = update["messages"][-1]
        for call in getattr(msg, "tool_calls", []) or []:
            a = call["args"]
            lines.append(f"  search '{a.get('keywords')}' in {a.get('location')} (page {a.get('page', 1)})")
    elif node == "run_tools":
        for c in update.get("search_log", []):
            if c.error:
                lines.append(f"    ! '{c.keywords}' p{c.page}: {c.error}")
            else:
                cached = " [cache]" if c.from_cache else ""
                lines.append(f"    '{c.keywords}' p{c.page}: {c.returned} ads, {c.new_unique} new (Adzuna total {c.total_available}){cached}")
    elif node == "check_coverage":
        lines.append(f"coverage: {update['coverage']}")
    elif node == "broaden":
        lines.append(update["notes"][-1])
    elif node == "analyse_batch":
        analyses = update.get("analyses", [])
        lines.append(f"  analysed a batch: {len(analyses)} ads read, {sum(a.relevant for a in analyses)} relevant")
        lines += [f"  ! {n}" for n in update.get("notes", [])]
    elif node == "merge_analysis":
        s = update["stats"]
        lines.append(
            f"analysis: {s.relevant_postings} relevant postings, {len(s.top_skills)} top skills, "
            f"{s.salary_listed.sample_size} employer pay bands"
        )
    elif node == "write_brief":
        b = update["brief"]
        lines.append(f"brief: outlook {b.hiring_outlook.rating}, {len(b.insights)} insights")
    return lines
