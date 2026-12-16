"""Collect candidate stories from RSS feeds and simple HTML news pages."""
from __future__ import annotations

import calendar
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import unescape
from typing import Any
from urllib.parse import urljoin

import feedparser
import httpx
from bs4 import BeautifulSoup

from .common import Story, log, url_key

UA = "Mozilla/5.0 (compatible; daily-briefing/1.0; +https://github.com)"
# For the few sites that refuse anything that doesn't look like a browser.
BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def _clean(html: str, limit: int = 1200) -> str:
    text = BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", unescape(text))
    return text[:limit]


def _fetch(client: httpx.Client, url: str, timeout: float = 30) -> str:
    r = client.get(url, follow_redirects=True, timeout=timeout)
    r.raise_for_status()
    return r.text


def _mentions(title: str, words: list[str]) -> bool:
    return any(re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", title, re.I) for w in words)


def _matches(src: dict[str, Any], title: str) -> bool:
    """Broad feeds can list `keywords` (title must mention one) and `exclude_keywords`."""
    if src.get("exclude_keywords") and _mentions(title, src["exclude_keywords"]):
        return False
    return not src.get("keywords") or _mentions(title, src["keywords"])


def _from_rss(client: httpx.Client, group: str, src: dict[str, Any], cutoff: datetime, cap: int) -> list[Story]:
    feed = feedparser.parse(_fetch(client, src["url"], src.get("timeout", 30)))
    out: list[Story] = []
    for e in feed.entries[: max(cap * 3, 60)]:
        link = e.get("link")
        if not link or not e.get("title") or not _matches(src, e["title"]):
            continue
        ts = e.get("published_parsed") or e.get("updated_parsed")
        published = datetime.fromtimestamp(calendar.timegm(ts), tz=timezone.utc) if ts else None
        if published and published < cutoff:
            continue
        body = e.get("summary") or ""
        if e.get("content"):
            body = e["content"][0].get("value") or body
        out.append(Story(
            id=url_key(link), group=group, source=src["id"], source_name=src["name"],
            title=_clean(e["title"], 300), url=link,
            published=published.isoformat() if published else None,
            excerpt=_clean(body),
        ))
    return out[:cap]


GENERIC = re.compile(r"^(read|learn|see|find out|discover) (more|now)\b|^more$|^continue reading", re.I)


def _from_html(client: httpx.Client, group: str, src: dict[str, Any], cap: int) -> list[Story]:
    """Scrape a news index page. These have no dates; memory seeding keeps old posts out.
    A card usually links its URL more than once ("Read more" etc.): keep the best title per URL."""
    soup = BeautifulSoup(_fetch(client, src["url"], src.get("timeout", 30)), "html.parser")
    pattern = re.compile(src["link_pattern"])
    best: dict[str, tuple[int, str, str]] = {}  # url -> (quality, title, excerpt)
    order: list[str] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].split("?")[0]
        if not pattern.match(re.sub(r"^https?://[^/]+", "", href)):
            continue
        url = urljoin(src["url"], href)
        heading = a.find(["h1", "h2", "h3", "h4", "h5", "h6"])
        if heading:
            title, quality = heading.get_text(" ", strip=True), 2
        else:
            title, quality = a.get_text(" ", strip=True), 1
        if len(title) < 8 or GENERIC.match(title):
            continue
        para = a.find("p")
        excerpt = _clean(para.get_text(" ", strip=True)) if para else ""
        if url not in best:
            order.append(url)
        if url not in best or quality > best[url][0]:
            best[url] = (quality, title[:300], excerpt)
    return [Story(id=url_key(u), group=group, source=src["id"], source_name=src["name"],
                  title=best[u][1], url=u, published=None, excerpt=best[u][2]) for u in order[:cap]]


def _from_json_index(client: httpx.Client, group: str, src: dict[str, Any], cutoff: datetime, cap: int) -> list[Story]:
    """A site's JSON page index: {"data": [{"path", "title", "description", "lastModified"}]}."""
    data = json.loads(_fetch(client, src["url"], src.get("timeout", 30))).get("data", [])
    pattern = re.compile(src["path_pattern"])
    out: list[Story] = []
    for row in data:
        path, title = row.get("path", ""), row.get("title", "")
        if not pattern.match(path) or not title:
            continue
        ts = int(row.get("lastModified") or 0)
        published = datetime.fromtimestamp(ts, tz=timezone.utc) if ts else None
        if not published or published < cutoff:
            continue
        url = urljoin(src["url"], path)
        out.append(Story(
            id=url_key(url), group=group, source=src["id"], source_name=src["name"],
            title=_clean(title, 300), url=url, published=published.isoformat(),
            excerpt=_clean(row.get("description", "")),
        ))
    out.sort(key=lambda s: s.published or "", reverse=True)
    return out[:cap]


def gather(cfg: dict[str, Any], ed: dict[str, Any]) -> list[Story]:
    g = cfg["gather"]
    cutoff = datetime.now(timezone.utc) - timedelta(hours=g["window_hours"])
    jobs = [(group, src) for group, srcs in ed["sources"].items() for src in srcs]

    def run(job: tuple[str, dict[str, Any]]) -> list[Story]:
        group, src = job
        cap = src.get("max_items", g["max_items_per_source"])
        kind = src.get("type", "rss")
        try:
            with httpx.Client(headers={"User-Agent": BROWSER_UA if src.get("browser_ua") else UA}) as client:
                if kind == "html":
                    items = _from_html(client, group, src, cap)
                elif kind == "json":
                    items = _from_json_index(client, group, src, cutoff, cap)
                else:
                    items = _from_rss(client, group, src, cutoff, cap)
            log.info("  %-16s %3d items", src["id"], len(items))
            return items
        except Exception as exc:  # one broken feed must not stop the run
            log.warning("  %-16s failed: %s", src["id"], exc)
            return []

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run, jobs))
    stories = [s for items in results for s in items]
    # Same URL from two feeds: keep the first.
    unique: dict[str, Story] = {}
    for s in stories:
        unique.setdefault(s.id, s)
    return list(unique.values())
