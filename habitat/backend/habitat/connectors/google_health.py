"""Google Health API client - where Fitbit Air data lives.

The legacy Fitbit Web API was retired in autumn 2026; every Fitbit device (Fitbit Air included) now
reports through the Google Health API (``https://health.googleapis.com/v4``) with Google OAuth 2.0.

What we use:
  * steps  - ``POST users/me/dataTypes/steps/dataPoints:dailyRollUp`` (civil-day totals, ``steps.countSum``)
  * sleep  - ``GET  users/me/dataTypes/sleep/dataPoints:reconcile`` filtered on
             ``sleep.interval.civil_end_time`` (start-time filters are rejected for sleep), falling back
             to the plain ``dataPoints`` list.

The API is young and its JSON has shifted between betas, so parsing is deliberately tolerant: values are
located by key search rather than fixed paths. ``python -m habitat.cli google-probe`` dumps raw responses
so you can check them against your own account.

Personal use: create an OAuth client in your own Google Cloud project, keep the consent screen in
"Testing" and add yourself as a test user. Google expires refresh tokens of Testing-mode apps after
7 days, so the UI shows a "Reconnect" button when that happens.
"""

from __future__ import annotations

import logging
import secrets
import time as _time
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx2 as httpx

from ..db import Store
from ..settings import Settings

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API_BASE = "https://health.googleapis.com/v4"
SCOPES = [
    "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly",
    "https://www.googleapis.com/auth/googlehealth.sleep.readonly",
]
SOURCE = "google_health"
MAX_ROLLUP_DAYS = 90  # documented limit for steps rollups

TOKEN_KEY = "google_health.token"
STATE_KEY = "google_health.oauth_state"
STATUS_KEY = "google_health.status"


class ReauthRequired(RuntimeError):
    pass


# ---------------------------------------------------------------------------------------------- OAuth
def authorization_url(settings: Settings, store: Store) -> str:
    state = secrets.token_urlsafe(24)
    store.kv_set(STATE_KEY, {"state": state, "ts": _time.time()})
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def handle_callback(settings: Settings, store: Store, code: str, state: str) -> None:
    saved = store.kv_get(STATE_KEY) or {}
    if not saved or not secrets.compare_digest(str(saved.get("state", "")), state or ""):
        raise PermissionError("OAuth state mismatch - start the connection again from the app.")
    if _time.time() - float(saved.get("ts", 0)) > 900:
        raise PermissionError("OAuth attempt expired - start again.")
    store.kv_delete(STATE_KEY)
    resp = httpx.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": settings.google_redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    resp.raise_for_status()
    _save_token(store, resp.json())
    store.kv_set(STATUS_KEY, {"state": "connected", "at": datetime.now().astimezone().isoformat()})


def _save_token(store: Store, payload: dict[str, Any]) -> dict[str, Any]:
    token = store.kv_get(TOKEN_KEY) or {}
    token["access_token"] = payload["access_token"]
    token["expires_at"] = _time.time() + float(payload.get("expires_in", 3600)) - 60
    if payload.get("refresh_token"):
        token["refresh_token"] = payload["refresh_token"]
    if payload.get("scope"):
        token["scope"] = payload["scope"]
    store.kv_set(TOKEN_KEY, token)
    return token


def is_connected(store: Store) -> bool:
    token = store.kv_get(TOKEN_KEY) or {}
    return bool(token.get("refresh_token") or token.get("access_token"))


def disconnect(store: Store) -> None:
    store.kv_delete(TOKEN_KEY)
    store.kv_set(STATUS_KEY, {"state": "disconnected"})


# ---------------------------------------------------------------------------------------------- client
class GoogleHealthClient:
    def __init__(self, settings: Settings, store: Store, http: httpx.Client | None = None):
        self.settings = settings
        self.store = store
        self.http = http or httpx.Client(timeout=45)

    def _access_token(self) -> str:
        token = self.store.kv_get(TOKEN_KEY) or {}
        if token.get("access_token") and _time.time() < float(token.get("expires_at", 0)):
            return token["access_token"]
        if not token.get("refresh_token"):
            raise ReauthRequired("Not connected to Google Health.")
        resp = self.http.post(
            TOKEN_URL,
            data={
                "client_id": self.settings.google_client_id,
                "client_secret": self.settings.google_client_secret,
                "refresh_token": token["refresh_token"],
                "grant_type": "refresh_token",
            },
        )
        if resp.status_code in (400, 401):
            # invalid_grant: revoked, or the 7-day expiry of Testing-mode OAuth apps
            self.store.kv_set(STATUS_KEY, {"state": "reauth_required", "detail": resp.text[:300]})
            raise ReauthRequired("Google refused the refresh token - reconnect Google Health.")
        resp.raise_for_status()
        return _save_token(self.store, resp.json())["access_token"]

    def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        url = path if path.startswith("http") else f"{API_BASE}/{path.lstrip('/')}"
        for attempt in range(2):
            headers = {"Authorization": f"Bearer {self._access_token()}", "Accept": "application/json"}
            resp = self.http.request(method, url, headers=headers, **kwargs)
            if resp.status_code == 401 and attempt == 0:
                token = self.store.kv_get(TOKEN_KEY) or {}
                token["expires_at"] = 0
                self.store.kv_set(TOKEN_KEY, token)
                continue
            return resp
        return resp

    # ------------------------------------------------------------------ steps
    def daily_steps(self, start: date, end: date) -> dict[date, int]:
        out: dict[date, int] = {}
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(end, chunk_start + timedelta(days=MAX_ROLLUP_DAYS - 1))
            body: dict[str, Any] = {
                "range": {"start": _civil(chunk_start), "end": _civil(chunk_end + timedelta(days=1))},
                "windowSizeDays": 1,
            }
            page_token = None
            while True:
                if page_token:
                    body["pageToken"] = page_token
                resp = self.request("POST", "users/me/dataTypes/steps/dataPoints:dailyRollUp", json=body)
                if resp.status_code >= 400:
                    raise RuntimeError(f"steps rollup failed: {resp.status_code} {resp.text[:400]}")
                payload = resp.json()
                out.update(parse_steps_rollup(payload))
                page_token = payload.get("nextPageToken")
                if not page_token:
                    break
            chunk_start = chunk_end + timedelta(days=1)
        return out

    # ------------------------------------------------------------------ sleep
    def sleep_sessions(self, start: date, end: date, tz: ZoneInfo) -> list[dict[str, Any]]:
        lo, hi = start.isoformat(), (end + timedelta(days=1)).isoformat()
        filters = [
            f'sleep.interval.civil_end_time >= "{lo}T00:00:00" AND sleep.interval.civil_end_time < "{hi}T00:00:00"',
            f'sleep.interval.civil_end_time >= "{lo}" AND sleep.interval.civil_end_time < "{hi}"',
        ]
        paths = ["users/me/dataTypes/sleep/dataPoints:reconcile", "users/me/dataTypes/sleep/dataPoints"]
        last_error = ""
        for path in paths:
            for flt in filters:
                points: list[dict[str, Any]] = []
                page_token = None
                ok = True
                while True:
                    params = {"filter": flt, "pageSize": 25}
                    if page_token:
                        params["pageToken"] = page_token
                    resp = self.request("GET", path, params=params)
                    if resp.status_code >= 400:
                        ok = False
                        last_error = f"{path}: {resp.status_code} {resp.text[:300]}"
                        break
                    payload = resp.json()
                    points.extend(_data_points(payload))
                    page_token = payload.get("nextPageToken")
                    if not page_token:
                        break
                if ok:
                    return [s for s in (parse_sleep_point(p, tz) for p in points) if s]
        raise RuntimeError(f"sleep query failed: {last_error}")


def _civil(d: date) -> dict[str, Any]:
    return {
        "date": {"year": d.year, "month": d.month, "day": d.day},
        "time": {"hours": 0, "minutes": 0, "seconds": 0},
    }


# ---------------------------------------------------------------------------------------------- parsing
def _find(obj: Any, *keys: str) -> Any:
    """Depth-first search for the first value stored under any of ``keys``."""
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and obj[k] not in (None, ""):
                return obj[k]
        for v in obj.values():
            found = _find(v, *keys)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find(v, *keys)
            if found is not None:
                return found
    return None


def _num(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, dict):  # e.g. {"value": "123"}
        value = _find(value, "value", "countSum", "count", "sum")
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _data_points(payload: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("dataPoints", "rollupDataPoints", "reconciledDataPoints", "points", "dailyRollupDataPoints"):
        if isinstance(payload.get(key), list):
            return payload[key]
    for value in payload.values():
        if isinstance(value, list) and value and isinstance(value[0], dict):
            return value
    return []


def _civil_to_date(value: Any) -> date | None:
    if isinstance(value, dict):
        d = value.get("date", value)
        try:
            return date(int(d["year"]), int(d["month"]), int(d["day"]))
        except (KeyError, TypeError, ValueError):
            return None
    if isinstance(value, str) and len(value) >= 10:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def parse_steps_rollup(payload: dict[str, Any]) -> dict[date, int]:
    out: dict[date, int] = {}
    for point in _data_points(payload):
        day = None
        for key in ("civilStartTime", "civilStartDate", "date", "startDate"):
            raw = _find(point, key)
            day = _civil_to_date(raw)
            if day:
                break
        if day is None:
            raw = _find(point, "startTime", "start_time")
            day = _civil_to_date(raw)
        steps_obj = point.get("steps", point)
        count = _num(_find(steps_obj, "countSum", "count", "value"))
        if day is not None and count is not None:
            out[day] = int(round(count))
    return out


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    v = value.replace("Z", "+00:00")
    # trim nanoseconds that fromisoformat can't take
    if "." in v:
        head, _, tail = v.partition(".")
        frac = "".join(ch for ch in tail if ch.isdigit())
        rest = tail[len(frac):]
        v = f"{head}.{frac[:6]}{rest}"
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=ZoneInfo("UTC"))


def _minutes_between(a: datetime, b: datetime) -> float:
    return max(0.0, (b - a).total_seconds() / 60)


def parse_sleep_point(point: dict[str, Any], tz: ZoneInfo) -> dict[str, Any] | None:
    sleep = point.get("sleep", point)
    interval = sleep.get("interval") if isinstance(sleep.get("interval"), dict) else sleep
    start = _parse_ts(_find(interval, "startTime", "start_time"))
    end = _parse_ts(_find(interval, "endTime", "end_time"))
    if not start or not end:
        return None

    stage_minutes = {"DEEP": 0.0, "LIGHT": 0.0, "REM": 0.0, "AWAKE": 0.0, "ASLEEP": 0.0, "RESTLESS": 0.0}
    have_stages = False
    summary = sleep.get("summary") or {}
    for entry in summary.get("stagesSummary") or []:
        stype = str(entry.get("type", "")).upper().replace("SLEEP_STAGE_", "")
        mins = _num(entry.get("minutes") or entry.get("durationMinutes") or entry.get("totalMinutes"))
        if stype in stage_minutes and mins is not None:
            stage_minutes[stype] += mins
            have_stages = True
    if not have_stages:
        for st in sleep.get("stages") or []:
            stype = str(st.get("type", "")).upper().replace("SLEEP_STAGE_", "")
            s, e = _parse_ts(st.get("startTime")), _parse_ts(st.get("endTime"))
            if stype in stage_minutes and s and e:
                stage_minutes[stype] += _minutes_between(s, e)
                have_stages = True

    asleep = _num(summary.get("minutesAsleep"))
    awake = _num(summary.get("minutesAwake"))
    if asleep is None and have_stages:
        asleep = sum(v for k, v in stage_minutes.items() if k not in ("AWAKE",))
    if awake is None:
        awake = stage_minutes["AWAKE"] if have_stages else 0.0
    if asleep is None:
        asleep = max(0.0, _minutes_between(start, end) - (awake or 0))

    point_id = point.get("name") or point.get("id") or f"gh-sleep-{start.isoformat()}"
    return {
        "id": str(point_id),
        "day": end.astimezone(tz).date(),
        "start": start.astimezone(tz).isoformat(timespec="minutes"),
        "end": end.astimezone(tz).isoformat(timespec="minutes"),
        "minutes_asleep": round(asleep, 1),
        "minutes_awake": round(awake or 0, 1),
        "deep": round(stage_minutes["DEEP"], 1) if have_stages else None,
        "light": round(stage_minutes["LIGHT"], 1) if have_stages else None,
        "rem": round(stage_minutes["REM"], 1) if have_stages else None,
    }


# ---------------------------------------------------------------------------------------------- sync
def sync(settings: Settings, store: Store, days: int = 120, client: GoogleHealthClient | None = None) -> dict[str, Any]:
    if not settings.google_configured:
        return {"ok": False, "skipped": "GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET not set"}
    if not is_connected(store):
        return {"ok": False, "skipped": "not connected - open /auth/google/start"}
    client = client or GoogleHealthClient(settings, store)
    today = settings.today()
    last_sync = store.kv_get("google_health.last_full_sync")
    lookback = 10 if last_sync else days
    start = today - timedelta(days=lookback - 1)
    result: dict[str, Any] = {"ok": True}
    try:
        steps = client.daily_steps(start, today)
        store.upsert_steps(sorted(steps.items()), source=SOURCE)
        result["steps_days"] = len(steps)
    except ReauthRequired as exc:
        return {"ok": False, "error": str(exc), "reauth": True}
    except Exception as exc:  # keep going - sleep may still work
        log.warning("Google Health steps sync failed: %s", exc)
        result["steps_error"] = str(exc)
    try:
        sessions = client.sleep_sessions(start, today, settings.tz)
        store.upsert_sleep(sessions, source=SOURCE)
        result["sleep_sessions"] = len(sessions)
    except ReauthRequired as exc:
        return {"ok": False, "error": str(exc), "reauth": True}
    except Exception as exc:
        log.warning("Google Health sleep sync failed: %s", exc)
        result["sleep_error"] = str(exc)
    if "steps_error" not in result and "sleep_error" not in result:
        store.kv_set("google_health.last_full_sync", datetime.now().astimezone().isoformat())
        store.kv_set(STATUS_KEY, {"state": "connected", "at": datetime.now().astimezone().isoformat()})
    result["ok"] = "steps_error" not in result or "sleep_error" not in result
    return result


def probe(settings: Settings, store: Store, days: int = 7) -> dict[str, Any]:
    """Raw responses for debugging field names against your own account."""
    client = GoogleHealthClient(settings, store)
    today = settings.today()
    start = today - timedelta(days=days - 1)
    body = {"range": {"start": _civil(start), "end": _civil(today + timedelta(days=1))}, "windowSizeDays": 1}
    steps = client.request("POST", "users/me/dataTypes/steps/dataPoints:dailyRollUp", json=body)
    flt = (
        f'sleep.interval.civil_end_time >= "{start.isoformat()}T00:00:00" AND '
        f'sleep.interval.civil_end_time < "{(today + timedelta(days=1)).isoformat()}T00:00:00"'
    )
    sleep = client.request("GET", "users/me/dataTypes/sleep/dataPoints:reconcile", params={"filter": flt, "pageSize": 5})

    def body_of(r: httpx.Response) -> Any:
        try:
            return r.json()
        except Exception:
            return r.text[:2000]

    return {
        "steps_status": steps.status_code,
        "steps": body_of(steps),
        "sleep_status": sleep.status_code,
        "sleep": body_of(sleep),
    }
