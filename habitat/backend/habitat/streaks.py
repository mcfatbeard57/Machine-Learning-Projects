"""Streak maths shared by every habit.

A day "counts" when its value reaches the target. Today never breaks a streak while it's still in
progress: the current streak runs back from today if today already counts, otherwise from yesterday,
and ``at_risk`` tells the animals to start nagging.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from .db import Store
from .settings import Settings

MILESTONES = [3, 7, 10, 14, 21, 30, 40, 50, 60, 75, 100, 150, 200, 250, 300, 365, 500, 730, 1000]


@dataclass
class Streak:
    key: str
    label: str
    unit: str
    target: float
    current: int
    best: int
    done_today: bool
    at_risk: bool
    today_value: float | None
    last_done: str | None
    broke_yesterday: bool
    milestone: int | None
    next_milestone: int | None
    history: list[dict[str, Any]] = field(default_factory=list)  # last 35 days, oldest first
    source: str | None = None
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_streak(
    values: dict[date, float],
    target: float,
    today: date,
    key: str,
    label: str,
    unit: str,
    history_days: int = 35,
    today_counts_from: str | None = None,
) -> Streak:
    met = {d for d, v in values.items() if v is not None and v >= target}
    done_today = today in met
    anchor = today if done_today else today - timedelta(days=1)
    current = 0
    d = anchor
    while d in met:
        current += 1
        d -= timedelta(days=1)

    best = run = 0
    prev: date | None = None
    for d in sorted(met):
        run = run + 1 if prev is not None and (d - prev).days == 1 else 1
        best = max(best, run)
        prev = d

    yesterday = today - timedelta(days=1)
    broke_yesterday = (not done_today) and yesterday not in met and (yesterday - timedelta(days=1)) in met
    history = []
    for i in range(history_days - 1, -1, -1):
        day = today - timedelta(days=i)
        v = values.get(day)
        history.append({"day": day.isoformat(), "value": v, "met": day in met})
    milestone = current if current in MILESTONES and done_today else None
    next_ms = next((m for m in MILESTONES if m > current), None)
    return Streak(
        key=key,
        label=label,
        unit=unit,
        target=target,
        current=current,
        best=max(best, current),
        done_today=done_today,
        at_risk=(not done_today) and current > 0,
        today_value=values.get(today),
        last_done=max(met).isoformat() if met else None,
        broke_yesterday=broke_yesterday,
        milestone=milestone,
        next_milestone=next_ms,
        history=history,
        note=today_counts_from,
    )


def _source_of(store_sources: dict[str, list[str]], domain: str) -> str | None:
    srcs = [s for s in store_sources.get(domain, []) if not s.endswith("backfill")]
    return ", ".join(srcs) if srcs else None


def all_streaks(settings: Settings, store: Store, today: date | None = None, now: datetime | None = None) -> dict[str, Streak]:
    today = today or settings.today()
    now = now or settings.now()
    targets = settings.targets()
    start = today - timedelta(days=800)
    sources = store.sources()

    steps = {d: float(v) for d, v in store.steps_by_day(start, today).items()}
    steps_streak = compute_streak(steps, float(targets.get("steps", 8000)), today, "steps", "Steps", "steps")
    steps_streak.source = _source_of(sources, "steps")

    sleep_raw = store.sleep_by_day(start, today)
    sleep_hours = {d: rec["minutes"] / 60 for d, rec in sleep_raw.items()}
    sleep_streak = compute_streak(
        sleep_hours, float(targets.get("sleep_hours", 7.0)), today, "sleep", "Sleep", "hours"
    )
    sleep_streak.source = _source_of(sources, "sleep")
    # "today" for sleep is last night. If it hasn't synced yet that's not a broken streak.
    if today not in sleep_hours:
        sleep_streak.at_risk = False
        sleep_streak.note = "last night not synced yet"
    elif now.time() >= time(22, 0):
        sleep_streak.note = "wind-down time: tonight's sleep is tomorrow's streak"

    duo = store.duolingo_by_day(start, today)
    duo_days = {d: 1.0 for d, rec in duo.items() if rec.get("extended")}
    duo_streak = compute_streak(duo_days, 1.0, today, "duolingo", "Duolingo", "days")
    latest = store.kv_get("duolingo.latest")
    if latest and latest.get("day") in (today.isoformat(), (today - timedelta(days=1)).isoformat()):
        # trust Duolingo's own number (it knows about streak freezes, we don't)
        reported = int(latest.get("streak") or 0)
        if latest.get("day") == today.isoformat():
            duo_streak.current = reported
            duo_streak.done_today = bool(latest.get("extended_today"))
            duo_streak.at_risk = (not duo_streak.done_today) and reported > 0
        duo_streak.best = max(duo_streak.best, reported)
    duo_streak.source = _source_of(sources, "duolingo")

    reading = store.reading_sessions(start, today)
    minutes_by_day: dict[date, float] = {}
    for s in reading:
        minutes_by_day[s["day"]] = minutes_by_day.get(s["day"], 0.0) + s["minutes"]
    reading_streak = compute_streak(
        minutes_by_day, float(targets.get("reading_minutes", 10)), today, "reading", "Reading", "minutes"
    )
    reading_streak.source = _source_of(sources, "reading")

    return {s.key: s for s in (steps_streak, sleep_streak, duo_streak, reading_streak)}


def nag_due(settings: Settings, key: str, now: datetime) -> bool:
    """Is it late enough in the day that an unfinished habit deserves a nag?"""
    raw = settings.config.get("nag_after", {}).get(key)
    if not raw:
        return True
    hh, mm = (int(x) for x in str(raw).split(":"))
    return now.time() >= time(hh, mm)
