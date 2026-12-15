"""Index start-up on a server: build when missing, refresh when old, keep the old one on failure."""
import json
import os
import time

import pytest

from config import settings
from knowledge import bootstrap, drive_sync
import knowledge.ingest as ingest

SA_JSON = json.dumps({"type": "service_account", "client_email": "robot@demo-project.iam.gserviceaccount.com"})


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Isolated paths and fake Drive/ingest; tests flip the settings they need."""
    calls = {"sync": 0, "build": 0}
    monkeypatch.setattr(settings, "index_path", str(tmp_path / "data" / "index.pkl"))
    monkeypatch.setattr(settings, "drive_sync_dir", str(tmp_path / "drive_docs"))
    monkeypatch.setattr(settings, "google_service_account_json", "")
    monkeypatch.setattr(settings, "drive_folder_ids", "")
    monkeypatch.setattr(settings, "index_refresh_hours", 24)
    monkeypatch.setattr(drive_sync, "get_service", lambda: object())
    report = {"downloaded": 3, "unchanged": 0, "removed": 0, "errors": [], "failed": []}

    def fake_sync(service, ids, dest, dry_run=False, max_file_mb=None):
        calls["sync"] += 1
        return report

    def fake_build(docs_dir=None, index_path=None):
        calls["build"] += 1
        return calls.get("chunks", 10)

    monkeypatch.setattr(drive_sync, "sync", fake_sync)
    monkeypatch.setattr(ingest, "build_index", fake_build)
    calls["report"] = report
    return calls


def _write_index(age_hours: float):
    path = settings.index_path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(b"x")
    t = time.time() - age_hours * 3600
    os.utime(path, (t, t))


def _server(monkeypatch):
    monkeypatch.setattr(settings, "google_service_account_json", SA_JSON)
    monkeypatch.setattr(settings, "drive_folder_ids", "folderA,folderB")


def test_local_index_is_used_without_syncing(env):
    _write_index(age_hours=500)  # old, but no service account: never sync
    assert bootstrap.ensure_index() == "ready"
    assert env["sync"] == 0


def test_no_index_and_no_service_account_explains_setup(env):
    with pytest.raises(RuntimeError, match="GOOGLE_SERVICE_ACCOUNT_JSON"):
        bootstrap.ensure_index()


def test_server_builds_missing_index(env, monkeypatch):
    _server(monkeypatch)
    assert bootstrap.ensure_index() == "refreshed"
    assert env["sync"] == 1 and env["build"] == 1


def test_server_keeps_fresh_index(env, monkeypatch):
    _server(monkeypatch)
    _write_index(age_hours=1)
    assert bootstrap.ensure_index() == "ready"
    assert env["sync"] == 0


def test_server_refreshes_old_index(env, monkeypatch):
    _server(monkeypatch)
    _write_index(age_hours=30)
    assert bootstrap.ensure_index() == "refreshed"
    assert env["sync"] == 1


def test_failed_refresh_keeps_old_index(env, monkeypatch):
    _server(monkeypatch)
    _write_index(age_hours=30)

    def boom(*a, **k):
        raise ConnectionError("Drive is down")

    monkeypatch.setattr(drive_sync, "sync", boom)
    assert bootstrap.ensure_index() == "stale"


def test_nothing_readable_names_the_service_account(env, monkeypatch):
    _server(monkeypatch)
    env["chunks"] = 0
    env["report"]["errors"] = ["folderA: no access or not found (HTTP 404)"]
    with pytest.raises(RuntimeError, match="robot@demo-project.iam.gserviceaccount.com") as err:
        bootstrap.ensure_index()
    assert "folderA" not in str(err.value)  # IDs go to the log, not the page
