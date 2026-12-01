"""SQLite storage. One user, one file, no ORM.

Every row carries a ``source`` (``google_health``, ``duolingo_api``, ``phone``, ``kindle_export``,
``manual``, ``demo``...) so demo data can be wiped the moment real data shows up.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS steps_daily (
    day TEXT PRIMARY KEY,
    steps INTEGER NOT NULL,
    source TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sleep_sessions (
    id TEXT PRIMARY KEY,
    day TEXT NOT NULL,              -- local date you woke up
    start TEXT NOT NULL,            -- ISO8601 with offset
    end TEXT NOT NULL,
    minutes_asleep REAL NOT NULL,
    minutes_awake REAL DEFAULT 0,
    deep REAL, light REAL, rem REAL,
    source TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sleep_day ON sleep_sessions(day);
CREATE TABLE IF NOT EXISTS duolingo_daily (
    day TEXT PRIMARY KEY,
    streak INTEGER,
    total_xp INTEGER,
    xp INTEGER,
    extended INTEGER NOT NULL DEFAULT 1,
    source TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS books (
    book_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    author TEXT,
    source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reading_sessions (
    id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL,
    day TEXT NOT NULL,
    start TEXT,
    end TEXT,
    minutes REAL NOT NULL,
    pages REAL,
    source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reading_day ON reading_sessions(day);
CREATE TABLE IF NOT EXISTS activity_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    activity TEXT NOT NULL,
    until TEXT NOT NULL,
    source TEXT NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS goals (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    metric TEXT NOT NULL,
    target REAL NOT NULL,
    horizon_weeks INTEGER NOT NULL,
    start TEXT NOT NULL,
    color TEXT,
    manual_progress REAL,
    created_at TEXT NOT NULL,
    archived INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DOMAIN_TABLES = {
    "steps": ["steps_daily"],
    "sleep": ["sleep_sessions"],
    "duolingo": ["duolingo_daily"],
    "reading": ["reading_sessions", "books"],
}


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _d(value: date | str) -> str:
    return value.isoformat() if isinstance(value, date) else str(value)


class Store:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._lock = threading.RLock()
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            c = sqlite3.connect(self.path, timeout=30)
            c.row_factory = sqlite3.Row
            try:
                c.execute("PRAGMA journal_mode=WAL")
                c.execute("PRAGMA foreign_keys=ON")
                yield c
                c.commit()
            finally:
                c.close()

    # ------------------------------------------------------------------ kv
    def kv_get(self, key: str, default: Any = None) -> Any:
        with self.conn() as c:
            row = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return row["value"]

    def kv_set(self, key: str, value: Any) -> None:
        with self.conn() as c:
            c.execute(
                "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)),
            )

    def kv_delete(self, key: str) -> None:
        with self.conn() as c:
            c.execute("DELETE FROM kv WHERE key=?", (key,))

    # ------------------------------------------------------------------ demo handling
    def clear_demo(self, domains: Iterable[str] | None = None) -> int:
        removed = 0
        with self.conn() as c:
            for domain in domains or DOMAIN_TABLES.keys():
                for table in DOMAIN_TABLES[domain]:
                    removed += c.execute(f"DELETE FROM {table} WHERE source='demo'").rowcount
        return removed

    def sources(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        with self.conn() as c:
            for domain, tables in DOMAIN_TABLES.items():
                rows = c.execute(f"SELECT DISTINCT source FROM {tables[0]}").fetchall()
                out[domain] = sorted(r["source"] for r in rows)
        return out

    def has_real_data(self) -> bool:
        return any(s != "demo" for srcs in self.sources().values() for s in srcs)

    def is_empty(self) -> bool:
        return not any(self.sources().values())

    # ------------------------------------------------------------------ steps
    def upsert_steps(self, rows: Iterable[tuple[date | str, int]], source: str) -> int:
        rows = list(rows)
        if source != "demo" and rows:
            self.clear_demo(["steps"])
        with self.conn() as c:
            c.executemany(
                "INSERT INTO steps_daily(day, steps, source, updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(day) DO UPDATE SET steps=excluded.steps, source=excluded.source, "
                "updated_at=excluded.updated_at",
                [(_d(day), int(steps), source, _now_iso()) for day, steps in rows],
            )
        return len(rows)

    def steps_by_day(self, start: date, end: date) -> dict[date, int]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT day, steps FROM steps_daily WHERE day BETWEEN ? AND ? ORDER BY day",
                (_d(start), _d(end)),
            ).fetchall()
        return {date.fromisoformat(r["day"]): int(r["steps"]) for r in rows}

    # ------------------------------------------------------------------ sleep
    def upsert_sleep(self, sessions: Iterable[dict[str, Any]], source: str) -> int:
        sessions = list(sessions)
        if source != "demo" and sessions:
            self.clear_demo(["sleep"])
        with self.conn() as c:
            c.executemany(
                "INSERT INTO sleep_sessions(id, day, start, end, minutes_asleep, minutes_awake, deep, light, rem, "
                "source, updated_at) VALUES(:id,:day,:start,:end,:minutes_asleep,:minutes_awake,:deep,:light,:rem,"
                ":source,:updated_at) ON CONFLICT(id) DO UPDATE SET day=excluded.day, start=excluded.start, "
                "end=excluded.end, minutes_asleep=excluded.minutes_asleep, minutes_awake=excluded.minutes_awake, "
                "deep=excluded.deep, light=excluded.light, rem=excluded.rem, source=excluded.source, "
                "updated_at=excluded.updated_at",
                [
                    {
                        "id": s["id"],
                        "day": _d(s["day"]),
                        "start": s["start"],
                        "end": s["end"],
                        "minutes_asleep": float(s["minutes_asleep"]),
                        "minutes_awake": float(s.get("minutes_awake") or 0),
                        "deep": s.get("deep"),
                        "light": s.get("light"),
                        "rem": s.get("rem"),
                        "source": source,
                        "updated_at": _now_iso(),
                    }
                    for s in sessions
                ],
            )
        return len(sessions)

    def sleep_by_day(self, start: date, end: date) -> dict[date, dict[str, Any]]:
        """One record per wake-up day; naps and split sleep are summed, the longest session sets bedtime."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM sleep_sessions WHERE day BETWEEN ? AND ? ORDER BY day, minutes_asleep DESC",
                (_d(start), _d(end)),
            ).fetchall()
        out: dict[date, dict[str, Any]] = {}
        for r in rows:
            day = date.fromisoformat(r["day"])
            rec = out.get(day)
            if rec is None:
                out[day] = {
                    "minutes": float(r["minutes_asleep"]),
                    "awake": float(r["minutes_awake"] or 0),
                    "deep": r["deep"],
                    "light": r["light"],
                    "rem": r["rem"],
                    "start": r["start"],
                    "end": r["end"],
                    "sessions": 1,
                }
            else:
                rec["minutes"] += float(r["minutes_asleep"])
                rec["awake"] += float(r["minutes_awake"] or 0)
                rec["sessions"] += 1
                for k in ("deep", "light", "rem"):
                    if r[k] is not None:
                        rec[k] = (rec[k] or 0) + r[k]
        return out

    # ------------------------------------------------------------------ duolingo
    def upsert_duolingo(self, rows: Iterable[dict[str, Any]], source: str) -> int:
        rows = list(rows)
        if source != "demo" and rows:
            self.clear_demo(["duolingo"])
        with self.conn() as c:
            for r in rows:
                existing = c.execute("SELECT * FROM duolingo_daily WHERE day=?", (_d(r["day"]),)).fetchone()
                # never let an inferred backfill row overwrite a direct observation
                if existing is not None and source.endswith("backfill") and not existing["source"].endswith(
                    "backfill"
                ):
                    continue
                c.execute(
                    "INSERT INTO duolingo_daily(day, streak, total_xp, xp, extended, source, updated_at) "
                    "VALUES(?,?,?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET "
                    "streak=COALESCE(excluded.streak, duolingo_daily.streak), "
                    "total_xp=COALESCE(excluded.total_xp, duolingo_daily.total_xp), "
                    "xp=COALESCE(excluded.xp, duolingo_daily.xp), extended=excluded.extended, "
                    "source=excluded.source, updated_at=excluded.updated_at",
                    (
                        _d(r["day"]),
                        r.get("streak"),
                        r.get("total_xp"),
                        r.get("xp"),
                        1 if r.get("extended", True) else 0,
                        source,
                        _now_iso(),
                    ),
                )
        return len(rows)

    def duolingo_by_day(self, start: date, end: date) -> dict[date, dict[str, Any]]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM duolingo_daily WHERE day BETWEEN ? AND ? ORDER BY day", (_d(start), _d(end))
            ).fetchall()
        return {
            date.fromisoformat(r["day"]): {
                "streak": r["streak"],
                "total_xp": r["total_xp"],
                "xp": r["xp"],
                "extended": bool(r["extended"]),
                "source": r["source"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        }

    # ------------------------------------------------------------------ reading
    def upsert_books(self, books: Iterable[dict[str, Any]], source: str) -> int:
        books = list(books)
        with self.conn() as c:
            c.executemany(
                "INSERT INTO books(book_id, title, author, source) VALUES(?,?,?,?) ON CONFLICT(book_id) DO UPDATE "
                "SET title=CASE WHEN excluded.title != excluded.book_id THEN excluded.title ELSE books.title END, "
                "author=COALESCE(excluded.author, books.author), source=excluded.source",
                [(b["book_id"], b.get("title") or b["book_id"], b.get("author"), source) for b in books],
            )
        return len(books)

    def upsert_reading(self, sessions: Iterable[dict[str, Any]], source: str) -> int:
        sessions = list(sessions)
        if source != "demo" and sessions:
            self.clear_demo(["reading"])
        with self.conn() as c:
            c.executemany(
                "INSERT INTO reading_sessions(id, book_id, day, start, end, minutes, pages, source) "
                "VALUES(:id,:book_id,:day,:start,:end,:minutes,:pages,:source) ON CONFLICT(id) DO UPDATE SET "
                "minutes=excluded.minutes, pages=excluded.pages, day=excluded.day, source=excluded.source",
                [
                    {
                        "id": s["id"],
                        "book_id": s["book_id"],
                        "day": _d(s["day"]),
                        "start": s.get("start"),
                        "end": s.get("end"),
                        "minutes": float(s["minutes"]),
                        "pages": None if s.get("pages") is None else float(s["pages"]),
                        "source": source,
                    }
                    for s in sessions
                ],
            )
        return len(sessions)

    def reading_sessions(self, start: date, end: date) -> list[dict[str, Any]]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT r.*, COALESCE(b.title, r.book_id) AS title, b.author AS author FROM reading_sessions r "
                "LEFT JOIN books b ON b.book_id = r.book_id WHERE r.day BETWEEN ? AND ? ORDER BY r.day, r.start",
                (_d(start), _d(end)),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "book_id": r["book_id"],
                "title": r["title"],
                "author": r["author"],
                "day": date.fromisoformat(r["day"]),
                "start": r["start"],
                "minutes": float(r["minutes"]),
                "pages": None if r["pages"] is None else float(r["pages"]),
                "source": r["source"],
            }
            for r in rows
        ]

    # ------------------------------------------------------------------ activity (what am I doing right now)
    def add_activity(
        self, activity: str, minutes: float, source: str, note: str | None = None, now: datetime | None = None
    ) -> dict[str, Any]:
        now = now or datetime.now().astimezone()
        until = now + timedelta(minutes=minutes)
        with self.conn() as c:
            c.execute(
                "INSERT INTO activity_events(ts, activity, until, source, note) VALUES(?,?,?,?,?)",
                (now.isoformat(timespec="seconds"), activity, until.isoformat(timespec="seconds"), source, note),
            )
        return {"activity": activity, "since": now.isoformat(), "until": until.isoformat(), "source": source}

    def end_activity(self, now: datetime | None = None) -> None:
        now = now or datetime.now().astimezone()
        with self.conn() as c:
            c.execute(
                "UPDATE activity_events SET until=? WHERE until > ?",
                (now.isoformat(timespec="seconds"), now.isoformat(timespec="seconds")),
            )

    def current_activity(self, now: datetime) -> dict[str, Any] | None:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM activity_events ORDER BY id DESC LIMIT 50").fetchall()
        for r in rows:
            since = datetime.fromisoformat(r["ts"])
            until = datetime.fromisoformat(r["until"])
            if since <= now < until:
                return {
                    "activity": r["activity"],
                    "since": r["ts"],
                    "until": r["until"],
                    "source": r["source"],
                    "note": r["note"],
                }
        return None

    def recent_activities(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM activity_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ goals
    def list_goals(self, include_archived: bool = False) -> list[dict[str, Any]]:
        q = "SELECT * FROM goals" + ("" if include_archived else " WHERE archived=0") + " ORDER BY start, id"
        with self.conn() as c:
            return [dict(r) for r in c.execute(q).fetchall()]

    def upsert_goal(self, goal: dict[str, Any]) -> dict[str, Any]:
        with self.conn() as c:
            c.execute(
                "INSERT INTO goals(id, title, metric, target, horizon_weeks, start, color, manual_progress, "
                "created_at, archived) VALUES(:id,:title,:metric,:target,:horizon_weeks,:start,:color,"
                ":manual_progress,:created_at,:archived) ON CONFLICT(id) DO UPDATE SET title=excluded.title, "
                "metric=excluded.metric, target=excluded.target, horizon_weeks=excluded.horizon_weeks, "
                "start=excluded.start, color=excluded.color, manual_progress=excluded.manual_progress, "
                "archived=excluded.archived",
                {
                    "id": goal["id"],
                    "title": goal["title"],
                    "metric": goal["metric"],
                    "target": float(goal["target"]),
                    "horizon_weeks": int(goal["horizon_weeks"]),
                    "start": _d(goal["start"]),
                    "color": goal.get("color"),
                    "manual_progress": goal.get("manual_progress"),
                    "created_at": goal.get("created_at") or _now_iso(),
                    "archived": 1 if goal.get("archived") else 0,
                },
            )
            row = c.execute("SELECT * FROM goals WHERE id=?", (goal["id"],)).fetchone()
        return dict(row)

    def delete_goal(self, goal_id: str) -> bool:
        with self.conn() as c:
            return c.execute("DELETE FROM goals WHERE id=?", (goal_id,)).rowcount > 0


_store: Store | None = None


def get_store() -> Store:
    global _store
    if _store is None:
        from .settings import get_settings

        _store = Store(get_settings().db_path)
    return _store


def set_store(store: Store | None) -> None:
    """Tests swap in a temporary database."""
    global _store
    _store = store
