"""Background refresh: pull Google Health + Duolingo, import dropped Kindle exports, keep demo data fresh."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from .connectors import duolingo, google_health, kindle
from .db import Store
from .demo import ensure_demo
from .settings import Settings

log = logging.getLogger(__name__)


def run_all(settings: Settings, store: Store) -> dict[str, Any]:
    started = datetime.now().astimezone()
    report: dict[str, Any] = {"at": started.isoformat(timespec="seconds")}
    for name, fn in (
        ("google_health", lambda: google_health.sync(settings, store)),
        ("duolingo", lambda: duolingo.sync(settings, store)),
        ("kindle_imports", lambda: kindle.scan_imports(store, settings.imports_dir, settings.tz)),
    ):
        try:
            report[name] = fn()
        except Exception as exc:  # one broken source must never stop the others
            log.exception("sync step %s failed", name)
            report[name] = {"ok": False, "error": str(exc)}
    report["demo_seeded"] = ensure_demo(store, settings.demo_mode, settings.today(), settings.tz)
    store.kv_set("sync.last", report)
    return report


async def sync_forever(settings: Settings, store: Store) -> None:
    interval = max(5, settings.sync_minutes) * 60
    while True:
        try:
            await asyncio.to_thread(run_all, settings, store)
        except Exception:
            log.exception("sync loop iteration failed")
        await asyncio.sleep(interval)
