import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .models import Posting

_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_LEGAL_SUFFIXES = {
    "inc", "incorporated", "llc", "llp", "lp", "ltd", "limited", "corp", "corporation",
    "co", "company", "plc", "pvt", "private", "gmbh", "ag", "sa", "bv", "pty",
}


def _norm(text: Optional[str]) -> str:
    return _NON_ALNUM.sub(" ", (text or "").lower()).strip()


def company_key(name: Optional[str]) -> str:
    tokens = _norm(name).split()
    while len(tokens) > 1 and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def dedupe_key(posting: Posting) -> Optional[Tuple[str, str, str]]:
    if not posting.company:
        return None
    return (_norm(posting.title), company_key(posting.company), _norm(posting.location))


def top_employers(postings: List[Posting], limit: int = 5) -> List[Dict[str, Any]]:
    counts: Counter = Counter()
    spellings: Dict[str, Counter] = {}
    for p in postings:
        if p.company:
            key = company_key(p.company)
            counts[key] += 1
            spellings.setdefault(key, Counter())[p.company] += 1
    return [
        {"employer": spellings[key].most_common(1)[0][0], "postings": n}
        for key, n in counts.most_common(limit)
    ]


def merge_postings(existing: List[Posting], new: Iterable[Posting]) -> Tuple[List[Posting], int]:
    merged = list(existing)
    seen_ids = {p.id for p in merged}
    seen_keys = {key for key in (dedupe_key(p) for p in merged) if key}
    added = 0
    for posting in new:
        key = dedupe_key(posting)
        if posting.id in seen_ids or (key and key in seen_keys):
            continue
        merged.append(posting)
        seen_ids.add(posting.id)
        if key:
            seen_keys.add(key)
        added += 1
    return merged, added
