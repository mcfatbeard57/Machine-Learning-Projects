import asyncio
import json

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(env):
    from habitat.api import app

    with TestClient(app) as c:
        yield c


def test_full_flow(client, env, monkeypatch):
    settings, store = env
    st = client.get("/api/state").json()
    assert st["demo"] is True  # empty DB in auto mode -> sample data
    assert set(st["streaks"]) == {"steps", "sleep", "duolingo", "reading"}
    assert len(st["companions"]) == 5 and all(c["message"]["text"] for c in st["companions"])
    assert st["vision"]["goals"], "goals from config/habitat.yaml should be seeded"

    # first real write wipes demo data everywhere (no mixing real and invented numbers)
    r = client.post("/api/ingest/duolingo", json={"text": "You extended your streak to 12 days!"})
    assert r.status_code == 200 and r.json()["streak"] == 12
    st = client.get("/api/state").json()
    assert st["demo"] is False
    assert st["streaks"]["duolingo"]["current"] == 12 and st["streaks"]["duolingo"]["done_today"]
    assert st["streaks"]["steps"]["current"] == 0

    # phone moves the avatar
    assert client.get("/api/activity/duolingo?minutes=20").json()["activity"] == "language"
    assert client.get("/api/state").json()["avatar"]["room"] == "language"
    assert client.post("/api/activity", json={"activity": "teleport"}).status_code == 400

    # goals CRUD
    g = client.post("/api/goals", json={"title": "Read every night", "metric": "reading_days", "target": 40, "horizon_weeks": 8}).json()
    assert g["id"] == "read-every-night"
    assert client.post("/api/goals", json={"title": "x", "metric": "nope", "target": 1}).status_code == 400
    assert client.delete(f"/api/goals/{g['id']}").status_code == 200

    # schedule validation
    assert client.put("/api/schedule", json={"schedule": [{"from": "22:00", "to": "06:30", "activity": "bed"}]}).json()["schedule"][0]["activity"] == "sleep"


def test_kindle_upload_endpoint(client):
    files = {"file": ("reading.csv", b"date,title,minutes,pages\n2026-11-30,Paper Moon,25,14\n", "text/csv")}
    r = client.post("/api/import/kindle", files=files)
    assert r.status_code == 200 and r.json()["sessions"] == 1
    bad = client.post("/api/import/kindle", files={"file": ("x.csv", b"foo,bar\n1,2\n", "text/csv")})
    assert bad.status_code == 422


def test_token_gate(client, monkeypatch):
    from habitat import settings as settings_mod

    monkeypatch.setenv("HABITAT_TOKEN", "s3cret")
    settings_mod.reload_settings()
    assert client.get("/api/state").status_code == 401
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/state", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert client.get("/api/state?token=s3cret").status_code == 200
    assert client.post("/mcp", json={}).status_code == 401


def test_mcp_tools(env):
    from habitat.mcp_server import mcp

    tools = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {"get_overview", "get_streaks", "set_activity", "add_goal", "log_duolingo", "sync_now"} <= tools
    asyncio.run(mcp.call_tool("set_activity", {"activity": "reading", "minutes": 30}))
    result = asyncio.run(mcp.call_tool("get_overview", {}))
    text = json.dumps(result, default=str)
    assert "library" in text
