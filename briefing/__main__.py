"""Daily briefings pipeline. Each edition in config.yaml is its own briefing.

    python -m briefing run                 # every edition: gather -> analyse -> write -> publish
    python -m briefing run --edition euc   # one edition
    python -m briefing run --offline       # no Claude calls: placeholder text, for testing the plumbing
    python -m briefing podcast --edition ai --date 2026-12-16   # (re)make one episode
    python -m briefing site                # rebuild the static site from data/ only
"""
from __future__ import annotations

import argparse
import re
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from . import analyse, gather, llm
from .common import Story, briefings_dir, load_briefings, load_config, log, read_json, today, write_json
from .memory import Memory
from .publish import email, podcast, site


def recent_headlines(eid: str, day: str, days: int = 7) -> list[dict[str, str]]:
    """Independent stories from previous days, for repeat detection."""
    rows = []
    for b in load_briefings(eid, limit_days=days + 1):
        if b.get("date", "") >= day:
            continue
        rows += [{"id": s["id"], "title": s["title"]} for s in b.get("all_stories", [])
                 if s.get("coverage") == "independent"]
    return rows


def offline_briefing(ed: dict[str, Any], stories: list[Story], day: str) -> dict[str, Any]:
    picked = [s for s in stories if s.coverage == "independent"][: ed["briefing"]["max_stories"]]
    return {
        "title": f"Offline test run for {day}",
        "tldr": "Generated without Claude: headlines are the source titles and takeaways are feed excerpts.",
        "stories": [{"id": s.id, "headline": s.title, "takeaway": (s.excerpt[:220] + "…") if s.excerpt else ""}
                    for s in picked],
    }


def run(cfg: dict[str, Any], ed: dict[str, Any], args: argparse.Namespace) -> None:
    eid = ed["id"]
    day = args.date or today(cfg)
    path = briefings_dir(eid) / f"{day}.json"
    log.info("\n== %s for %s", ed["title"], day)
    if path.exists() and not args.force:
        log.warning("A briefing for %s already exists; use --force to redo it.", day)
        return

    # gather + memory
    log.info("Gathering sources")
    stories = gather.gather(cfg, ed)
    mem = Memory(eid, ed["memory"], redo_day=day if args.force else None)
    mem.prune(day)
    fresh = mem.filter_new(stories, day, ed)
    log.info("%d items gathered, %d not reported before", len(stories), len(fresh))
    if not fresh:
        log.warning("Nothing new today; stopping without publishing.")
        mem.save()
        return
    fresh.sort(key=lambda s: s.published or "", reverse=True)

    # analyse: tags, entities, coverage
    recent = recent_headlines(eid, day)
    tags: dict[str, dict[str, Any]] = {}
    if not args.offline:
        log.info("Tagging %d stories", len(fresh))
        tags = llm.tag_stories(cfg, ed, fresh, recent)
    for s in fresh:
        t = tags.get(s.id, {})
        s.tags, s.products, s.ideas = t.get("tags", []), t.get("products", []), t.get("ideas", [])
    analyse.apply_coverage(fresh, recent, tags)
    counts = {c: sum(s.coverage == c for s in fresh) for c in ("independent", "syndicated", "repeat")}
    log.info("Coverage: %s", counts)

    # write the briefing
    candidates = [s for s in fresh if s.coverage == "independent"]
    if not candidates:
        log.warning("Only repeats and syndicated copies today; stopping.")
        mem.remember(fresh, day)
        mem.save()
        return
    log.info("Writing briefing from %d candidates", len(candidates))
    brief = offline_briefing(ed, fresh, day) if args.offline else llm.write_briefing(cfg, ed, candidates, day)
    by_id = {s.id: s for s in fresh}
    selected = []
    for pos, item in enumerate(brief["stories"], 1):
        s = by_id.get(item["id"])
        if not s:
            continue  # model returned an unknown id; skip it
        s.headline, s.takeaway, s.position = item["headline"], item["takeaway"], pos
        s.action = item.get("action", "none")
        s.due = item.get("due", "") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", item.get("due", "")) else ""
        selected.append(s)
    order = list(ed["briefing"]["sections"])
    selected.sort(key=lambda s: (order.index(s.group) if s.group in order else 99, s.position))

    record: dict[str, Any] = {
        "edition": eid,
        "date": day,
        "title": brief["title"],
        "tldr": brief["tldr"],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": None if args.offline else cfg["llm"]["model"],
        "sections": ed["briefing"]["sections"],
        "stories": [s.to_dict() for s in selected],
        "all_stories": [s.to_dict() for s in fresh],
        "podcast": None,
    }

    # podcast script + audio
    if cfg["podcast"]["enabled"] and not args.skip_audio:
        try:
            log.info("Writing podcast script")
            script = (" ".join(f"{s.headline}. {s.takeaway}" for s in selected) if args.offline
                      else llm.write_script(cfg, ed, {**record, "stories": brief["stories"]}, selected))
            record["script"] = script
            record["podcast"] = podcast.make_episode(cfg, ed, day, script)
        except Exception as exc:  # the briefing still ships without audio
            log.error("Podcast failed: %s", exc)

    # store: one file per day, then remember what was reported
    write_json(path, record)
    mem.remember(fresh, day)
    mem.save()
    log.info("Stored %s (%d stories)", path.relative_to(path.parents[3]), len(selected))

    # publish
    if cfg["email"]["enabled"] and not args.skip_email:
        try:
            email.send(cfg, ed, record)
        except Exception as exc:
            log.error("Email failed: %s", exc)


def remake_podcast(cfg: dict[str, Any], ed: dict[str, Any], args: argparse.Namespace) -> None:
    """Write the script and record the episode for a briefing that is already stored."""
    day = args.date or today(cfg)
    path = briefings_dir(ed["id"]) / f"{day}.json"
    if not path.exists():
        log.warning("No %s briefing stored for %s", ed["id"], day)
        return
    record = read_json(path, {})
    stories = [Story.from_dict(d) for d in record["stories"]]
    script = record.get("script") if args.reuse_script else None
    if not script:
        log.info("Writing podcast script for %s", ed["title"])
        script = llm.write_script(cfg, ed, record, stories)
        record["script"] = script
        write_json(path, record)  # keep the script even if recording fails
    record["podcast"] = podcast.make_episode(cfg, ed, day, script)
    write_json(path, record)


def main() -> None:
    p = argparse.ArgumentParser(prog="briefing")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the daily pipeline")
    r.add_argument("--edition", action="append", help="only this edition (repeatable); default all")
    r.add_argument("--offline", action="store_true", help="skip Claude; placeholder text")
    r.add_argument("--skip-email", action="store_true")
    r.add_argument("--skip-audio", action="store_true")
    r.add_argument("--force", action="store_true", help="redo a day that already has a briefing")
    r.add_argument("--date", help="override the briefing date (YYYY-MM-DD)")
    sub.add_parser("site", help="rebuild the static site from data/")
    pc = sub.add_parser("podcast", help="(re)make the episode for a stored briefing")
    pc.add_argument("--edition", action="append", help="only this edition (repeatable); default all")
    pc.add_argument("--date", help="briefing date (YYYY-MM-DD), default today")
    pc.add_argument("--reuse-script", action="store_true", help="re-record the stored script without calling Claude")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    cfg = load_config()
    wanted = getattr(args, "edition", None) or list(cfg["editions"])
    unknown = [e for e in wanted if e not in cfg["editions"]]
    if unknown:
        sys.exit(f"Unknown edition(s): {', '.join(unknown)}. Known: {', '.join(cfg['editions'])}")

    failed = False
    for eid in wanted:
        ed = cfg["editions"][eid]
        try:
            if args.cmd == "run":
                run(cfg, ed, args)
            elif args.cmd == "podcast":
                remake_podcast(cfg, ed, args)
        except Exception:  # one edition failing must not stop the others
            log.exception("%s failed", ed["title"])
            failed = True
    site.build(cfg)  # always, so a quiet day still deploys the existing site
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
