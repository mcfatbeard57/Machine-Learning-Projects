"""MCP server: lets Claude (Desktop, Code, or any MCP client) read your streaks and insights and
update your avatar, logs and vision board.

* HTTP: served by the main app at ``http://localhost:8000/mcp`` (streamable HTTP).
* stdio: ``python -m habitat.mcp_server`` (or ``docker compose exec -T habitat python -m habitat.mcp_server``).
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from . import actions, service
from .db import get_store
from .settings import get_settings
from .sync import run_all

mcp = MCPServer(
    name="habitat",
    title="Habitat - streaks, sleep, steps, reading",
    instructions=(
        "Personal habit data for ONE user: Fitbit Air steps and sleep (via Google Health), Duolingo streak, "
        "Kindle reading sessions, a 6/8-week vision board and the 3D avatar's current room. Use get_overview "
        "first. Data marked demo=true is synthetic sample data, not the user's - say so if you report it."
    ),
    version="0.1.0",
)


def _ctx():
    return get_settings(), get_store()


@mcp.tool()
def get_overview() -> dict[str, Any]:
    """Streaks, what the avatar is doing, top insights and what each animal companion is saying right now."""
    settings, store = _ctx()
    state = service.build_state(settings, store)
    return {
        "demo": state["demo"],
        "now": state["now"],
        "streaks": {
            k: {"current": v["current"], "best": v["best"], "done_today": v["done_today"], "at_risk": v["at_risk"], "today_value": v["today_value"], "target": v["target"], "unit": v["unit"]}
            for k, v in state["streaks"].items()
        },
        "avatar": {k: state["avatar"][k] for k in ("activity", "room", "label", "source", "next")},
        "insights": [c["text"] for c in state["insights"]["cards"]][:10],
        "vision": state["vision"]["summary"],
        "companions": {c["name"]: c["message"]["text"] for c in state["companions"]},
    }


@mcp.tool()
def get_streaks() -> dict[str, Any]:
    """Current and best streak for steps, sleep, Duolingo and reading, with the last 35 days of history."""
    settings, store = _ctx()
    return service.build_state(settings, store)["streaks"]


@mcp.tool()
def get_insights(domain: str | None = None) -> dict[str, Any]:
    """Insight cards and summaries. domain: sleep | steps | reading | duolingo | cross (omit for all)."""
    settings, store = _ctx()
    ins = service.build_state(settings, store)["insights"]
    cards = [c for c in ins["cards"] if domain is None or c["domain"] == domain]
    return {"cards": cards, "sleep": ins["sleep"], "steps": ins["steps"], "forecast": ins["forecast"]}


@mcp.tool()
def get_history(days: int = 30) -> dict[str, Any]:
    """Day-by-day steps, sleep hours, reading minutes and Duolingo practice for the last N days (max 400)."""
    settings, store = _ctx()
    return service.history(settings, store, days=max(1, min(400, days)))


@mcp.tool()
def get_reading() -> dict[str, Any]:
    """Monthly reading pace (pages/hour), minutes, pages and per-book totals - the data behind the book wall."""
    settings, store = _ctx()
    return service.reading_wall(settings, store)


@mcp.tool()
def get_vision_board() -> dict[str, Any]:
    """Vision-board goals with progress, time elapsed, projection to the end of the 6/8-week window and phase."""
    settings, store = _ctx()
    return service.build_state(settings, store)["vision"]


@mcp.tool()
def set_activity(activity: str, minutes: int = 60, note: str | None = None) -> dict[str, Any]:
    """Move the avatar: sleep | walk | workout | language | reading | vision | work | idle. minutes=0 ends the current one."""
    settings, store = _ctx()
    return actions.set_activity(settings, store, activity, minutes, source="mcp", note=note)


@mcp.tool()
def log_duolingo(streak: int, extended_today: bool = True) -> dict[str, Any]:
    """Record the Duolingo streak as shown in the app."""
    settings, store = _ctx()
    return actions.log_duolingo(settings, store, streak=streak, extended_today=extended_today, source="mcp")


@mcp.tool()
def log_reading(title: str, minutes: float, pages: float | None = None, day: str | None = None, author: str | None = None) -> dict[str, Any]:
    """Log a reading session that isn't on Kindle (paper books, audiobooks). day is YYYY-MM-DD, default today."""
    settings, store = _ctx()
    return actions.log_reading(settings, store, title, minutes, pages=pages, day=day, author=author, source="mcp")


@mcp.tool()
def log_steps(steps: int, day: str | None = None) -> dict[str, Any]:
    """Manually set a day's step count (when the band wasn't worn). day is YYYY-MM-DD, default today."""
    settings, store = _ctx()
    return actions.log_steps(settings, store, steps, day=day, source="mcp")


@mcp.tool()
def add_goal(title: str, metric: str, target: float, horizon_weeks: int = 6, start: str | None = None, color: str | None = None) -> dict[str, Any]:
    """Add a vision-board goal. metric: steps_avg | steps_total | sleep_avg_hours | sleep_nights_on_target |
    duolingo_streak | reading_minutes | pages_read | reading_days | manual. horizon_weeks is usually 6 or 8."""
    settings, store = _ctx()
    return actions.save_goal(settings, store, {"title": title, "metric": metric, "target": target, "horizon_weeks": horizon_weeks, "start": start, "color": color})


@mcp.tool()
def set_goal_progress(goal_id: str, manual_progress: float) -> dict[str, Any]:
    """Set progress (in the goal's own units) for a goal whose metric is 'manual'."""
    settings, store = _ctx()
    return actions.save_goal(settings, store, {"id": goal_id, "manual_progress": manual_progress})


@mcp.tool()
def sync_now() -> dict[str, Any]:
    """Pull fresh data from Google Health and Duolingo and import any Kindle export dropped into data/imports."""
    settings, store = _ctx()
    return run_all(settings, store)


@mcp.resource("habitat://overview")
def overview_resource() -> str:
    """Plain-text overview of today's streaks and insights."""
    data = get_overview()
    lines = [f"Habitat overview ({'DEMO DATA' if data['demo'] else 'real data'}) at {data['now']}"]
    for k, v in data["streaks"].items():
        lines.append(f"- {k}: {v['current']} days (best {v['best']}){' - done today' if v['done_today'] else (' - AT RISK' if v['at_risk'] else '')}")
    lines.append(f"Avatar: {data['avatar']['label']} in the {data['avatar']['room']}")
    lines += [f"* {t}" for t in data["insights"]]
    return "\n".join(lines)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Habitat MCP server")
    parser.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.http:
        mcp.run(transport="streamable-http", host=args.host, port=args.port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
