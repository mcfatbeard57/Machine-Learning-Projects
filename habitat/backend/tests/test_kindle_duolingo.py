import io
import json
import zipfile
from datetime import date

from habitat.connectors import duolingo, kindle


def _export_zip(path):
    sessions = (
        "start_timestamp,end_timestamp,device_family,ASIN,total_reading_millis,number_of_page_flips,content_type\n"
        "2026-11-01T21:00:00.000Z,2026-11-01T21:40:00.000Z,Kindle E-reader,B0TESTBOOK1,2100000,24,Ebook\n"
        "2026-11-02T21:00:00.000Z,2026-11-02T21:30:00.000Z,Kindle E-reader,B0TESTBOOK1,1800000,20,Ebook\n"
        "2026-11-03T08:00:00.000Z,2026-11-03T08:00:01.000Z,Kindle E-reader,B0TESTBOOK2,0,0,Ebook\n"
    )
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("Kindle.Devices.ReadingSession/Kindle.Devices.ReadingSession.csv", sessions)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Kindle.Devices.ReadingSession.zip", inner.getvalue())  # Amazon nests zips
        z.writestr(
            "Digital.Content.Ownership/Digital.Content.Ownership.B0TESTBOOK1.json",
            json.dumps({"resource": {"ASIN": "B0TESTBOOK1", "Product Name": "A Test Of Patience"}}),
        )


def test_kindle_export_import(env, tmp_path):
    settings, store = env
    z = tmp_path / "export.zip"
    _export_zip(z)
    res = kindle.import_path(store, z, settings.tz)
    assert res["ok"] and res["sessions"] == 2 and res["books"] == 1
    sessions = store.reading_sessions(date(2026, 10, 1), date(2026, 12, 31))
    assert {s["title"] for s in sessions} == {"A Test Of Patience"}
    assert round(sum(s["minutes"] for s in sessions)) == 65
    assert sum(s["pages"] for s in sessions) == 44


def test_manual_reading_csv(env, tmp_path):
    settings, store = env
    p = tmp_path / "paper.csv"
    p.write_text("date,title,minutes,pages,author\n2026-11-20,Paper Book,30,18,Someone\n2026-11-21,Paper Book,45,\n")
    res = kindle.import_path(store, p, settings.tz)
    assert res["ok"] and res["sessions"] == 2
    sessions = store.reading_sessions(date(2026, 11, 1), date(2026, 11, 30))
    assert sessions[0]["title"] == "Paper Book" and sessions[1]["pages"] is None


def test_duolingo_parsers():
    assert duolingo.parse_streak_text("You extended your streak to 123 days!") == 123
    assert duolingo.parse_streak_text("🔥 45 day streak") == 45
    payload = {"users": [{"streak": 30, "totalXp": 9000, "streakData": {"currentStreak": {"startDate": "2026-11-02", "length": 30, "endDate": "2026-12-01"}}}]}
    p = duolingo.parse_profile(payload, date(2026, 12, 1))
    assert p["streak"] == 30 and p["extended_today"] is True and p["total_xp"] == 9000


def test_duolingo_backfill_builds_history(env):
    settings, store = env
    duolingo.record_observation(store, date(2026, 12, 1), 10, source="phone", extended_today=False)
    rows = store.duolingo_by_day(date(2026, 11, 1), date(2026, 12, 1))
    assert len(rows) == 10
    assert rows[date(2026, 11, 30)]["streak"] == 10 and rows[date(2026, 11, 21)]["streak"] == 1
    assert date(2026, 12, 1) not in rows
