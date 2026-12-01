"""Runtime settings.

Secrets and machine-specific values come from environment variables (see ``.env.example``).
Personal preferences (targets, schedule, vision-board goals, avatar look) live in
``config/habitat.yaml`` so they can be edited without touching code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


DEFAULT_CONFIG: dict[str, Any] = {
    "timezone": "UTC",
    "targets": {
        "steps": 8000,
        "sleep_hours": 7.0,
        "reading_minutes": 10,
        "duolingo_xp": 1,
    },
    "nag_after": {"steps": "18:00", "reading": "20:00", "duolingo": "19:00"},
    "avatar": {
        "name": "You",
        "skin": "#c98e6b",
        "hair": "#2a1a12",
        "shirt": "#3f6fd8",
        "pants": "#2b2f3a",
        "shoes": "#eeeeee",
        "height": 1.75,
    },
    "schedule": [
        {"from": "23:00", "to": "07:00", "activity": "sleep"},
        {"from": "07:00", "to": "07:20", "activity": "vision"},
        {"from": "07:20", "to": "08:00", "activity": "walk"},
        {"from": "08:00", "to": "08:20", "activity": "language"},
        {"from": "09:00", "to": "18:00", "activity": "work"},
        {"from": "18:00", "to": "18:45", "activity": "walk"},
        {"from": "21:30", "to": "23:00", "activity": "reading"},
    ],
    "goals": [],
    "companions": {"scale": 0.1, "voice": False, "llm": "auto"},
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


@dataclass
class Settings:
    data_dir: Path
    config_path: Path
    static_dir: Path
    token: str | None
    public_url: str
    google_client_id: str | None
    google_client_secret: str | None
    duolingo_username: str | None
    anthropic_model: str
    demo_mode: str  # auto | on | off
    sync_minutes: int
    allowed_hosts: list[str]
    config: dict[str, Any] = field(default_factory=dict)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "habitat.db"

    @property
    def imports_dir(self) -> Path:
        return self.data_dir / "imports"

    @property
    def tz(self) -> ZoneInfo:
        name = _env("HABITAT_TZ") or self.config.get("timezone") or "UTC"
        try:
            return ZoneInfo(name)
        except Exception:  # unknown zone name: fall back rather than crash the app
            return ZoneInfo("UTC")

    @property
    def google_redirect_uri(self) -> str:
        return f"{self.public_url.rstrip('/')}/auth/google/callback"

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def llm_enabled(self) -> bool:
        mode = str(self.config.get("companions", {}).get("llm", "auto")).lower()
        if mode in ("off", "false", "0", "no"):
            return False
        has_key = bool(_env("ANTHROPIC_API_KEY") or _env("ANTHROPIC_AUTH_TOKEN"))
        return has_key

    def targets(self) -> dict[str, float]:
        return dict(self.config.get("targets", {}))

    def now(self) -> datetime:
        return datetime.now(self.tz)

    def today(self) -> date:
        return self.now().date()


def load_config(path: Path) -> dict[str, Any]:
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            user_cfg = yaml.safe_load(fh) or {}
    else:
        user_cfg = {}
    return _deep_merge(DEFAULT_CONFIG, user_cfg)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    data_dir = Path(_env("HABITAT_DATA_DIR", str(PROJECT_ROOT / "data")))
    config_path = Path(_env("HABITAT_CONFIG", str(PROJECT_ROOT / "config" / "habitat.yaml")))
    static_dir = Path(_env("HABITAT_STATIC_DIR", str(PROJECT_ROOT / "frontend" / "dist")))
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "imports").mkdir(parents=True, exist_ok=True)
    hosts = [h.strip() for h in (_env("HABITAT_ALLOWED_HOSTS", "") or "").split(",") if h.strip()]
    return Settings(
        data_dir=data_dir,
        config_path=config_path,
        static_dir=static_dir,
        token=_env("HABITAT_TOKEN"),
        public_url=_env("HABITAT_PUBLIC_URL", "http://localhost:8000"),
        google_client_id=_env("GOOGLE_CLIENT_ID"),
        google_client_secret=_env("GOOGLE_CLIENT_SECRET"),
        duolingo_username=_env("DUOLINGO_USERNAME"),
        anthropic_model=_env("HABITAT_CLAUDE_MODEL", "claude-opus-5-5"),
        demo_mode=(_env("HABITAT_DEMO", "auto") or "auto").lower(),
        sync_minutes=int(_env("HABITAT_SYNC_MINUTES", "30") or 30),
        allowed_hosts=hosts,
        config=load_config(config_path),
    )


def reload_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()
