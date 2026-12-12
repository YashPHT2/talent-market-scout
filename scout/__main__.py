import argparse
import logging
import sys
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from langgraph.types import Command

from .brief import render_markdown
from .config import ConfigError
from .graph import UsageCounter, build_graph, default_deps, graph_mermaid, make_store, run_config
from .outputs import default_out_dir, write_outputs
from .progress import describe
from .state import ScoutContext

log = logging.getLogger("scout")


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="python -m scout", description="Talent Market Scout agent")
    parser.add_argument("request", nargs="?", help='Hiring request, e.g. "Data Analyst, Bangalore"')
    parser.add_argument("--answer", action="append", default=[], help="Answer to a clarifying question, used in order instead of prompting (repeatable).")
    parser.add_argument("--review-plan", action="store_true", help="Pause to approve or edit the search plan before fetching.")
    parser.add_argument("--plan-feedback", default=None, help="Scripted reply to the plan review ('' approves).")
    parser.add_argument("--user", default="default", help="User id for remembered preferences (default: 'default').")
    parser.add_argument("--out", type=Path, default=None, help="Folder for brief.json, brief.md and postings.csv (default: runs/<time>-<role>).")
    parser.add_argument("--quiet", action="store_true", help="Do not print the Markdown brief at the end.")
    parser.add_argument("--graph", action="store_true", help="Print the graph as a Mermaid diagram and exit.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show debug logging.")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    if args.graph:
        print(graph_mermaid())
        return 0

    try:
        deps = default_deps()
    except ConfigError as exc:
        print(f"Setup problem: {exc}", file=sys.stderr)
        return 2

    request = args.request or _ask("Hiring request (e.g. 'Data Analyst, Bangalore'): ")
    if not request:
        print("No hiring request given.", file=sys.stderr)
        return 2

    app = build_graph(deps, store=make_store(deps.settings))
    usage = UsageCounter()
    config = run_config(str(uuid.uuid4()), usage)
    context = ScoutContext(user_id=args.user, usage=usage)
    scripted: Deque[str] = deque(args.answer)
    graph_input: Any = {"raw_request": request, "review_plan": args.review_plan}

    print(f"\nRequest: {request}" + (" (offline: Adzuna cache only)" if deps.settings.cache_only else "") + "\n")
    try:
        while True:
            pause = None
            for chunk in app.stream(graph_input, config, context=context, stream_mode="updates"):
                for node, update in chunk.items():
                    if node == "__interrupt__":
                        pause = update[0].value
                    else:
                        show_progress(node, update or {})
            if pause is None:
                break
            if pause["kind"] == "plan_review":
                graph_input = Command(resume={"feedback": review_plan(pause, args.plan_feedback)})
            else:
                graph_input = Command(resume={"answers": ask_questions(pause, scripted)})
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130
    except Exception as exc:
        log.debug("Run failed", exc_info=True)
        print(f"\nRun failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    state = app.get_state(config).values
    paths = write_outputs(state, args.out or default_out_dir(state))
    if not args.quiet:
        print("\n" + "=" * 72 + "\n")
        print(render_markdown(state["brief"]))
    print("Saved:")
    for kind, path in paths.items():
        print(f"  {kind:9s} {path}")
    return 0


def _ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def ask_questions(pause: Dict[str, Any], scripted: Deque[str]) -> List[str]:
    print(f"\n[paused] I need a bit more detail (round {pause['round']}):")
    answers = []
    for i, q in enumerate(pause["questions"], 1):
        options = q.get("options") or []
        print(f"\n  Q{i}. {q['question']}")
        for j, option in enumerate(options, 1):
            print(f"      {j}) {option}")
        if scripted:
            answer = scripted.popleft()
            print(f"  > {answer}")
        else:
            answer = _ask("  > ")
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            answer = options[int(answer) - 1]
        answers.append(answer)
    print("\n[resuming]\n")
    return answers


def review_plan(pause: Dict[str, Any], scripted: Optional[str]) -> str:
    print("\n[paused] Please review the search plan before I fetch any ads:\n")
    print("  " + pause["text"].replace("\n", "\n  "))
    if scripted is not None:
        print(f"\n  Changes (Enter to approve): {scripted}")
        feedback = scripted
    else:
        feedback = _ask("\n  Changes (Enter to approve): ")
    print("\n[resuming]\n")
    return feedback


def show_progress(node: str, update: Dict[str, Any]) -> None:
    for line in describe(node, update):
        print(line if line.startswith(" ") else f"* {line}")


if __name__ == "__main__":
    sys.exit(main())
