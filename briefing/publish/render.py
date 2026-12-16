"""Jinja environment shared by the site and the email."""
from __future__ import annotations

from datetime import date, datetime, time, timezone
from email.utils import format_datetime
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


def nice_date(iso: str) -> str:
    return date.fromisoformat(iso[:10]).strftime("%a %-d %b %Y")


def short_date(iso: str) -> str:
    return date.fromisoformat(iso[:10]).strftime("%-d %b")


def rfc822(iso: str) -> str:
    return format_datetime(datetime.combine(date.fromisoformat(iso[:10]), time(6, 0), tzinfo=timezone.utc))


def long_date(iso: str) -> str:
    return date.fromisoformat(iso[:10]).strftime("%A %-d %B %Y")


def mmss(seconds: float | None) -> str:
    sec = int(seconds or 0)
    return f"{sec // 60}:{sec % 60:02d}"


LABELS = {"microsoft-365": "Microsoft 365", "sharepoint-onedrive": "SharePoint & OneDrive", "chromeos": "ChromeOS",
          "google-workspace": "Google Workspace", "virtual-desktops": "Virtual desktops", "ai": "AI",
          "llm": "LLMs", "open-source": "Open source"}


def label(tag: str) -> str:
    """A category id as a display label: 'microsoft-365' -> 'Microsoft 365'."""
    return LABELS.get(tag, tag.replace("-", " ").capitalize())


ACTIONS = {"act_now": "Act now", "deadline": "Deadline", "patch": "Patch"}


def action(story: dict) -> str:
    """Badge text for a story's action, with the date for deadlines ('Deadline · 31 Dec')."""
    a = ACTIONS.get(story.get("action") or "", "")
    if a and story.get("due"):
        a += " · " + short_date(story["due"])
    return a


def minutes(seconds: int | None) -> str:
    return f"{round((seconds or 0) / 60)} min" if seconds else ""


@lru_cache
def env() -> Environment:
    e = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html", "xml"]),
                    trim_blocks=True, lstrip_blocks=True)
    e.filters.update(nice_date=nice_date, short_date=short_date, long_date=long_date, rfc822=rfc822,
                     minutes=minutes, mmss=mmss, label=label, action=action)
    return e
