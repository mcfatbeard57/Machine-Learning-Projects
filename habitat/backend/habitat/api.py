"""HTTP API + static 3D frontend + MCP endpoint, all on one port.

Run locally:  ``uvicorn habitat.api:app --port 8000`` (from ``backend/``)
"""

from __future__ import annotations

import asyncio
import contextlib
import html
import logging
import secrets
import shutil
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field
from starlette.routing import Route

from . import __version__, actions, service
from . import avatar as avatar_mod
from . import vision as vision_mod
from .connectors import google_health, kindle
from .db import get_store
from .demo import ensure_demo
from .mcp_server import mcp
from .settings import get_settings
from .sync import run_all, sync_forever

log = logging.getLogger("habitat")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


# ---------------------------------------------------------------------------------------------- auth
class TokenGate:
    """If HABITAT_TOKEN is set, /api and /mcp need it (Bearer header, X-Habitat-Token, or ?token=).

    Pure ASGI so MCP's streaming responses pass through untouched.
    """

    OPEN_PATHS = ("/api/health", "/api/auth/check")

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        settings = get_settings()
        if scope["type"] != "http" or not settings.token:
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if not (path.startswith("/api") or path.startswith("/mcp") or path == "/auth/google/start") or path in self.OPEN_PATHS:
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        supplied = headers.get("x-habitat-token") or ""
        auth = headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            supplied = auth[7:].strip()
        if not supplied:
            qs = parse_qs(scope.get("query_string", b"").decode())
            supplied = (qs.get("token") or [""])[0]
        if supplied and secrets.compare_digest(supplied, settings.token):
            return await self.app(scope, receive, send)
        response = JSONResponse({"detail": "token required"}, status_code=401)
        await response(scope, receive, send)


# ---------------------------------------------------------------------------------------------- app
def _mcp_security() -> TransportSecuritySettings:
    settings = get_settings()
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*", "host.docker.internal:*"] + [
        h if ":" in h else f"{h}:*" for h in settings.allowed_hosts
    ]
    origins = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"] + [
        f"http://{h}" if ":" in h else f"http://{h}:*" for h in settings.allowed_hosts
    ]
    return TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts, allowed_origins=origins)


class MCPEndpoint:
    """ASGI endpoint for /mcp that always uses the session manager of the current app lifespan."""

    async def __call__(self, scope, receive, send):
        await mcp.session_manager.asgi_app(scope, receive, send)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    store = get_store()
    vision_mod.seed_goals_from_config(settings, store)
    ensure_demo(store, settings.demo_mode, settings.today(), settings.tz)
    task = asyncio.create_task(sync_forever(settings, store))
    # a session manager can only run once, so build a fresh one per lifespan
    mcp.streamable_http_app(streamable_http_path="/mcp", transport_security=_mcp_security())
    async with mcp.session_manager.run():
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="Habitat", version=__version__, lifespan=lifespan)
app.add_middleware(TokenGate)
# MCP at exactly /mcp (a Mount would add a trailing-slash redirect that some MCP clients don't follow for POST)
app.router.routes.append(Route("/mcp", endpoint=MCPEndpoint()))


def _ctx():
    return get_settings(), get_store()


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


# ---------------------------------------------------------------------------------------------- read
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "version": __version__}


@app.get("/api/auth/check")
def auth_check(request: Request) -> dict[str, Any]:
    settings = get_settings()
    if not settings.token:
        return {"token_required": False, "ok": True}
    supplied = request.headers.get("x-habitat-token") or request.query_params.get("token") or ""
    return {"token_required": True, "ok": bool(supplied) and secrets.compare_digest(supplied, settings.token)}


@app.get("/api/state")
def state() -> dict[str, Any]:
    settings, store = _ctx()
    return service.build_state(settings, store)


@app.get("/api/streaks")
def streaks() -> dict[str, Any]:
    settings, store = _ctx()
    return service.build_state(settings, store)["streaks"]


@app.get("/api/insights")
def insights() -> dict[str, Any]:
    settings, store = _ctx()
    return service.build_state(settings, store)["insights"]


@app.get("/api/history")
def history(days: int = 60) -> dict[str, Any]:
    settings, store = _ctx()
    return service.history(settings, store, days=max(1, min(400, days)))


@app.get("/api/reading/wall")
def reading_wall() -> dict[str, Any]:
    settings, store = _ctx()
    return service.reading_wall(settings, store)


@app.get("/api/companions")
def companions() -> list[dict[str, Any]]:
    settings, store = _ctx()
    return service.build_state(settings, store)["companions"]


# ---------------------------------------------------------------------------------------------- avatar / schedule
class ActivityIn(BaseModel):
    activity: str
    minutes: float = 60
    note: str | None = None
    source: str = "phone"


@app.post("/api/activity")
def post_activity(body: ActivityIn) -> dict[str, Any]:
    settings, store = _ctx()
    try:
        return actions.set_activity(settings, store, body.activity, body.minutes, source=body.source[:20], note=body.note)
    except ValueError as exc:
        raise _bad(exc)


@app.get("/api/activity/{activity}")
def get_activity_shortcut(activity: str, minutes: float = 60) -> dict[str, Any]:
    """GET form for the simplest phone automations: /api/activity/reading?minutes=45&token=..."""
    settings, store = _ctx()
    try:
        return actions.set_activity(settings, store, activity, minutes, source="phone")
    except ValueError as exc:
        raise _bad(exc)


@app.get("/api/schedule")
def get_schedule() -> dict[str, Any]:
    settings, store = _ctx()
    return {"schedule": avatar_mod.get_schedule(settings, store), "activities": sorted(avatar_mod.ACTIVITIES)}


class ScheduleIn(BaseModel):
    schedule: list[dict[str, str]]


@app.put("/api/schedule")
def put_schedule(body: ScheduleIn) -> dict[str, Any]:
    settings, store = _ctx()
    try:
        clean = avatar_mod.validate_schedule(body.schedule)
    except (ValueError, KeyError) as exc:
        raise _bad(exc)
    store.kv_set("schedule", clean)
    return {"schedule": clean}


# ---------------------------------------------------------------------------------------------- phone ingest
class DuolingoIn(BaseModel):
    streak: int | None = None
    text: str | None = Field(default=None, description="raw notification text, e.g. 'You extended your streak to 50 days!'")
    extended_today: bool | None = None
    xp_today: int | None = None


@app.post("/api/ingest/duolingo")
def ingest_duolingo(body: DuolingoIn) -> dict[str, Any]:
    settings, store = _ctx()
    try:
        return actions.log_duolingo(settings, store, streak=body.streak, text=body.text, extended_today=body.extended_today, xp_today=body.xp_today)
    except ValueError as exc:
        raise _bad(exc)


class StepsIn(BaseModel):
    steps: int
    day: str | None = None


@app.post("/api/ingest/steps")
def ingest_steps(body: StepsIn) -> dict[str, Any]:
    settings, store = _ctx()
    try:
        return actions.log_steps(settings, store, body.steps, day=body.day)
    except ValueError as exc:
        raise _bad(exc)


class SleepIn(BaseModel):
    hours: float | None = None
    start: str | None = None
    end: str | None = None
    day: str | None = None


@app.post("/api/ingest/sleep")
def ingest_sleep(body: SleepIn) -> dict[str, Any]:
    settings, store = _ctx()
    try:
        return actions.log_sleep(settings, store, hours=body.hours, start=body.start, end=body.end, day=body.day)
    except ValueError as exc:
        raise _bad(exc)


class ReadingIn(BaseModel):
    title: str
    minutes: float
    pages: float | None = None
    day: str | None = None
    author: str | None = None


@app.post("/api/ingest/reading")
def ingest_reading(body: ReadingIn) -> dict[str, Any]:
    settings, store = _ctx()
    try:
        return actions.log_reading(settings, store, body.title, body.minutes, pages=body.pages, day=body.day, author=body.author)
    except ValueError as exc:
        raise _bad(exc)


@app.post("/api/import/kindle")
async def import_kindle(file: UploadFile = File(...)) -> dict[str, Any]:
    settings, store = _ctx()
    suffix = Path(file.filename or "upload.zip").suffix.lower()
    if suffix not in (".zip", ".csv", ".json"):
        raise HTTPException(400, "upload the Amazon export .zip, a ReadingSession .csv, or a date,title,minutes CSV")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"upload{suffix}"
        with path.open("wb") as fh:
            shutil.copyfileobj(file.file, fh)
        result = await asyncio.to_thread(kindle.import_path, store, path, settings.tz)
    if not result.get("ok"):
        raise HTTPException(422, result.get("error"))
    actions.after_real_write(settings, store)
    return result


# ---------------------------------------------------------------------------------------------- goals
class GoalIn(BaseModel):
    id: str | None = None
    title: str | None = None
    metric: str | None = None
    target: float | None = None
    horizon_weeks: int | None = None
    start: str | None = None
    color: str | None = None
    manual_progress: float | None = None
    archived: bool | None = None


@app.get("/api/goals")
def list_goals() -> dict[str, Any]:
    settings, store = _ctx()
    return service.build_state(settings, store)["vision"]


@app.post("/api/goals")
def create_goal(body: GoalIn) -> dict[str, Any]:
    settings, store = _ctx()
    data = body.model_dump()
    if not data.get("id") and not (data.get("title") and data.get("metric")):
        raise HTTPException(400, "title and metric are required")
    try:
        return actions.save_goal(settings, store, data)
    except (ValueError, KeyError) as exc:
        raise _bad(exc)


@app.delete("/api/goals/{goal_id}")
def delete_goal(goal_id: str) -> dict[str, Any]:
    _, store = _ctx()
    if not store.delete_goal(goal_id):
        raise HTTPException(404, "no such goal")
    return {"deleted": goal_id}


# ---------------------------------------------------------------------------------------------- sync / demo
@app.post("/api/sync")
async def sync_now() -> dict[str, Any]:
    settings, store = _ctx()
    return await asyncio.to_thread(run_all, settings, store)


@app.post("/api/demo/clear")
def demo_clear() -> dict[str, Any]:
    _, store = _ctx()
    store.kv_set("demo_dismissed", True)
    return {"removed": store.clear_demo()}


@app.post("/api/demo/restore")
def demo_restore() -> dict[str, Any]:
    settings, store = _ctx()
    store.kv_delete("demo_dismissed")
    store.kv_delete("demo_seeded_for")
    return {"seeded": ensure_demo(store, "on" if not store.has_real_data() else settings.demo_mode, settings.today(), settings.tz)}


# ---------------------------------------------------------------------------------------------- Google OAuth
@app.get("/auth/google/start")
def google_start() -> RedirectResponse:
    settings, store = _ctx()
    if not settings.google_configured:
        raise HTTPException(400, "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env first (see README).")
    return RedirectResponse(google_health.authorization_url(settings, store))


@app.get("/auth/google/callback", response_class=HTMLResponse)
async def google_callback(code: str | None = None, state: str | None = None, error: str | None = None) -> HTMLResponse:
    settings, store = _ctx()
    if error or not code:
        return HTMLResponse(f"<h2>Google Health not connected</h2><p>{html.escape(error or 'no code returned')}</p><a href='/'>Back</a>", status_code=400)
    try:
        await asyncio.to_thread(google_health.handle_callback, settings, store, code, state or "")
    except Exception as exc:
        return HTMLResponse(f"<h2>Google Health connection failed</h2><pre>{html.escape(str(exc)[:500])}</pre><a href='/'>Back</a>", status_code=400)
    asyncio.create_task(asyncio.to_thread(run_all, settings, store))
    return HTMLResponse("<h2>Fitbit Air connected via Google Health.</h2><p>First sync is running.</p><script>setTimeout(()=>location='/',1500)</script>")


@app.post("/api/google/disconnect")
def google_disconnect() -> dict[str, Any]:
    _, store = _ctx()
    google_health.disconnect(store)
    return {"disconnected": True}


# ---------------------------------------------------------------------------------------------- frontend
_static = get_settings().static_dir
if _static.exists():
    app.mount("/", StaticFiles(directory=_static, html=True), name="static")
else:

    @app.get("/", response_class=HTMLResponse)
    def no_frontend() -> str:
        return (
            "<h2>Habitat API is running.</h2><p>The 3D frontend isn't built. Run <code>npm run build</code> in "
            "<code>frontend/</code> or use Docker. API: <a href='/docs'>/docs</a></p>"
        )
