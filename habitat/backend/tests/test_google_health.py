from datetime import date
from zoneinfo import ZoneInfo

from habitat.connectors.google_health import parse_sleep_point, parse_steps_rollup

UTC = ZoneInfo("UTC")


def test_steps_rollup_with_civil_dates():
    payload = {
        "rollupDataPoints": [
            {"civilStartTime": {"date": {"year": 2026, "month": 11, "day": 29}, "time": {}}, "steps": {"countSum": "8421"}},
            {"civilStartTime": {"date": {"year": 2026, "month": 11, "day": 30}}, "steps": {"countSum": "0"}},
        ]
    }
    assert parse_steps_rollup(payload) == {date(2026, 11, 29): 8421, date(2026, 11, 30): 0}


def test_steps_rollup_with_timestamps_and_nested_value():
    payload = {"dataPoints": [{"startTime": "2026-11-28T00:00:00Z", "endTime": "2026-11-29T00:00:00Z", "steps": {"countSum": 10234}}]}
    assert parse_steps_rollup(payload) == {date(2026, 11, 28): 10234}


def test_sleep_point_with_summary_stages():
    point = {
        "name": "users/me/dataTypes/sleep/dataPoints/abc",
        "sleep": {
            "interval": {"startTime": "2026-11-29T23:10:00Z", "endTime": "2026-11-30T07:05:00.123456789Z"},
            "type": "STAGES",
            "summary": {
                "minutesAsleep": "441",
                "minutesAwake": "34",
                "stagesSummary": [
                    {"type": "DEEP", "minutes": "70"},
                    {"type": "LIGHT", "minutes": "260"},
                    {"type": "REM", "minutes": "111"},
                    {"type": "AWAKE", "minutes": "34"},
                ],
            },
        },
    }
    s = parse_sleep_point(point, UTC)
    assert s["day"] == date(2026, 11, 30)
    assert s["minutes_asleep"] == 441 and s["minutes_awake"] == 34
    assert (s["deep"], s["light"], s["rem"]) == (70, 260, 111)
    assert s["id"] == "users/me/dataTypes/sleep/dataPoints/abc"


def test_sleep_point_computes_from_stage_segments():
    point = {
        "sleep": {
            "interval": {"startTime": "2026-11-30T22:00:00Z", "endTime": "2026-12-01T06:00:00Z"},
            "stages": [
                {"type": "LIGHT", "startTime": "2026-11-30T22:00:00Z", "endTime": "2026-12-01T01:00:00Z"},
                {"type": "AWAKE", "startTime": "2026-12-01T01:00:00Z", "endTime": "2026-12-01T01:30:00Z"},
                {"type": "DEEP", "startTime": "2026-12-01T01:30:00Z", "endTime": "2026-12-01T03:00:00Z"},
                {"type": "REM", "startTime": "2026-12-01T03:00:00Z", "endTime": "2026-12-01T06:00:00Z"},
            ],
        }
    }
    s = parse_sleep_point(point, ZoneInfo("Europe/Berlin"))
    assert s["minutes_asleep"] == 450 and s["minutes_awake"] == 30
    assert s["deep"] == 90 and s["rem"] == 180
    assert s["day"] == date(2026, 12, 1)
    assert s["start"].endswith("+01:00")
