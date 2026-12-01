"""Insights on sleep, steps, reading and Duolingo, plus 6- and 8-week forecasts.

Plain-Python statistics on purpose: one user's data is a few thousand rows at most.
Each insight is a "card" tagged with the animal that will say it.
"""

from __future__ import annotations

import hashlib
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from .db import Store
from .settings import Settings

STAGE_TYPICAL = {"deep": (13, 23), "rem": (20, 25)}  # % of sleep, typical adult ranges


# ---------------------------------------------------------------------------------------------- helpers
def fmt_hm(minutes: float | None) -> str:
    if minutes is None:
        return "-"
    minutes = int(round(minutes))
    return f"{minutes // 60}h {minutes % 60:02d}m"


def fmt_k(n: float | None) -> str:
    if n is None:
        return "-"
    return f"{n / 1000:.1f}k" if abs(n) >= 1000 else f"{n:.0f}"


def _mean(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return statistics.fmean(xs) if xs else None


def slope_per_day(points: list[tuple[date, float]]) -> float | None:
    """Least-squares slope (units per day)."""
    if len(points) < 5:
        return None
    x0 = points[0][0]
    xs = [(d - x0).days for d, _ in points]
    ys = [v for _, v in points]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 10:
        return None
    try:
        return statistics.correlation(xs, ys)
    except statistics.StatisticsError:
        return None


def _local_minutes(iso: str, pivot_hour: int) -> float | None:
    """Minutes after ``pivot_hour`` local time, wrapping so 23:30 and 00:30 are 60 minutes apart."""
    try:
        dt = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    m = dt.hour * 60 + dt.minute - pivot_hour * 60
    return m % (24 * 60)


def _hhmm(minutes_after_pivot: float, pivot_hour: int) -> str:
    total = int(round(minutes_after_pivot + pivot_hour * 60)) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def _card(domain: str, companion: str, key: str, title: str, text: str, tone: str = "info", value: Any = None) -> dict[str, Any]:
    return {
        "id": f"{domain}.{key}",
        "domain": domain,
        "companion": companion,
        "title": title,
        "text": text,
        "tone": tone,  # good | warn | info
        "value": value,
    }


def _month_name(key: str) -> str:
    return datetime.strptime(key, "%Y-%m").strftime("%B")


def book_color(book_id: str) -> str:
    h = int(hashlib.md5(book_id.encode()).hexdigest()[:6], 16)
    hue = h % 360
    sat = 45 + (h >> 9) % 30
    light = 34 + (h >> 15) % 22
    return f"hsl({hue}, {sat}%, {light}%)"


# ---------------------------------------------------------------------------------------------- sleep
def sleep_insights(sleep: dict[date, dict[str, Any]], today: date, target_h: float) -> dict[str, Any]:
    days = sorted(sleep)
    last7 = [sleep[d]["minutes"] for d in days if (today - d).days < 7]
    last30 = [sleep[d]["minutes"] for d in days if (today - d).days < 30]
    cards: list[dict[str, Any]] = []
    summary: dict[str, Any] = {"nights": len(days)}
    if not last7:
        return {"summary": summary, "cards": cards}

    avg7, avg30 = _mean(last7), _mean(last30)
    summary.update({"avg7_min": avg7, "avg30_min": avg30, "last_night_min": sleep[days[-1]]["minutes"]})
    delta = (avg7 - avg30) if (avg7 and avg30) else 0
    tone = "good" if avg7 >= target_h * 60 else "warn"
    cards.append(
        _card(
            "sleep",
            "flamingo",
            "average",
            "Weekly sleep",
            f"{fmt_hm(avg7)} a night this week ({'+' if delta >= 0 else '-'}{fmt_hm(abs(delta))} vs your 30-day {fmt_hm(avg30)}).",
            tone,
            round(avg7 / 60, 2),
        )
    )

    debt = sum(max(0.0, target_h * 60 - m) for m in last7)
    summary["debt7_min"] = debt
    if debt >= 60:
        cards.append(
            _card("sleep", "flamingo", "debt", "Sleep debt", f"{fmt_hm(debt)} short of {target_h:g}h nights over the past week.", "warn", round(debt))
        )

    recent = [d for d in days if (today - d).days < 14]
    beds = [_local_minutes(sleep[d]["start"], 18) for d in recent]
    beds = [b for b in beds if b is not None]
    wakes = [_local_minutes(sleep[d]["end"], 0) for d in recent]
    wakes = [w for w in wakes if w is not None]
    if len(beds) >= 5:
        spread = statistics.pstdev(beds)
        typical_bed = statistics.median(beds)
        summary.update({"bedtime_typical": _hhmm(typical_bed, 18), "bedtime_spread_min": round(spread)})
        cards.append(
            _card(
                "sleep",
                "flamingo",
                "consistency",
                "Bedtime rhythm",
                f"You usually turn in around {_hhmm(typical_bed, 18)}, give or take {round(spread)} minutes"
                + (" - beautifully steady." if spread <= 30 else " - a steadier bedtime usually means steadier energy."),
                "good" if spread <= 30 else "warn",
                round(spread),
            )
        )
    if len(wakes) >= 5:
        typical_wake = statistics.median(wakes)
        summary["wake_typical"] = _hhmm(typical_wake, 0)
        # bedtime that gives target sleep plus ~20 min to fall asleep, ending at the usual wake time
        summary["bedtime_hint"] = _hhmm(typical_wake - target_h * 60 - 20, 0)

    staged = [sleep[d] for d in recent if sleep[d].get("deep") is not None and sleep[d]["minutes"] > 0]
    if len(staged) >= 3:
        deep_pct = 100 * sum(s["deep"] for s in staged) / sum(s["minutes"] for s in staged)
        rem_pct = 100 * sum((s.get("rem") or 0) for s in staged) / sum(s["minutes"] for s in staged)
        summary.update({"deep_pct": round(deep_pct, 1), "rem_pct": round(rem_pct, 1)})
        lo_d, hi_d = STAGE_TYPICAL["deep"]
        lo_r, hi_r = STAGE_TYPICAL["rem"]
        in_range = lo_d <= deep_pct <= hi_d and lo_r <= rem_pct <= hi_r
        cards.append(
            _card(
                "sleep",
                "flamingo",
                "stages",
                "Sleep stages",
                f"Deep {deep_pct:.0f}% and REM {rem_pct:.0f}% over two weeks (typical adult ranges ~{lo_d}-{hi_d}% and ~{lo_r}-{hi_r}%).",
                "good" if in_range else "info",
            )
        )

    weekday_mid, weekend_mid = [], []
    for d in recent:
        b = _local_minutes(sleep[d]["start"], 18)
        w = _local_minutes(sleep[d]["end"], 18)
        if b is None or w is None:
            continue
        if w < b:
            w += 24 * 60
        mid = (b + w) / 2
        (weekend_mid if d.weekday() in (5, 6) else weekday_mid).append(mid)
    if weekday_mid and weekend_mid:
        jetlag = abs(statistics.fmean(weekend_mid) - statistics.fmean(weekday_mid))
        summary["social_jetlag_min"] = round(jetlag)
        if jetlag >= 45:
            cards.append(
                _card(
                    "sleep",
                    "flamingo",
                    "jetlag",
                    "Weekend drift",
                    f"Your weekend sleep sits {fmt_hm(jetlag)} later than weekdays - like flying a time zone every Friday.",
                    "warn",
                    round(jetlag),
                )
            )
    return {"summary": summary, "cards": cards}


# ---------------------------------------------------------------------------------------------- steps
def steps_insights(steps: dict[date, int], today: date, target: float) -> dict[str, Any]:
    complete = {d: v for d, v in steps.items() if d < today}  # today is still in progress
    days = sorted(complete)
    cards: list[dict[str, Any]] = []
    summary: dict[str, Any] = {"days": len(days), "today": steps.get(today)}
    if not days:
        return {"summary": summary, "cards": cards}
    last7 = [complete[d] for d in days if (today - d).days <= 7]
    last30 = [complete[d] for d in days if (today - d).days <= 30]
    avg7, avg30 = _mean(last7), _mean(last30)
    summary.update({"avg7": avg7, "avg30": avg30})
    if avg7 and avg30:
        change = 100 * (avg7 - avg30) / avg30
        cards.append(
            _card(
                "steps",
                "fox",
                "average",
                "Weekly steps",
                f"{fmt_k(avg7)} steps a day this week, {abs(change):.0f}% {'above' if change >= 0 else 'below'} your 30-day average.",
                "good" if avg7 >= target else "warn",
                round(avg7),
            )
        )
    series = [(d, float(complete[d])) for d in days if (today - d).days <= 42]
    slope = slope_per_day(series)
    if slope is not None:
        summary["trend_per_week"] = round(slope * 7)
        if abs(slope * 7) >= 150:
            cards.append(
                _card(
                    "steps",
                    "fox",
                    "trend",
                    "Six-week trend",
                    f"Your daily average is {'climbing' if slope > 0 else 'sliding'} by about {abs(slope * 7):.0f} steps a week.",
                    "good" if slope > 0 else "warn",
                    round(slope * 7),
                )
            )
    by_wd: dict[int, list[int]] = defaultdict(list)
    for d in days:
        if (today - d).days <= 84:
            by_wd[d.weekday()].append(complete[d])
    if len(by_wd) == 7:
        means = {wd: statistics.fmean(v) for wd, v in by_wd.items()}
        best = max(means, key=means.get)
        worst = min(means, key=means.get)
        names = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"]
        summary.update({"best_weekday": names[best], "worst_weekday": names[worst]})
        cards.append(
            _card(
                "steps",
                "fox",
                "weekday",
                "Strongest day",
                f"{names[best]} are your big days ({fmt_k(means[best])}); {names[worst]} lag at {fmt_k(means[worst])}.",
                "info",
            )
        )
    met30 = sum(1 for v in last30 if v >= target)
    summary["met_last30"] = met30
    cards.append(
        _card("steps", "fox", "hit_rate", "Goal hit rate", f"You hit {target:,.0f}+ steps on {met30} of the last {len(last30)} days.", "good" if met30 >= 0.7 * len(last30) else "info", met30)
    )
    return {"summary": summary, "cards": cards}


def cross_insights(sleep: dict[date, dict[str, Any]], steps: dict[date, int], today: date, target_h: float) -> list[dict[str, Any]]:
    pairs = [
        (sleep[d]["minutes"] / 60, float(steps[d]))
        for d in sorted(sleep)
        if d in steps and d < today and (today - d).days <= 120
    ]
    cards = []
    r = pearson([p[0] for p in pairs], [p[1] for p in pairs])
    if r is None:
        return cards
    good = [s for h, s in pairs if h >= target_h]
    short = [s for h, s in pairs if h < target_h]
    if len(good) >= 5 and len(short) >= 5:
        lift = 100 * (statistics.fmean(good) - statistics.fmean(short)) / statistics.fmean(short)
        direction = "more" if lift >= 0 else "less"
        cards.append(
            _card(
                "cross",
                "fox" if lift >= 0 else "flamingo",
                "sleep_steps",
                "Sleep -> steps",
                f"After {target_h:g}h+ nights you walk {abs(lift):.0f}% {direction} the next day "
                f"(r={r:.2f} over {len(pairs)} days - a pattern, not proof).",
                "good" if lift > 5 else "info",
                round(lift, 1),
            )
        )
    return cards


# ---------------------------------------------------------------------------------------------- reading
def reading_stats(sessions: list[dict[str, Any]], today: date, months: int = 12) -> dict[str, Any]:
    with_pages = [s for s in sessions if s.get("pages") and s["minutes"] > 0]
    fallback_speed = (
        sum(s["pages"] for s in with_pages) / (sum(s["minutes"] for s in with_pages) / 60) if with_pages else 40.0
    )
    month_keys = []
    y, m = today.year, today.month
    for _ in range(months):
        month_keys.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    month_keys.reverse()

    by_month: dict[str, dict[str, Any]] = {k: {"month": k, "minutes": 0.0, "pages": 0.0, "timed_pages": 0.0, "timed_minutes": 0.0, "days": set(), "books": set()} for k in month_keys}
    books: dict[str, dict[str, Any]] = {}
    estimated = False
    for s in sessions:
        mk = s["day"].strftime("%Y-%m")
        pages = s.get("pages")
        if pages is None:
            pages = s["minutes"] / 60 * fallback_speed
            estimated = True
        b = books.setdefault(
            s["book_id"],
            {
                "id": s["book_id"],
                "title": s.get("title") or s["book_id"],
                "author": s.get("author"),
                "pages": 0.0,
                "minutes": 0.0,
                "first_day": s["day"],
                "last_day": s["day"],
                "months": defaultdict(float),
                "color": book_color(s["book_id"]),
            },
        )
        b["pages"] += pages
        b["minutes"] += s["minutes"]
        b["first_day"] = min(b["first_day"], s["day"])
        b["last_day"] = max(b["last_day"], s["day"])
        b["months"][mk] += pages
        if mk in by_month:
            bm = by_month[mk]
            bm["minutes"] += s["minutes"]
            bm["pages"] += pages
            if s.get("pages"):
                bm["timed_pages"] += s["pages"]
                bm["timed_minutes"] += s["minutes"]
            bm["days"].add(s["day"])
            bm["books"].add(s["book_id"])

    monthly = []
    for k in month_keys:
        bm = by_month[k]
        speed = bm["timed_pages"] / (bm["timed_minutes"] / 60) if bm["timed_minutes"] >= 20 else None
        monthly.append(
            {
                "month": k,
                "minutes": round(bm["minutes"], 1),
                "pages": round(bm["pages"], 1),
                "speed_pph": round(speed, 1) if speed else None,
                "active_days": len(bm["days"]),
                "books": len(bm["books"]),
            }
        )
    speeds = [m["speed_pph"] for m in monthly if m["speed_pph"]]
    baseline_speed = statistics.median(speeds) if speeds else None
    for m in monthly:
        # growth factor drives the wallpaper: >1 when you read faster than your own norm, <1 when slower
        m["speed_factor"] = round(m["speed_pph"] / baseline_speed, 3) if (m["speed_pph"] and baseline_speed) else 1.0

    # momentum = latest month with a measurable pace vs the one before it (early in a month, the
    # current month may have no sessions yet, so we don't let an empty month zero the wall)
    paced = [m for m in monthly if m["speed_pph"]]
    momentum = paced[-1]["speed_pph"] / paced[-2]["speed_pph"] if len(paced) >= 2 else None

    book_list = []
    for b in sorted(books.values(), key=lambda x: x["first_day"]):
        speed = b["pages"] / (b["minutes"] / 60) if b["minutes"] > 0 else None
        book_list.append(
            {
                "id": b["id"],
                "title": b["title"],
                "author": b["author"],
                "pages": round(b["pages"], 1),
                "minutes": round(b["minutes"], 1),
                "speed_pph": round(speed, 1) if speed else None,
                "first_day": b["first_day"].isoformat(),
                "last_day": b["last_day"].isoformat(),
                "months": {k: round(v, 1) for k, v in sorted(b["months"].items())},
                "color": b["color"],
            }
        )
    current = max(sessions, key=lambda s: (s["day"], s.get("start") or ""))["book_id"] if sessions else None
    return {
        "monthly": monthly,
        "books": book_list,
        "current_book": next((b for b in book_list if b["id"] == current), None),
        "baseline_speed_pph": round(baseline_speed, 1) if baseline_speed else None,
        "momentum": round(momentum, 3) if momentum else None,
        "pages_estimated": estimated,
    }


def reading_cards(stats: dict[str, Any], today: date) -> list[dict[str, Any]]:
    cards = []
    monthly = stats["monthly"]
    this_m = monthly[-1]
    paced = [m for m in monthly if m["speed_pph"]]
    if stats.get("momentum") and len(paced) >= 2:
        pct = 100 * (stats["momentum"] - 1)
        cur, prev = paced[-1], paced[-2]
        cards.append(
            _card(
                "reading",
                "stork",
                "speed",
                "Reading pace",
                f"{cur['speed_pph']:.0f} pages/hour in {_month_name(cur['month'])} vs {prev['speed_pph']:.0f} in "
                f"{_month_name(prev['month'])} ({'+' if pct >= 0 else ''}{pct:.0f}%). The book wall {'grows' if pct >= 0 else 'shrinks'} with it.",
                "good" if pct >= 0 else "info",
                round(pct, 1),
            )
        )
    days_in_month = (date(today.year + (today.month == 12), today.month % 12 + 1, 1) - timedelta(days=1)).day
    if this_m["minutes"] > 0:
        projected = this_m["pages"] / today.day * days_in_month
        cards.append(
            _card(
                "reading",
                "stork",
                "month",
                "This month",
                f"{fmt_hm(this_m['minutes'])} and ~{this_m['pages']:.0f} pages so far; on pace for ~{projected:.0f} pages by month-end.",
                "info",
                round(projected),
            )
        )
    if stats.get("current_book"):
        b = stats["current_book"]
        cards.append(
            _card("reading", "stork", "current", "On the nightstand", f"“{b['title']}” - {b['pages']:.0f} pages in, {fmt_hm(b['minutes'])} spent.", "info")
        )
    if stats.get("pages_estimated"):
        cards.append(
            _card("reading", "stork", "estimated", "About page counts", "Some sessions had no page-flip counts, so their pages are estimated from time at your usual speed.", "info")
        )
    return cards


# ---------------------------------------------------------------------------------------------- duolingo
def duolingo_cards(duo: dict[date, dict[str, Any]], today: date) -> list[dict[str, Any]]:
    cards = []
    totals = sorted((d, r["total_xp"]) for d, r in duo.items() if r.get("total_xp") is not None)
    xp_by_day = {d: r["xp"] for d, r in duo.items() if r.get("xp") is not None}
    for (d0, x0), (d1, x1) in zip(totals, totals[1:]):
        if (d1 - d0).days == 1 and d1 not in xp_by_day:
            xp_by_day[d1] = max(0, x1 - x0)
    week = [v for d, v in xp_by_day.items() if (today - d).days < 7]
    if week:
        cards.append(
            _card("duolingo", "parrot", "xp", "XP this week", f"{sum(week):.0f} XP over the last 7 days ({statistics.fmean(week):.0f} a day).", "info", sum(week))
        )
    active30 = sum(1 for d, r in duo.items() if r.get("extended") and (today - d).days < 30)
    if active30:
        cards.append(
            _card("duolingo", "parrot", "active", "Practice days", f"You practised on {active30} of the last 30 days.", "good" if active30 >= 25 else "info", active30)
        )
    return cards


# ---------------------------------------------------------------------------------------------- forecast
def forecast(
    steps: dict[date, int],
    sleep: dict[date, dict[str, Any]],
    reading_sessions: list[dict[str, Any]],
    duo_streak: int,
    duo_done_today: bool,
    today: date,
    weeks: tuple[int, ...] = (6, 8),
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    complete_steps = [(d, float(v)) for d, v in sorted(steps.items()) if d < today and (today - d).days <= 42]
    avg7 = _mean([v for d, v in complete_steps if (today - d).days <= 7])
    s_slope = slope_per_day(complete_steps) or 0.0
    sl = [(d, rec["minutes"] / 60) for d, rec in sorted(sleep.items()) if (today - d).days <= 42]
    sleep7 = _mean([h for d, h in sl if (today - d).days < 7])
    h_slope = slope_per_day(sl) or 0.0
    recent_pages = sum((s.get("pages") or 0) for s in reading_sessions if (today - s["day"]).days < 30)
    for w in weeks:
        days = w * 7
        key = f"{w}w"
        out[key] = {
            "date": (today + timedelta(days=days)).isoformat(),
            # damp trends by half: straight-line extrapolation over two months over-promises
            "steps_avg": round(max(0, avg7 + 0.5 * s_slope * days)) if avg7 else None,
            "sleep_avg_hours": round(min(10, max(3, sleep7 + 0.5 * h_slope * days)), 2) if sleep7 else None,
            "duolingo_streak": duo_streak + days if duo_streak else None,
            "pages_read": round(recent_pages / 30 * days),
        }
    out["basis"] = {
        "steps_avg7": round(avg7) if avg7 else None,
        "steps_trend_per_week": round(s_slope * 7),
        "sleep_avg7_hours": round(sleep7, 2) if sleep7 else None,
        "pages_per_day_30d": round(recent_pages / 30, 1),
        "duolingo_done_today": duo_done_today,
    }
    return out


# ---------------------------------------------------------------------------------------------- assemble
def build_insights(settings: Settings, store: Store, streaks: dict[str, Any] | None = None, today: date | None = None) -> dict[str, Any]:
    today = today or settings.today()
    targets = settings.targets()
    target_h = float(targets.get("sleep_hours", 7.0))
    start = today - timedelta(days=400)
    steps = store.steps_by_day(start, today)
    sleep = store.sleep_by_day(start, today)
    duo = store.duolingo_by_day(start, today)
    sessions = store.reading_sessions(start, today)

    sl = sleep_insights(sleep, today, target_h)
    st = steps_insights(steps, today, float(targets.get("steps", 8000)))
    rd = reading_stats(sessions, today)
    duo_streak = streaks["duolingo"].current if streaks else 0
    duo_done = streaks["duolingo"].done_today if streaks else False

    cards = sl["cards"] + st["cards"] + cross_insights(sleep, steps, today, target_h) + reading_cards(rd, today) + duolingo_cards(duo, today)
    return {
        "generated_at": settings.now().isoformat(timespec="seconds"),
        "cards": cards,
        "sleep": sl["summary"],
        "steps": st["summary"],
        "reading": rd,
        "forecast": forecast(steps, sleep, sessions, duo_streak, duo_done, today),
    }


def daily_series(store: Store, today: date, days: int = 60) -> dict[str, list[dict[str, Any]]]:
    start = today - timedelta(days=days - 1)
    steps = store.steps_by_day(start, today)
    sleep = store.sleep_by_day(start, today)
    duo = store.duolingo_by_day(start, today)
    reading: dict[date, float] = defaultdict(float)
    for s in store.reading_sessions(start, today):
        reading[s["day"]] += s["minutes"]
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        rec = sleep.get(d)
        out.append(
            {
                "day": d.isoformat(),
                "steps": steps.get(d),
                "sleep_hours": round(rec["minutes"] / 60, 2) if rec else None,
                "reading_minutes": round(reading[d], 1) if d in reading else None,
                "duolingo": bool(duo.get(d, {}).get("extended")) if d in duo else None,
            }
        )
    return {"days": out}
