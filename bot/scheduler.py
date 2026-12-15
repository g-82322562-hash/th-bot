"""Assigns posts to the next free daily slot."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .config import now_utc


def taken_slots(posts: list[dict]) -> set[str]:
    return {p["scheduled_at"] for p in posts
            if p.get("scheduled_at") and p["status"] in ("queued", "draft", "published")}


def next_free_slot(settings: dict, posts: list[dict], after: datetime | None = None) -> str:
    tz = ZoneInfo(settings.get("timezone", "UTC"))
    times = sorted(settings.get("post_times", ["09:00", "13:00", "20:00"]))
    max_per_day = int(settings.get("max_posts_per_day", len(times)))
    taken = taken_slots(posts)
    start = (after or now_utc()).astimezone(tz)
    day = start.date()
    for _ in range(366):
        used_today = sum(1 for s in taken if datetime.fromisoformat(s).astimezone(tz).date() == day)
        for t in times:
            if used_today >= max_per_day:
                break
            hh, mm = map(int, t.split(":"))
            slot = datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
            if slot <= start + timedelta(minutes=5):
                continue
            iso = slot.astimezone(ZoneInfo("UTC")).isoformat()
            if iso not in taken:
                return iso
        day += timedelta(days=1)
    raise RuntimeError("no free slot within a year")


def local(iso: str, settings: dict) -> str:
    return datetime.fromisoformat(iso).astimezone(ZoneInfo(settings.get("timezone", "UTC"))).strftime("%a %d %b %H:%M")
