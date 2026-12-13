import argparse
import logging
import os
import sys
from typing import List, Optional


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python serve.py", description="Talent Market Scout web app")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--offline", action="store_true", help="Serve Adzuna searches from the local cache only.")
    args = parser.parse_args(argv)

    if args.offline:
        os.environ["ADZUNA_CACHE_ONLY"] = "true"

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    import uvicorn

    from .api import FRONTEND_DIST, create_app
    from .config import ConfigError

    try:
        app = create_app()
    except ConfigError as exc:
        print(f"Setup problem: {exc}", file=sys.stderr)
        return 2
    if not (FRONTEND_DIST / "index.html").is_file():
        print("Note: the frontend is not built yet, so only the API is served. "
              "Run `npm install` and `npm run build` in frontend/, or use `npm run dev` there.", file=sys.stderr)
    print(f"Talent Market Scout on http://{args.host}:{args.port}" + ("  (offline: Adzuna cache only)" if args.offline else ""))
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
