"""Duolingo streak.

Two routes in, both optional:

1. Pull - Duolingo's undocumented public profile endpoint (``/2017-06-30/users?username=``).
   No password needed, only your username, and your profile must be public. It is unofficial and can
   change without notice, so failures are logged and the phone route keeps working.
2. Push - your phone POSTs to ``/api/ingest/duolingo`` (iOS Shortcut, Android Tasker/MacroDroid).
   Send ``{"streak": 123}`` or forward the raw notification text and we pull the number out.
"""

from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from typing import Any

import httpx2 as httpx

from ..db import Store
from ..settings import Settings

log = logging.getLogger(__name__)

PROFILE_URL = "https://www.duolingo.com/2017-06-30/users"
FIELDS = "username,streak,streakData,totalXp,currentCourseId"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) Habitat/0.1 (personal streak tracker)"

_STREAK_PATTERNS = [
    re.compile(r"(\d{1,5})[\s-]*day streak", re.I),
    re.compile(r"streak(?: is| of| to| at)?[^\d]{0,12}(\d{1,5})", re.I),
    re.compile(r"(\d{1,5})\s*(?:days?|día|días|jours?|tage|giorni|dias)\b", re.I),
]


EXTENDED_WORDS = re.compile(r"extend|kept|keep going|continued|lesson complete|\U0001F525", re.I)


def parse_streak_text(text: str) -> int | None:
    """Pull a streak length out of notification text such as 'You extended your streak to 123 days!'."""
    for pattern in _STREAK_PATTERNS:
        m = pattern.search(text or "")
        if m:
            return int(m.group(1))
    return None


def parse_profile(payload: dict[str, Any], today: date) -> dict[str, Any] | None:
    users = payload.get("users") if isinstance(payload, dict) else None
    user = users[0] if users else (payload if isinstance(payload, dict) and "streak" in payload else None)
    if not user:
        return None
    streak = user.get("streak")
    current = ((user.get("streakData") or {}).get("currentStreak")) or {}
    if current.get("length") is not None:
        streak = current.get("length")
    end_date = current.get("endDate")
    extended_today = None
    if end_date:
        try:
            extended_today = date.fromisoformat(end_date[:10]) >= today
        except ValueError:
            extended_today = None
    return {
        "streak": int(streak or 0),
        "total_xp": user.get("totalXp"),
        "extended_today": extended_today,
        "start_date": current.get("startDate"),
    }


def record_observation(
    store: Store,
    today: date,
    streak: int,
    source: str,
    extended_today: bool | None = None,
    total_xp: int | None = None,
    xp_today: int | None = None,
) -> dict[str, Any]:
    """Store today's observation and backfill the streak's past days so history/heatmaps are complete."""
    if extended_today is None:
        # The phone only reports after a lesson, and a streak can't grow without one: treat a jump as extended.
        prev = store.duolingo_by_day(today - timedelta(days=1), today - timedelta(days=1)).get(
            today - timedelta(days=1)
        )
        if prev is not None and prev.get("source") == "demo":
            prev = None
        extended_today = prev is None or prev.get("streak") is None or streak > int(prev["streak"] or 0)
    last_done = today if extended_today else today - timedelta(days=1)
    rows = []
    if streak > 0:
        rows.append(
            {
                "day": last_done,
                "streak": streak,
                "total_xp": total_xp,
                "xp": xp_today if extended_today else None,
                "extended": True,
            }
        )
    store.upsert_duolingo(rows, source=source)
    # backfill: every day inside the current streak had a lesson
    backfill = [
        {"day": last_done - timedelta(days=i), "streak": streak - i, "extended": True}
        for i in range(1, min(streak, 400))
    ]
    store.upsert_duolingo(backfill, source=f"{source}_backfill")
    store.kv_set(
        "duolingo.latest",
        {"streak": streak, "extended_today": extended_today, "day": today.isoformat(), "source": source},
    )
    return {"streak": streak, "extended_today": extended_today, "backfilled": len(backfill)}


def sync(settings: Settings, store: Store, http: httpx.Client | None = None) -> dict[str, Any]:
    if not settings.duolingo_username:
        return {"ok": False, "skipped": "DUOLINGO_USERNAME not set"}
    client = http or httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT})
    try:
        resp = client.get(PROFILE_URL, params={"username": settings.duolingo_username, "fields": FIELDS})
        resp.raise_for_status()
        parsed = parse_profile(resp.json(), settings.today())
    except Exception as exc:
        log.warning("Duolingo pull failed: %s", exc)
        return {"ok": False, "error": f"Duolingo profile request failed: {exc}"}
    if not parsed:
        return {"ok": False, "error": "user not found or profile is private"}
    out = record_observation(
        store,
        settings.today(),
        parsed["streak"],
        source="duolingo_api",
        extended_today=parsed["extended_today"],
        total_xp=parsed["total_xp"],
    )
    return {"ok": True, **out}
