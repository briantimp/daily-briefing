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


def minutes(seconds: int | None) -> str:
    return f"{round((seconds or 0) / 60)} min" if seconds else ""


@lru_cache
def env() -> Environment:
    e = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html", "xml"]),
                    trim_blocks=True, lstrip_blocks=True)
    e.filters.update(nice_date=nice_date, short_date=short_date, rfc822=rfc822, minutes=minutes)
    return e
