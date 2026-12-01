import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """Fresh settings + empty database per test."""
    monkeypatch.setenv("HABITAT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HABITAT_TZ", "UTC")
    monkeypatch.setenv("HABITAT_DEMO", "auto")
    for var in ("HABITAT_TOKEN", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "DUOLINGO_USERNAME", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    from habitat import db, settings

    s = settings.reload_settings()
    store = db.Store(s.db_path)
    db.set_store(store)
    yield s, store
    db.set_store(None)
    settings.reload_settings()
