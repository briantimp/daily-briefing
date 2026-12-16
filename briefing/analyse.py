"""Plain-code analysis: coverage (independent / syndicated / repeat) and trend lifecycle."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta
from difflib import SequenceMatcher
from typing import Any

from .common import Story

STOP = set("a an the of to in on for and or with by at from is are was be as its it this that new how why what".split())


def _norm(title: str) -> str:
    words = re.findall(r"[a-z0-9]+", title.lower())
    return " ".join(w for w in words if w not in STOP)


def similar(a: str, b: str) -> bool:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    if SequenceMatcher(None, na, nb).ratio() >= 0.8:
        return True
    sa, sb = set(na.split()), set(nb.split())
    return len(sa & sb) / max(1, len(sa | sb)) >= 0.6


def apply_coverage(stories: list[Story], recent: list[dict[str, str]], tags: dict[str, dict[str, Any]]) -> None:
    """Label each story. Uses the tagger's event matching, plus a title-similarity fallback.

    independent: first report of an event; syndicated: another outlet covering an event
    already in today's list; repeat: an event already reported on an earlier day.
    """
    recent_ids = {r["id"] for r in recent}
    for i, s in enumerate(stories):
        t = tags.get(s.id, {})
        earlier = {x.id for x in stories[:i]}
        if t.get("repeat_of") in recent_ids or any(similar(s.title, r["title"]) for r in recent):
            s.coverage, s.duplicate_of = "repeat", t.get("repeat_of") or None
        elif t.get("same_event_as") in earlier:
            s.coverage, s.duplicate_of = "syndicated", t["same_event_as"]
        else:
            match = next((x for x in stories[:i] if x.coverage == "independent" and similar(s.title, x.title)), None)
            if match:
                s.coverage, s.duplicate_of = "syndicated", match.id


# ---------------------------------------------------------------- trends

RECENT_DAYS = 14


def lifecycle(recent: int, previous: int, earlier: int) -> str:
    """recent = last 14 days, previous = the 14 days before, earlier = before that."""
    if recent and not previous and not earlier:
        return "new"
    if recent and not previous and earlier:
        return "back"
    if not recent and previous:
        return "quiet"
    if recent >= max(2, previous * 1.5):
        return "rising"
    if previous >= 2 and recent <= previous * 0.6:
        return "cooling"
    return "steady"


def compute_trends(briefings: list[dict[str, Any]], day: str) -> dict[str, list[dict[str, Any]]]:
    """Count independent stories per category / product / idea over three windows."""
    d = date.fromisoformat(day)
    r_from = (d - timedelta(days=RECENT_DAYS - 1)).isoformat()
    p_from = (d - timedelta(days=2 * RECENT_DAYS - 1)).isoformat()

    counts: dict[str, dict[str, list[int]]] = {k: defaultdict(lambda: [0, 0, 0]) for k in ("categories", "products", "ideas")}
    last_seen: dict[tuple[str, str], str] = {}
    names: dict[tuple[str, str], str] = {}  # case-folded key -> display name
    for b in briefings:
        bd = b.get("date", "")
        if bd > day:
            continue
        slot = 0 if bd >= r_from else 1 if bd >= p_from else 2
        for s in b.get("all_stories", []):
            if s.get("coverage") != "independent":
                continue  # only independent stories count towards a trend
            items = [("categories", t) for t in s.get("tags", [])]
            items += [("products", p["name"]) for p in s.get("products", [])]
            items += [("ideas", p["name"]) for p in s.get("ideas", [])]
            for kind, name in {(k, n.strip()) for k, n in items if n.strip()}:
                key = name.casefold()
                counts[kind][key][slot] += 1
                names.setdefault((kind, key), name)
                last_seen[(kind, key)] = max(last_seen.get((kind, key), ""), bd)

    out: dict[str, list[dict[str, Any]]] = {}
    for kind, table in counts.items():
        rows = []
        for key, (rec, prev, earl) in table.items():
            rows.append({
                "name": names[(kind, key)], "recent": rec, "previous": prev, "earlier": earl,
                "total": rec + prev + earl, "state": lifecycle(rec, prev, earl),
                "last_seen": last_seen[(kind, key)],
            })
        rows.sort(key=lambda r: (-r["recent"], -r["total"], r["name"].lower()))
        out[kind] = rows
    return out
