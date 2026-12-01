"""Where is your avatar right now, and what is it doing?

Priority: a live signal (phone, MCP, the UI) beats the daily schedule, which beats "idle".
Mood comes from data: last night's sleep and today's steps change posture and energy in 3D.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any

from .db import Store
from .settings import Settings

ACTIVITIES: dict[str, dict[str, str]] = {
    "sleep": {"room": "bedroom", "label": "Sleeping"},
    "walk": {"room": "gym", "label": "Out walking"},
    "workout": {"room": "gym", "label": "Working out"},
    "language": {"room": "language", "label": "Practising a language"},
    "reading": {"room": "library", "label": "Reading"},
    "vision": {"room": "vision", "label": "Visualising goals"},
    "work": {"room": "studio", "label": "Deep work"},
    "idle": {"room": "studio", "label": "Hanging out"},
}

ALIASES = {
    "duolingo": "language",
    "study": "language",
    "kindle": "reading",
    "read": "reading",
    "run": "workout",
    "gym": "workout",
    "exercise": "workout",
    "steps": "walk",
    "meditate": "vision",
    "plan": "vision",
    "journal": "vision",
    "bed": "sleep",
    "nap": "sleep",
    "focus": "work",
    "relax": "idle",
}

ROOMS = ["bedroom", "studio", "gym", "language", "library", "vision"]


def canonical_activity(name: str) -> str:
    key = (name or "").strip().lower()
    key = ALIASES.get(key, key)
    if key not in ACTIVITIES:
        raise ValueError(f"unknown activity {name!r}; use one of {sorted(ACTIVITIES)} (or aliases {sorted(ALIASES)})")
    return key


def _t(raw: str) -> time:
    hh, mm = (int(x) for x in str(raw).split(":"))
    return time(hh % 24, mm)


def scheduled_activity(schedule: list[dict[str, Any]], now: datetime) -> tuple[str, dict[str, Any] | None]:
    current = now.time()
    for slot in schedule:
        start, end = _t(slot["from"]), _t(slot["to"])
        inside = start <= current < end if start < end else (current >= start or current < end)
        if inside:
            return canonical_activity(slot["activity"]), slot
    return "idle", None


def next_slot(schedule: list[dict[str, Any]], now: datetime) -> dict[str, Any] | None:
    best = None
    for slot in schedule:
        start = _t(slot["from"])
        candidate = datetime.combine(now.date(), start, now.tzinfo)
        if candidate <= now:
            candidate += timedelta(days=1)
        if best is None or candidate < best[0]:
            best = (candidate, slot)
    if not best:
        return None
    return {"activity": canonical_activity(best[1]["activity"]), "at": best[0].isoformat(timespec="minutes")}


def get_schedule(settings: Settings, store: Store) -> list[dict[str, Any]]:
    saved = store.kv_get("schedule")
    return saved if isinstance(saved, list) and saved else list(settings.config.get("schedule") or [])


def validate_schedule(slots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    clean = []
    for slot in slots:
        _t(slot["from"])
        _t(slot["to"])
        clean.append({"from": slot["from"], "to": slot["to"], "activity": canonical_activity(slot["activity"])})
    return clean


def avatar_state(settings: Settings, store: Store, streaks: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    now = now or settings.now()
    schedule = get_schedule(settings, store)
    live = store.current_activity(now)
    if live:
        activity = canonical_activity(live["activity"])
        source = live["source"]
        since, until = live["since"], live["until"]
    else:
        activity, slot = scheduled_activity(schedule, now)
        source = "schedule" if slot else "default"
        since = slot["from"] if slot else None
        until = slot["to"] if slot else None

    targets = settings.targets()
    sleep_streak = streaks.get("sleep")
    steps_streak = streaks.get("steps")
    last_sleep_h = sleep_streak.today_value if sleep_streak else None
    rested = min(1.0, (last_sleep_h or float(targets.get("sleep_hours", 7))) / float(targets.get("sleep_hours", 7)))
    steps_today = steps_streak.today_value if steps_streak else None
    energy = min(1.0, (steps_today or 0) / float(targets.get("steps", 8000)))
    fire = sum(1 for s in streaks.values() if s.done_today)
    return {
        "activity": activity,
        "room": ACTIVITIES[activity]["room"],
        "label": ACTIVITIES[activity]["label"],
        "source": source,
        "since": since,
        "until": until,
        "next": next_slot(schedule, now),
        "mood": {
            "rested": round(rested, 2),
            "energy": round(energy, 2),
            "streaks_done_today": fire,
            "tired": bool(last_sleep_h is not None and last_sleep_h < 6),
        },
        "local_time": now.isoformat(timespec="minutes"),
        "rooms": ROOMS,
    }
