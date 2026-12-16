"""Shared config, paths and the Story record."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"   # data/<edition>/briefings/<date>.json and data/<edition>/memory/seen.json
OUT = ROOT / "out"     # build output: site/, audio/, email-<edition>.html

log = logging.getLogger("briefing")


def load_config(path: Path | None = None) -> dict[str, Any]:
    with open(path or ROOT / "config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    for eid, ed in cfg["editions"].items():
        ed["id"] = eid
        ed.setdefault("podcast", {}).setdefault("voice", cfg["podcast"]["voice"])
        ed.setdefault("editor_notes", "")
        ed.setdefault("ink", "#1d3f8f")
    return cfg


def briefings_dir(eid: str) -> Path:
    return DATA / eid / "briefings"


def memory_path(eid: str) -> Path:
    return DATA / eid / "memory" / "seen.json"


def today(cfg: dict[str, Any]) -> str:
    return datetime.now(ZoneInfo(cfg["site"]["timezone"])).date().isoformat()


TRACKING = re.compile(r"^(utm_[a-z]+|fbclid|gclid|mc_[a-z]+|ref|source|cmp|ocid)$")


def url_key(url: str) -> str:
    """Stable id for a URL: drop scheme, www, fragment, tracking parameters and trailing slash.
    Other query parameters are kept (some feeds, like the Microsoft 365 Roadmap, use ?featureid=)."""
    parts = urlsplit(url.strip().lower())
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query) if not TRACKING.match(k)))
    u = re.sub(r"^www\.", "", parts.netloc) + parts.path.rstrip("/") + (f"?{query}" if query else "")
    return hashlib.sha1(u.encode()).hexdigest()[:16]


@dataclass
class Story:
    id: str
    group: str            # source group, e.g. "ai-news"
    source: str           # source id
    source_name: str
    title: str
    url: str
    published: str | None  # ISO timestamp, or None if the source has no date
    excerpt: str = ""      # text from the feed, trimmed
    # Filled in by later stages
    coverage: str = "independent"  # independent | syndicated | repeat
    duplicate_of: str | None = None
    tags: list[str] = field(default_factory=list)
    products: list[dict[str, str]] = field(default_factory=list)  # {name, quote}
    ideas: list[dict[str, str]] = field(default_factory=list)     # {name, quote}
    headline: str = ""
    takeaway: str = ""
    position: int | None = None
    action: str = "none"   # act_now | deadline | patch | none (set by the editor)
    due: str = ""          # YYYY-MM-DD for a deadline, when the story gives one

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Story":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_briefings(eid: str, limit_days: int | None = None) -> list[dict[str, Any]]:
    """All stored briefings of an edition, newest first."""
    files = sorted(briefings_dir(eid).glob("*.json"), reverse=True)
    if limit_days:
        files = files[:limit_days]
    return [read_json(f, {}) for f in files]
