"""Memory between runs: which URLs were already reported, with a per-group expiry.

Stored as data/memory/seen.json and committed back to the repo by the workflow:
    {"groups": {"ai-news": {"<url key>": ["<first seen>", "<last seen>"], ...}},
     "seeded_sources": [...]}
An entry expires when its source hasn't listed it for the group's number of days.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .common import Story, log, memory_path, read_json, write_json

SEED = "seed"  # first-seen marker for items remembered silently when a source is added


class Memory:
    def __init__(self, eid: str, ttl_days: dict[str, int], redo_day: str | None = None):
        self.path = memory_path(eid)
        self.ttl = ttl_days
        self.redo_day = redo_day  # when redoing a day, items first seen that day count as new
        data = read_json(self.path, {})
        self.groups: dict[str, dict[str, list[str]]] = data.get("groups", {})
        self.seeded: set[str] = set(data.get("seeded_sources", []))

    def prune(self, day: str) -> None:
        d = date.fromisoformat(day)
        for group, seen in self.groups.items():
            keep_from = (d - timedelta(days=self.ttl.get(group, 14))).isoformat()
            self.groups[group] = {k: v for k, v in seen.items() if v[1] >= keep_from}

    def is_seen(self, s: Story) -> bool:
        entry = self.groups.get(s.group, {}).get(s.id)
        return entry is not None and entry[0] != self.redo_day

    def remember(self, stories: list[Story], day: str, first: str | None = None) -> None:
        for s in stories:
            seen = self.groups.setdefault(s.group, {})
            entry = seen.get(s.id)
            seen[s.id] = [entry[0] if entry else (first or day), day]

    def filter_new(self, stories: list[Story], day: str, ed: dict[str, Any]) -> list[Story]:
        """Drop stories reported before. A source seen for the first time is 'seeded':
        its current items are remembered silently, so an undated page doesn't flood day one."""
        html_sources = {src["id"] for srcs in ed["sources"].values() for src in srcs if src.get("type") == "html"}
        fresh: list[Story] = []
        for s in stories:
            if self.is_seen(s):
                # Still listed by its source: keep remembering it, so an undated index
                # page can't resurface an old post once the memory would have expired.
                self.remember([s], day)
                continue
            if s.source in html_sources and s.source not in self.seeded:
                self.remember([s], day, first=SEED)
                continue
            fresh.append(s)
        newly_seeded = {s.source for s in stories if s.source in html_sources} - self.seeded
        if newly_seeded:
            log.info("Seeded memory for %s (their current posts count as already seen)", ", ".join(sorted(newly_seeded)))
            self.seeded |= newly_seeded
        return fresh

    def save(self) -> None:
        write_json(self.path, {"groups": self.groups, "seeded_sources": sorted(self.seeded)})
