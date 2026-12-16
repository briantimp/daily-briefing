"""Podcast chapters from the sentence timings the recorder stores (one script paragraph per story)."""
from __future__ import annotations

from typing import Any


def chapters(b: dict[str, Any]) -> list[dict[str, Any]]:
    """[{start, end, title, story_id}] in playback order, or [] when the episode has no timings.

    The script opens with a welcome, has one paragraph per story in briefing order, and closes with a
    sign-off. If the paragraph count doesn't match that, stories aren't linked (only intro/parts)."""
    pod = b.get("podcast") or {}
    segs = pod.get("segments")
    if not segs:
        return []
    starts: dict[int, float] = {}
    for s in segs:
        starts.setdefault(s["p"], s["start"])
    paras = sorted(starts)
    stories = sorted(b.get("stories", []), key=lambda s: s.get("position") or 99)
    linked = len(paras) == len(stories) + 2
    out = []
    for i, p in enumerate(paras):
        story = stories[i - 1] if linked and 0 < i <= len(stories) else None
        title = ("Welcome and headlines" if i == 0 else "Wrap-up" if linked and i == len(paras) - 1
                 else story["headline"] if story else f"Part {i}")
        out.append({"start": starts[p], "title": title, "story_id": story["id"] if story else None})
    for i, c in enumerate(out):
        c["end"] = out[i + 1]["start"] if i + 1 < len(out) else pod.get("duration_seconds", c["start"])
    return out
