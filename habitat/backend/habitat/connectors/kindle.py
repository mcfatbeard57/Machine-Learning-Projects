"""Kindle reading history.

Amazon has no Kindle reading API. The reliable route is your own data export:
amazon.com -> Account -> "Request Your Data" -> tick Kindle. The zip contains
``Kindle.Devices.ReadingSession`` CSVs (start/end timestamps, ASIN, ``total_reading_millis``,
``number_of_page_flips``) plus ownership/library files that map ASINs to titles.

Drop the zip (or the unzipped folder, or a single CSV) into ``data/imports/`` or upload it in the app.
Column names vary between export vintages, so headers are matched loosely.

A hand-written CSV also works: ``date,title,minutes[,pages][,author]``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Iterator
from zoneinfo import ZoneInfo

from ..db import Store

log = logging.getLogger(__name__)

SOURCE = "kindle_export"

_TITLE_KEYS = ("title", "product_name", "productname", "item_name", "book_title", "name")
_ASIN_KEYS = ("asin", "product_asin", "item_asin")
_START_KEYS = ("start_timestamp", "start_time", "session_start", "start", "start_date")
_END_KEYS = ("end_timestamp", "end_time", "session_end", "end")
_MILLIS_KEYS = ("total_reading_millis", "reading_millis", "total_reading_time_millis", "duration_millis")
_FLIP_KEYS = ("number_of_page_flips", "page_flips", "pages_flipped", "page_turns")
_AUTHOR_KEYS = ("author", "authors", "author_name", "contributor")


def _norm(header: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in header.strip().lower()).strip("_")


def _pick(row: dict[str, str], keys: Iterable[str]) -> str | None:
    for k in keys:
        v = row.get(k)
        if v not in (None, "", "Not Available", "N/A", "null"):
            return v
    return None


def _parse_dt(value: str | None, tz: ZoneInfo) -> datetime | None:
    if not value:
        return None
    v = value.strip().replace("Z", "+00:00")
    for candidate in (v, v.replace(" ", "T", 1)):
        try:
            dt = datetime.fromisoformat(candidate)
            break
        except ValueError:
            dt = None
    if dt is None:
        for fmt in ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
            try:
                dt = datetime.strptime(value.strip(), fmt)
                break
            except ValueError:
                continue
    if dt is None:
        return None
    if dt.tzinfo is None:  # Amazon exports are UTC
        dt = dt.replace(tzinfo=ZoneInfo("UTC"))
    return dt.astimezone(tz)


def _float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


@dataclass
class ImportResult:
    sessions: list[dict[str, Any]] = field(default_factory=list)
    titles: dict[str, str] = field(default_factory=dict)
    authors: dict[str, str] = field(default_factory=dict)
    files_seen: int = 0
    files_used: list[str] = field(default_factory=list)


def _iter_files(path: Path) -> Iterator[tuple[str, bytes]]:
    if path.is_dir():
        for p in sorted(path.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".csv", ".json", ".zip"):
                if p.suffix.lower() == ".zip":
                    yield from _iter_zip(p.read_bytes(), p.name)
                else:
                    yield str(p), p.read_bytes()
    elif path.suffix.lower() == ".zip":
        yield from _iter_zip(path.read_bytes(), path.name)
    else:
        yield str(path), path.read_bytes()


def _iter_zip(data: bytes, label: str, depth: int = 0) -> Iterator[tuple[str, bytes]]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for info in zf.infolist():
            if info.is_dir() or info.file_size > 200 * 1024 * 1024:
                continue
            name = info.filename
            low = name.lower()
            if low.endswith(".zip") and depth < 2:  # Amazon nests zips inside the export
                yield from _iter_zip(zf.read(info), f"{label}/{name}", depth + 1)
            elif low.endswith((".csv", ".json")):
                yield f"{label}/{name}", zf.read(info)


def _read_csv(data: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        return [], []
    keys = [_norm(h) for h in header]
    rows = [dict(zip(keys, r)) for r in reader if any(cell.strip() for cell in r)]
    return keys, rows


def _walk_json(obj: Any) -> Iterator[dict[str, Any]]:
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk_json(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_json(v)


def parse_export(path: Path, tz: ZoneInfo) -> ImportResult:
    result = ImportResult()
    manual_rows: list[dict[str, str]] = []
    for name, data in _iter_files(path):
        result.files_seen += 1
        if name.lower().endswith(".json"):
            try:
                obj = json.loads(data.decode("utf-8-sig", errors="replace"))
            except json.JSONDecodeError:
                continue
            used = False
            for node in _walk_json(obj):
                flat = {_norm(k): v for k, v in node.items() if isinstance(v, (str, int, float))}
                asin = _pick(flat, _ASIN_KEYS)
                title = _pick(flat, _TITLE_KEYS)
                if asin and title:
                    result.titles.setdefault(str(asin), str(title))
                    used = True
            if used:
                result.files_used.append(name)
            continue

        keys, rows = _read_csv(data)
        keyset = set(keys)
        if not rows:
            continue
        has_asin = bool(keyset & set(_ASIN_KEYS))
        if has_asin and (keyset & set(_MILLIS_KEYS) or keyset & set(_START_KEYS) and keyset & set(_END_KEYS)):
            result.files_used.append(name)
            for row in rows:
                session = _session_from_row(row, tz)
                if session:
                    result.sessions.append(session)
        elif has_asin and keyset & set(_TITLE_KEYS):
            result.files_used.append(name)
            for row in rows:
                asin, title = _pick(row, _ASIN_KEYS), _pick(row, _TITLE_KEYS)
                if asin and title:
                    result.titles.setdefault(asin, title)
                    author = _pick(row, _AUTHOR_KEYS)
                    if author:
                        result.authors.setdefault(asin, author)
        elif {"date", "title", "minutes"} <= keyset:
            result.files_used.append(name)
            manual_rows.extend(rows)

    for row in manual_rows:
        session = _manual_row(row)
        if session:
            result.sessions.append(session)
            result.titles.setdefault(session["book_id"], row["title"].strip())
            if row.get("author"):
                result.authors.setdefault(session["book_id"], row["author"].strip())
    return result


def _session_from_row(row: dict[str, str], tz: ZoneInfo) -> dict[str, Any] | None:
    asin = _pick(row, _ASIN_KEYS)
    start = _parse_dt(_pick(row, _START_KEYS), tz)
    end = _parse_dt(_pick(row, _END_KEYS), tz)
    millis = _float(_pick(row, _MILLIS_KEYS))
    if not asin or not start:
        return None
    if millis is not None:
        minutes = millis / 60000
    elif end:
        minutes = (end - start).total_seconds() / 60
    else:
        return None
    if minutes <= 0.25 or minutes > 16 * 60:  # glitches: zero-length or "left the Kindle open overnight"
        return None
    flips = _float(_pick(row, _FLIP_KEYS))
    sid = hashlib.sha1(f"{asin}|{start.isoformat()}".encode()).hexdigest()[:20]
    return {
        "id": f"kindle-{sid}",
        "book_id": asin.strip(),
        "day": start.date(),
        "start": start.isoformat(timespec="minutes"),
        "end": end.isoformat(timespec="minutes") if end else None,
        "minutes": round(minutes, 2),
        "pages": max(0.0, flips) if flips is not None else None,
    }


def _manual_row(row: dict[str, str]) -> dict[str, Any] | None:
    try:
        day = date.fromisoformat(row["date"].strip()[:10])
    except ValueError:
        return None
    minutes = _float(row.get("minutes"))
    if not minutes or minutes <= 0:
        return None
    title = row["title"].strip()
    book_id = "manual-" + hashlib.sha1(title.lower().encode()).hexdigest()[:12]
    sid = hashlib.sha1(f"{book_id}|{day}|{minutes}|{row.get('pages')}".encode()).hexdigest()[:16]
    return {
        "id": f"manual-{sid}",
        "book_id": book_id,
        "day": day,
        "start": None,
        "end": None,
        "minutes": minutes,
        "pages": _float(row.get("pages")),
    }


def import_path(store: Store, path: Path, tz: ZoneInfo) -> dict[str, Any]:
    result = parse_export(path, tz)
    if not result.sessions:
        return {
            "ok": False,
            "error": "No reading sessions found. Expected Kindle.Devices.ReadingSession CSVs from Amazon's "
            "'Request Your Data' export, or a CSV with date,title,minutes[,pages].",
            "files_seen": result.files_seen,
        }
    book_ids = sorted({s["book_id"] for s in result.sessions})
    store.upsert_books(
        [
            {"book_id": b, "title": result.titles.get(b) or b, "author": result.authors.get(b)}
            for b in book_ids
        ],
        source=SOURCE,
    )
    store.upsert_reading(result.sessions, source=SOURCE)
    untitled = [b for b in book_ids if b not in result.titles]
    return {
        "ok": True,
        "sessions": len(result.sessions),
        "books": len(book_ids),
        "untitled_asins": untitled[:20],
        "files_used": result.files_used[:20],
    }


def scan_imports(store: Store, imports_dir: Path, tz: ZoneInfo) -> list[dict[str, Any]]:
    """Import anything new dropped into data/imports/, then move it to data/imports/done/."""
    done = imports_dir / "done"
    done.mkdir(parents=True, exist_ok=True)
    results = []
    for p in sorted(imports_dir.iterdir()):
        if p.name == "done" or p.name.startswith("."):
            continue
        if p.is_file() and p.suffix.lower() not in (".zip", ".csv", ".json"):
            continue
        try:
            res = import_path(store, p, tz)
        except Exception as exc:  # a corrupt file must not kill the sync loop
            log.exception("Kindle import failed for %s", p)
            res = {"ok": False, "error": str(exc)}
        res["file"] = p.name
        results.append(res)
        if res.get("ok"):
            p.rename(done / f"{datetime.now():%Y%m%d-%H%M%S}-{p.name}")
    return results
