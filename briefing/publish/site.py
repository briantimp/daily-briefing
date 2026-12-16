"""Static site + read-only JSON API + podcast RSS, written to out/site/ for GitHub Pages."""
from __future__ import annotations

import shutil
from collections import Counter
from datetime import date, timedelta
from typing import Any

from .. import analyse
from ..common import OUT, load_briefings, log, write_json
from .chapters import chapters
from .render import env

STATIC = OUT.parent / "briefing" / "static"


def _public(b: dict[str, Any], full: bool = False) -> dict[str, Any]:
    """API shape of a briefing. The list endpoint leaves out the long fields."""
    pod = dict(b["podcast"]) if b.get("podcast") else None
    if pod:
        pod.pop("file", None)
        if not full:
            pod.pop("segments", None)
    out = {k: b.get(k) for k in ("edition", "date", "title", "tldr", "sections", "generated_at")}
    if full and b.get("chapters"):
        out["chapters"] = b["chapters"]
    out["stories"] = b["stories"]
    out["podcast"] = pod
    if full:
        out["all_stories"] = b.get("all_stories", [])
        out["script"] = b.get("script")
    return out


def _daily_counts(briefings: list[dict[str, Any]], latest: str, days: int = 90) -> list[dict[str, Any]]:
    by_day = {b["date"]: b for b in briefings}
    end = date.fromisoformat(latest)
    rows = []
    for i in range(days - 1, -1, -1):
        d = (end - timedelta(days=i)).isoformat()
        b = by_day.get(d)
        c = Counter(s["group"] for s in b.get("all_stories", []) if s.get("coverage") == "independent") if b else Counter()
        rows.append({"date": d, "counts": dict(c), "total": sum(c.values())})
    return rows


def _changing(trends: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Products and ideas with a clear movement, for the "What's changing" panel."""
    rank = {"rising": 0, "new": 1, "back": 2, "cooling": 3}
    rows = [dict(r, kind=k) for k in ("products", "ideas") for r in trends.get(k, [])
            if r["state"] in rank and (r["recent"] >= 2 or r["state"] in ("back", "cooling"))]
    return sorted(rows, key=lambda r: (rank[r["state"]], -r["recent"]))[:12]


def build(cfg: dict[str, Any]) -> None:
    root = OUT / "site"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    shutil.copytree(STATIC, root / "static")
    (root / ".nojekyll").write_text("")

    base = cfg["site"]["base_url"].rstrip("/") + "/"

    def local(url: str, rel: str) -> str:
        """A link to a file this site hosts, made relative so it works before deploy too."""
        return rel + url[len(base):] if url.startswith(base) else url

    editions = list(cfg["editions"].values())
    e = env()

    def page(path: str, template: str, **kw: Any) -> None:
        ctx = dict(cfg=cfg, site=cfg["site"], editions=editions, local=local, rel="../" * path.count("/"))
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(e.get_template(template).render(**ctx, **kw), encoding="utf-8")

    overview = []
    total = 0
    for ed in editions:
        eid = ed["id"]
        briefings = load_briefings(eid)
        total += len(briefings)
        for i, b in enumerate(briefings):
            b["chapters"] = chapters(b)
            b["issue_no"] = len(briefings) - i
        latest = briefings[0] if briefings else None
        overview.append({"ed": ed, "b": latest})
        trends = analyse.compute_trends(briefings[:120], latest["date"]) if latest else {}
        daily = _daily_counts(briefings, latest["date"]) if latest else []
        common = dict(ed=ed, sections=ed["briefing"]["sections"],
                      source_count=sum(len(v) for v in ed["sources"].values()))

        page(f"{eid}/index.html", "index.html", **common, b=latest, earlier=briefings[1:8],
             changing=_changing(trends), daily=daily, peak=max([d["total"] for d in daily] + [1]), page_name="today")
        for i, b in enumerate(briefings):
            page(f"{eid}/briefings/{b['date']}.html", "day.html", **common, b=b, page_name="archive",
                 prev=briefings[i + 1] if i + 1 < len(briefings) else None,
                 next=briefings[i - 1] if i > 0 else None)
        page(f"{eid}/archive.html", "archive.html", **common, briefings=briefings, page_name="archive")
        page(f"{eid}/trends.html", "trends.html", **common, trends=trends, latest=latest, page_name="trends")

        # JSON API
        api = root / "api" / eid
        write_json(api / "news.json", {"edition": eid, "briefings": [_public(b) for b in briefings[:7]]})
        for b in briefings:
            write_json(api / "news" / f"{b['date']}.json", _public(b, full=True))
        write_json(api / "trends.json", {"edition": eid, "date": latest["date"] if latest else None,
                                         "window_days": analyse.RECENT_DAYS, **trends})

        # Podcast feed
        episodes = [b for b in briefings if b.get("podcast")][:60]
        (root / eid / "feed.xml").write_text(
            e.get_template("feed.xml").render(cfg=cfg, site=cfg["site"], ed=ed, episodes=episodes), encoding="utf-8")

    page("index.html", "home.html", overview=overview, page_name="home")
    page("about.html", "about.html", page_name="about")
    write_json(root / "api" / "editions.json", {"editions": [
        {"id": o["ed"]["id"], "title": o["ed"]["title"], "latest": o["b"]["date"] if o["b"] else None,
         "news": f"api/{o['ed']['id']}/news.json", "trends": f"api/{o['ed']['id']}/trends.json",
         "podcast": f"{o['ed']['id']}/feed.xml"} for o in overview]})

    # Locally hosted audio (when no GitHub repo hosts the episodes)
    audio = OUT / "audio"
    if audio.exists():
        shutil.copytree(audio, root / "audio")
    log.info("Site built: out/site (%d editions, %d briefings)", len(editions), total)
