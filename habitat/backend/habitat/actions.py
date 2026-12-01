"""Write operations shared by the REST API (phone, UI) and the MCP server (Claude)."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta
from typing import Any

from . import avatar as avatar_mod
from . import vision as vision_mod
from .connectors import duolingo
from .db import Store
from .demo import ensure_demo
from .settings import Settings


def after_real_write(settings: Settings, store: Store) -> None:
    """In auto mode the first real row wipes demo data everywhere - no mixing of real and invented numbers."""
    ensure_demo(store, settings.demo_mode, settings.today(), settings.tz)


def _day(value: str | date | None, settings: Settings) -> date:
    if value is None or value == "":
        return settings.today()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def set_activity(settings: Settings, store: Store, activity: str, minutes: float = 60, source: str = "manual", note: str | None = None) -> dict[str, Any]:
    act = avatar_mod.canonical_activity(activity)
    if minutes <= 0:
        store.end_activity(settings.now())
        return {"activity": None, "ended": True}
    minutes = min(float(minutes), 16 * 60)
    return store.add_activity(act, minutes, source=source, note=note, now=settings.now())


def log_duolingo(settings: Settings, store: Store, streak: int | None = None, text: str | None = None, extended_today: bool | None = None, xp_today: int | None = None, source: str = "phone") -> dict[str, Any]:
    if streak is None and text:
        streak = duolingo.parse_streak_text(text)
        if extended_today is None and duolingo.EXTENDED_WORDS.search(text):
            extended_today = True
    if streak is None:
        raise ValueError("send 'streak' (number) or 'text' containing the streak, e.g. 'You extended your streak to 50 days!'")
    if streak < 0 or streak > 20000:
        raise ValueError("streak out of range")
    out = duolingo.record_observation(store, settings.today(), int(streak), source=source, extended_today=extended_today, xp_today=xp_today)
    after_real_write(settings, store)
    return out


def log_steps(settings: Settings, store: Store, steps: int, day: str | date | None = None, source: str = "phone") -> dict[str, Any]:
    d = _day(day, settings)
    if steps < 0 or steps > 200_000:
        raise ValueError("steps out of range")
    store.upsert_steps([(d, int(steps))], source=source)
    after_real_write(settings, store)
    return {"day": d.isoformat(), "steps": int(steps)}


def log_sleep(settings: Settings, store: Store, hours: float | None = None, start: str | None = None, end: str | None = None, day: str | date | None = None, source: str = "phone") -> dict[str, Any]:
    tz = settings.tz
    if start and end:
        s = datetime.fromisoformat(start)
        e = datetime.fromisoformat(end)
        s = s if s.tzinfo else s.replace(tzinfo=tz)
        e = e if e.tzinfo else e.replace(tzinfo=tz)
        minutes = (e - s).total_seconds() / 60 if hours is None else hours * 60
    elif hours is not None:
        d = _day(day, settings)
        e = datetime.combine(d, time(7, 0), tz)
        s = e - timedelta(hours=hours)
        minutes = hours * 60
    else:
        raise ValueError("send 'hours', or 'start' and 'end'")
    if minutes <= 0 or minutes > 20 * 60:
        raise ValueError("sleep duration out of range")
    wake_day = e.astimezone(tz).date()
    sid = "manual-" + hashlib.sha1(f"{wake_day}|{source}".encode()).hexdigest()[:12]
    store.upsert_sleep(
        [{"id": sid, "day": wake_day, "start": s.isoformat(timespec="minutes"), "end": e.isoformat(timespec="minutes"), "minutes_asleep": minutes}],
        source=source,
    )
    after_real_write(settings, store)
    return {"day": wake_day.isoformat(), "hours": round(minutes / 60, 2)}


def log_reading(settings: Settings, store: Store, title: str, minutes: float, pages: float | None = None, day: str | date | None = None, author: str | None = None, source: str = "manual") -> dict[str, Any]:
    if not title.strip():
        raise ValueError("title required")
    if minutes <= 0 or minutes > 16 * 60:
        raise ValueError("minutes out of range")
    d = _day(day, settings)
    book_id = "manual-" + hashlib.sha1(title.strip().lower().encode()).hexdigest()[:12]
    store.upsert_books([{"book_id": book_id, "title": title.strip(), "author": author}], source=source)
    sid = "manual-" + hashlib.sha1(f"{book_id}|{d}|{datetime.now().timestamp()}".encode()).hexdigest()[:16]
    store.upsert_reading([{"id": sid, "book_id": book_id, "day": d, "minutes": minutes, "pages": pages}], source=source)
    after_real_write(settings, store)
    return {"day": d.isoformat(), "title": title.strip(), "minutes": minutes, "pages": pages}


def save_goal(settings: Settings, store: Store, goal: dict[str, Any]) -> dict[str, Any]:
    existing = store.list_goals(include_archived=True)
    index = len(existing)
    if goal.get("id"):
        prev = next((g for g in existing if g["id"] == goal["id"]), None)
        if prev:
            goal = {**prev, **{k: v for k, v in goal.items() if v is not None}}
    if not goal.get("id"):
        base = vision_mod.slugify(goal.get("title", "goal"))
        gid, n = base, 2
        ids = {g["id"] for g in existing}
        while gid in ids:
            gid, n = f"{base}-{n}", n + 1
        goal["id"] = gid
    return store.upsert_goal(vision_mod.normalize_goal(goal, settings.today(), index))
