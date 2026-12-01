"""Synthetic data so the room is alive before any account is connected.

Every row is written with ``source='demo'`` and the UI shows a DEMO badge while any exists.
Real data for a domain deletes that domain's demo rows automatically (see ``Store.upsert_*``).
"""

from __future__ import annotations

import math
import random
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .db import Store

_ADJ = ["Lantern", "Copper", "Salt", "Quiet", "Ninefold", "Glass", "Paper", "Velvet", "Hollow", "Amber", "Northern", "Sleeping",
        "Borrowed", "Iron", "Little", "Last", "Second", "Winter", "Distant", "Burning", "Silver", "Wild", "Patient", "Lucky"]
_NOUN = ["Atlas", "Orchard", "Harbor", "Meridian", "Signal", "Hours", "Cartographer", "Garden", "Archive", "Tide", "Lighthouse",
         "Engine", "Machine", "Kingdom", "Weather", "Library", "Sparrow", "River", "Equation", "Choir", "Compass", "Moon"]
_AUTHORS = ["M. Okafor", "J. Varga", "R. Lindqvist", "S. Ibarra", "T. Achebe-Ross", "K. Mori", "L. Brandt", "A. Szabo", "N. Haddad", "P. Quint"]


def _demo_books(rng: random.Random, n: int = 26) -> list[tuple[str, str, str, int]]:
    """Invented titles (never real books) with a realistic spread of lengths."""
    books, used = [], set()
    while len(books) < n:
        title = f"The {rng.choice(_ADJ)} {rng.choice(_NOUN)}"
        if title in used:
            continue
        used.add(title)
        length = int(rng.choice([140, 180, 220, 260, 300, 340, 380, 420, 520, 640]) * rng.uniform(0.85, 1.15))
        books.append((f"demo-{len(books):02d}", title, rng.choice(_AUTHORS), length))
    return books



def seed_demo(store: Store, today: date, tz: ZoneInfo, days: int = 150, seed: int = 7) -> dict[str, int]:
    rng = random.Random(seed)
    start = today - timedelta(days=days - 1)
    all_days = [start + timedelta(days=i) for i in range(days)]

    # --- steps: weekly rhythm, slow upward trend, the odd lazy day; current run of goal days
    steps_rows = []
    for i, d in enumerate(all_days):
        weekday_boost = {5: 2600, 6: 1200, 0: -600}.get(d.weekday(), 0)
        trend = 1400 * i / days
        base = 7000 + weekday_boost + trend + rng.gauss(0, 1500)
        if rng.random() < 0.06:
            base *= 0.45
        if (today - d).days < 12:
            base = max(base, 8300 + rng.random() * 3500)
        if d == today:
            now_frac = 0.62  # partial day
            base *= now_frac
        steps_rows.append((d, int(max(800, base))))
    store.upsert_steps(steps_rows, source="demo")

    # --- sleep: bedtime around 23:20, wake around 07:00, weekend drift
    sleep_rows = []
    for d in all_days:
        weekend = d.weekday() in (5, 6)
        bedtime = datetime.combine(d - timedelta(days=1), time(23, 20), tz) + timedelta(
            minutes=rng.gauss(35 if weekend else 0, 28)
        )
        duration = rng.gauss(7.25 if weekend else 6.95, 0.55)
        if (today - d).days < 6:
            duration = max(duration, 7.05 + rng.random() * 0.6)
        duration = min(max(duration, 4.6), 9.4)
        awake = rng.uniform(18, 48)
        wake = bedtime + timedelta(hours=duration, minutes=awake)
        asleep_min = duration * 60
        deep = asleep_min * rng.uniform(0.13, 0.21)
        rem = asleep_min * rng.uniform(0.18, 0.25)
        light = asleep_min - deep - rem
        sleep_rows.append(
            {
                "id": f"demo-sleep-{d.isoformat()}",
                "day": d,
                "start": bedtime.isoformat(timespec="minutes"),
                "end": wake.isoformat(timespec="minutes"),
                "minutes_asleep": round(asleep_min, 1),
                "minutes_awake": round(awake, 1),
                "deep": round(deep, 1),
                "light": round(light, 1),
                "rem": round(rem, 1),
            }
        )
    store.upsert_sleep(sleep_rows, source="demo")

    # --- duolingo: 47-day streak, not yet extended today
    duo_rows = []
    streak_len = 47
    total_xp = 18_400
    for d in all_days:
        offset = (today - d).days
        if d == today:
            continue
        in_streak = offset <= streak_len
        if not in_streak and rng.random() < 0.35:
            continue
        xp = int(rng.uniform(10, 70))
        total_xp += xp
        duo_rows.append(
            {
                "day": d,
                "streak": streak_len - offset + 1 if in_streak else None,
                "total_xp": total_xp,
                "xp": xp,
                "extended": True,
            }
        )
    store.upsert_duolingo(duo_rows, source="demo")

    # --- reading: a year of history so the book wall has something to show; pace changes month to month
    books = _demo_books(rng)
    store.upsert_books([{"book_id": b, "title": t, "author": a} for b, t, a, _ in books], source="demo")
    reading_rows = []
    book_idx, pages_into_book = 0, 0.0
    abandon_at = {i: rng.uniform(40, 110) for i in range(len(books)) if rng.random() < 0.15}
    year_start = today - timedelta(days=364)
    for i in range(365):
        d = year_start + timedelta(days=i)
        offset = (today - d).days
        if d == today or book_idx >= len(books):
            continue
        if not rng.random() < (0.93 if offset < 10 else 0.74):
            continue
        month_wave = 6 * math.sin((d.year * 12 + d.month) / 1.9)
        speed = 36 + month_wave + (i / 365) * 8 + rng.gauss(0, 2.5)  # pages per hour
        minutes = max(6.0, rng.gauss(34, 15))
        pages = speed * minutes / 60
        book_id, _, _, length = books[book_idx]
        start_dt = datetime.combine(d, time(21, 40), tz) + timedelta(minutes=rng.gauss(0, 30))
        reading_rows.append(
            {
                "id": f"demo-read-{d.isoformat()}",
                "book_id": book_id,
                "day": d,
                "start": start_dt.isoformat(timespec="minutes"),
                "end": (start_dt + timedelta(minutes=minutes)).isoformat(timespec="minutes"),
                "minutes": round(minutes, 1),
                "pages": round(pages, 1),
            }
        )
        pages_into_book += pages
        if pages_into_book >= abandon_at.get(book_idx, length):
            book_idx += 1
            pages_into_book = 0
    store.upsert_reading(reading_rows, source="demo")

    return {
        "steps": len(steps_rows),
        "sleep": len(sleep_rows),
        "duolingo": len(duo_rows),
        "reading": len(reading_rows),
    }


def ensure_demo(store: Store, mode: str, today: date, tz: ZoneInfo) -> bool:
    """Keep demo data present and fresh only while it is wanted.

    * ``off``  - never show demo data.
    * ``auto`` - demo data only while no real data exists at all; the first real row wipes it everywhere,
      so you never see a mix of your numbers and invented ones.
    * ``on``   - always demo (useful for screenshots).

    Demo data is re-seeded daily so streaks don't silently "break" while you're still trying it out.
    """
    if mode == "off" or (mode == "auto" and (store.has_real_data() or store.kv_get("demo_dismissed"))):
        store.clear_demo()
        return False
    stale = store.kv_get("demo_seeded_for") != today.isoformat()
    if store.is_empty() or stale:
        store.clear_demo()
        seed_demo(store, today, tz)
        store.kv_set("demo_seeded_for", today.isoformat())
        return True
    return False
