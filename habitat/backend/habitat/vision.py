"""Vision board: 6- and 8-week goals measured against your real data.

Each goal gets progress (how far you are), time (how far the window is), a projection to the end of
the window, and a phase - seed, sprout, bloom, harvest - that the 3D board uses to change its visuals.
"""

from __future__ import annotations

import re
import statistics
from datetime import date, timedelta
from typing import Any

from .db import Store
from .settings import Settings

METRICS = {
    "steps_avg": {"label": "avg daily steps", "unit": "steps", "kind": "average"},
    "steps_total": {"label": "total steps", "unit": "steps", "kind": "cumulative"},
    "sleep_avg_hours": {"label": "avg sleep", "unit": "h", "kind": "average"},
    "sleep_nights_on_target": {"label": "nights on target", "unit": "nights", "kind": "cumulative"},
    "duolingo_streak": {"label": "Duolingo streak", "unit": "days", "kind": "streak"},
    "reading_minutes": {"label": "reading time", "unit": "min", "kind": "cumulative"},
    "pages_read": {"label": "pages read", "unit": "pages", "kind": "cumulative"},
    "reading_days": {"label": "reading days", "unit": "days", "kind": "cumulative"},
    "manual": {"label": "progress", "unit": "%", "kind": "manual"},
}

PALETTE = ["#ff8a3d", "#ff5d8f", "#5ad1c9", "#ffd166", "#8f7bff", "#6cc551", "#4aa8ff"]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "goal"


def seed_goals_from_config(settings: Settings, store: Store) -> int:
    """Copy goals from habitat.yaml into the DB (the DB wins once a goal exists, so UI edits stick)."""
    existing = {g["id"] for g in store.list_goals(include_archived=True)}
    added = 0
    today = settings.today()
    for i, g in enumerate(settings.config.get("goals") or []):
        gid = g.get("id") or slugify(g.get("title", f"goal-{i}"))
        if gid in existing:
            continue
        store.upsert_goal(normalize_goal({**g, "id": gid}, today, i))
        added += 1
    return added


def normalize_goal(g: dict[str, Any], today: date, index: int = 0) -> dict[str, Any]:
    metric = g.get("metric", "manual")
    if metric not in METRICS:
        raise ValueError(f"unknown metric {metric!r}; choose one of {sorted(METRICS)}")
    weeks = int(g.get("horizon_weeks") or g.get("weeks") or 6)
    if weeks < 1 or weeks > 52:
        raise ValueError("horizon_weeks must be 1-52")
    start = g.get("start") or today.isoformat()
    if isinstance(start, date):
        start = start.isoformat()
    return {
        "id": g.get("id") or slugify(g["title"]),
        "title": str(g["title"])[:80],
        "metric": metric,
        "target": float(g.get("target") or (100 if metric == "manual" else 1)),
        "horizon_weeks": weeks,
        "start": start,
        "color": g.get("color") or PALETTE[index % len(PALETTE)],
        "manual_progress": g.get("manual_progress"),
        "archived": bool(g.get("archived", False)),
    }


def _phase(progress: float) -> str:
    if progress >= 1:
        return "harvest"
    if progress >= 0.6:
        return "bloom"
    if progress >= 0.25:
        return "sprout"
    return "seed"


def evaluate_goal(goal: dict[str, Any], store: Store, today: date, sleep_target_h: float, duo_streak: int) -> dict[str, Any]:
    start = date.fromisoformat(goal["start"])
    weeks = int(goal["horizon_weeks"])
    end = start + timedelta(days=weeks * 7 - 1)
    total_days = weeks * 7
    elapsed_days = max(0, min(total_days, (today - start).days + 1))
    window_end = min(today, end)
    metric = goal["metric"]
    target = float(goal["target"])
    meta = METRICS[metric]
    value: float | None = None
    projection: float | None = None

    if metric in ("steps_avg", "steps_total"):
        data = {d: v for d, v in store.steps_by_day(start, window_end).items()}
        complete = [v for d, v in data.items() if d < today] or list(data.values())
        if metric == "steps_avg":
            recent = [v for d, v in data.items() if d < today and (today - d).days <= 7] or complete
            value = statistics.fmean(recent) if recent else None
            projection = value
        else:
            value = float(sum(data.values()))
            rate = value / max(1, elapsed_days)
            projection = value + rate * max(0, total_days - elapsed_days)
    elif metric in ("sleep_avg_hours", "sleep_nights_on_target"):
        data = store.sleep_by_day(start, window_end)
        hours = {d: r["minutes"] / 60 for d, r in data.items()}
        if metric == "sleep_avg_hours":
            recent = [h for d, h in hours.items() if (today - d).days < 7] or list(hours.values())
            value = statistics.fmean(recent) if recent else None
            projection = value
        else:
            value = float(sum(1 for h in hours.values() if h >= sleep_target_h))
            rate = value / max(1, elapsed_days)
            projection = value + rate * max(0, total_days - elapsed_days)
    elif metric == "duolingo_streak":
        value = float(duo_streak)
        projection = value + max(0, (end - today).days)
    elif metric in ("reading_minutes", "pages_read", "reading_days"):
        sessions = store.reading_sessions(start, window_end)
        if metric == "reading_minutes":
            value = sum(s["minutes"] for s in sessions)
        elif metric == "pages_read":
            value = sum((s.get("pages") or 0) for s in sessions)
        else:
            value = float(len({s["day"] for s in sessions}))
        rate = value / max(1, elapsed_days)
        projection = value + rate * max(0, total_days - elapsed_days)
    elif metric == "manual":
        value = float(goal.get("manual_progress") or 0)
        projection = value

    progress = min(1.0, (value or 0) / target) if target else 0.0
    projected_progress = min(1.5, (projection or 0) / target) if target else 0.0
    time_fraction = elapsed_days / total_days if total_days else 1.0
    if meta["kind"] == "average":
        on_track = progress >= 0.95 or projected_progress >= 1
    else:
        on_track = progress >= time_fraction * 0.9 or projected_progress >= 1
    phase = _phase(progress)
    status = "upcoming" if today < start else ("finished" if today > end else "active")
    if meta["kind"] == "average" and phase == "harvest" and status == "active":
        phase = "bloom"  # an average at target mid-window is "on pace", not achieved - it still has to hold
    return {
        **goal,
        "metric_label": meta["label"],
        "unit": meta["unit"],
        "end": end.isoformat(),
        "value": round(value, 2) if value is not None else None,
        "progress": round(progress, 3),
        "projection": round(projection, 2) if projection is not None else None,
        "projected_progress": round(projected_progress, 3),
        "time_fraction": round(time_fraction, 3),
        "weeks_total": weeks,
        "weeks_elapsed": round(elapsed_days / 7, 1),
        "days_left": max(0, (end - today).days),
        "status": status,
        "on_track": on_track,
        "phase": phase,
    }


DEMO_SHIFT_DAYS = 19


def vision_board(settings: Settings, store: Store, duo_streak: int, today: date | None = None, demo: bool = False) -> dict[str, Any]:
    """``demo``: while only sample data exists, pretend goals started 19 days ago so the board has something
    to show. Real data switches this off and your real start dates apply."""
    today = today or settings.today()
    sleep_target = float(settings.targets().get("sleep_hours", 7.0))
    goals = []
    for g in store.list_goals():
        if demo:
            g = {**g, "start": (date.fromisoformat(g["start"]) - timedelta(days=DEMO_SHIFT_DAYS)).isoformat()}
        goals.append(evaluate_goal(g, store, today, sleep_target, duo_streak))
    active = [g for g in goals if g["status"] == "active"]
    on_track = sum(1 for g in active if g["on_track"])
    return {
        "goals": goals,
        "metrics": {k: v["label"] for k, v in METRICS.items()},
        "on_track_ratio": round(on_track / len(active), 3) if active else None,
        "summary": f"{on_track} of {len(active)} active goals on track" if active else "No active goals yet",
    }
