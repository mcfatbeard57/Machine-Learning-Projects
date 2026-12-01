"""One place that assembles everything the UI, the MCP server and the animals need."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from . import avatar as avatar_mod
from . import companions as companions_mod
from . import insights as insights_mod
from . import vision as vision_mod
from .connectors import google_health
from .db import Store
from .settings import Settings
from .streaks import all_streaks


def build_state(settings: Settings, store: Store, now: datetime | None = None) -> dict[str, Any]:
    now = now or settings.now()
    today = now.date()
    streaks = all_streaks(settings, store, today=today, now=now)
    insights = insights_mod.build_insights(settings, store, streaks=streaks, today=today)
    sources = store.sources()
    demo = any("demo" in v for v in sources.values())
    vision = vision_mod.vision_board(settings, store, duo_streak=streaks["duolingo"].current, today=today, demo=demo)
    companions = companions_mod.companion_messages(settings, store, streaks, insights, vision, now=now)
    avatar = avatar_mod.avatar_state(settings, store, streaks, now=now)
    return {
        "now": now.isoformat(timespec="seconds"),
        "timezone": str(settings.tz),
        "demo": demo,
        "streaks": {k: s.to_dict() for k, s in streaks.items()},
        "insights": insights,
        "vision": vision,
        "companions": companions,
        "avatar": avatar,
        "profile": {
            "avatar": settings.config.get("avatar", {}),
            "targets": settings.targets(),
            "companion_scale": float(settings.config.get("companions", {}).get("scale", 0.1)),
            "voice": bool(settings.config.get("companions", {}).get("voice", False)),
        },
        "connections": connections(settings, store),
    }


def connections(settings: Settings, store: Store) -> dict[str, Any]:
    gh_status = store.kv_get(google_health.STATUS_KEY) or {}
    duo_latest = store.kv_get("duolingo.latest") or {}
    sync_log = store.kv_get("sync.last") or {}
    return {
        "google_health": {
            "configured": settings.google_configured,
            "connected": google_health.is_connected(store),
            "state": gh_status.get("state", "not_connected"),
            "last_sync": store.kv_get("google_health.last_full_sync"),
        },
        "duolingo": {
            "username_set": bool(settings.duolingo_username),
            "latest": duo_latest,
        },
        "kindle": {"sources": store.sources().get("reading", [])},
        "claude": {"enabled": settings.llm_enabled, "model": settings.anthropic_model if settings.llm_enabled else None},
        "token_required": bool(settings.token),
        "last_sync": sync_log,
    }


def history(settings: Settings, store: Store, days: int = 60) -> dict[str, Any]:
    return insights_mod.daily_series(store, settings.today(), days=days)


def reading_wall(settings: Settings, store: Store) -> dict[str, Any]:
    today = settings.today()
    sessions = store.reading_sessions(today - timedelta(days=3650), today)
    return insights_mod.reading_stats(sessions, today, months=12)
