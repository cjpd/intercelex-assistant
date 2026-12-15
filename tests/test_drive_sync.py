"""Drive sync against an in-memory fake of the Drive v3 API (no network, no Google account)."""
import json
import re

import pytest

from knowledge import drive_sync
from knowledge.drive_sync import FOLDER_MIME, XLSX_MIME, local_name, sync

DOC = "application/vnd.google-apps.document"
SHEET = "application/vnd.google-apps.spreadsheet"
PDF = "application/pdf"
PNG = "image/png"


class Forbidden(Exception):
    def __init__(self):
        super().__init__("forbidden")
        self.resp = type("Resp", (), {"status": 403})()


class _Call:
    def __init__(self, fn):
        self._fn = fn

    def execute(self):
        return self._fn()


class FakeDrive:
    """Just enough of service.files() for drive_sync. Lists 2 items per page to test paging."""

    PAGE = 2

    def __init__(self):
        self.items = {}      # id -> metadata (with "parent")
        self.content = {}    # id -> bytes
        self.forbidden = set()
        self.fetched = []    # (id, method, mime)

    def add(self, id, name, mime, parent=None, modified="2026-01-01T00:00:00Z", content=b""):
        self.items[id] = {"id": id, "name": name, "mimeType": mime, "parent": parent,
                          "modifiedTime": modified, "webViewLink": f"https://drive.test/{id}"}
        if not mime.startswith("application/vnd.google-apps."):
            self.items[id]["size"] = str(len(content))  # Drive has no size for native files
        self.content[id] = content

    def files(self):
        return self

    def _meta(self, id):
        return {k: v for k, v in self.items[id].items() if k != "parent"}

    def get(self, fileId, fields=None, supportsAllDrives=None):
        assert supportsAllDrives is True

        def run():
            if fileId in self.forbidden or fileId not in self.items:
                raise Forbidden()
            return self._meta(fileId)
        return _Call(run)

    def list(self, q, fields, pageSize, pageToken, supportsAllDrives, includeItemsFromAllDrives):
        assert supportsAllDrives is True and includeItemsFromAllDrives is True
        parent = re.match(r"'([^']+)' in parents", q).group(1)

        def run():
            if parent in self.forbidden:
                raise Forbidden()
            kids = [self._meta(i) for i, m in self.items.items() if m["parent"] == parent]
            start = int(pageToken or 0)
            page = {"files": kids[start:start + self.PAGE]}
            if start + self.PAGE < len(kids):
                page["nextPageToken"] = str(start + self.PAGE)
            return page
        return _Call(run)

    def export(self, fileId, mimeType):
        def run():
            self.fetched.append((fileId, "export", mimeType))
            return self.content[fileId]
        return _Call(run)

    def get_media(self, fileId, supportsAllDrives=None):
        def run():
            self.fetched.append((fileId, "media", None))
            return self.content[fileId]
        return _Call(run)


@pytest.fixture
def drive():
    d = FakeDrive()
    d.add("root", "Shared drive root", FOLDER_MIME)
    d.add("contacts", "Contact List.xlsx", XLSX_MIME, parent="root", content=b"private")
    d.add("prices", "Price List", FOLDER_MIME, parent="root")
    d.add("pricedoc", "Lista de Precios Demo", SHEET, parent="prices", content=b"xlsx-bytes")
    d.add("flyer", "GreenGrow Flyer.pdf", PDF, parent="prices", content=b"%PDF flyer")
    d.add("photo", "bag.png", PNG, parent="prices", content=b"png")
    d.add("sub", "Programs", FOLDER_MIME, parent="prices")
    d.add("program", "Programa Demo", DOC, parent="sub", content="Texto del programa".encode())
    d.add("secret", "Crop Specific Info", FOLDER_MIME, parent="root")
    d.forbidden.add("secret")
    return d


def _manifest(dest):
    return json.loads((dest / ".manifest.json").read_text(encoding="utf-8"))


def test_dry_run_lists_without_downloading(drive, tmp_path):
    report = sync(drive, ["prices"], tmp_path / "out", dry_run=True)
    names = {row["name"]: row["action"] for row in report["listed"]}
    assert names == {
        "Lista de Precios Demo": "export",
        "GreenGrow Flyer.pdf": "download",
        "bag.png": "skip",
        "Programa Demo": "export",
    }
    assert drive.fetched == []
    assert not (tmp_path / "out").exists()


def test_sync_downloads_exports_and_recurses(drive, tmp_path):
    dest = tmp_path / "out"
    report = sync(drive, ["prices"], dest)

    assert report["downloaded"] == 3 and report["errors"] == []
    assert report["skipped"] == ["bag.png (image/png)"]
    fetched = {f[0]: (f[1], f[2]) for f in drive.fetched}
    assert fetched["pricedoc"] == ("export", XLSX_MIME)  # Sheets -> xlsx (all tabs)
    assert fetched["program"] == ("export", "text/plain")
    assert fetched["flyer"] == ("media", None)

    manifest = _manifest(dest)
    assert manifest["program"]["name"] == "Programa Demo"
    assert manifest["program"]["link"] == "https://drive.test/program"
    assert (dest / manifest["program"]["local"]).read_bytes() == "Texto del programa".encode()
    assert manifest["pricedoc"]["local"].endswith(".xlsx")


def test_only_allowlisted_folders_are_read(drive, tmp_path):
    sync(drive, ["prices"], tmp_path / "out")
    assert "contacts" not in {f[0] for f in drive.fetched}


def test_second_sync_skips_unchanged_updates_changed_removes_deleted(drive, tmp_path):
    dest = tmp_path / "out"
    sync(drive, ["prices"], dest)
    flyer_file = dest / _manifest(dest)["flyer"]["local"]
    drive.fetched.clear()

    drive.items["program"]["modifiedTime"] = "2026-02-01T00:00:00Z"
    drive.content["program"] = b"Texto nuevo"
    del drive.items["flyer"]

    report = sync(drive, ["prices"], dest)

    assert report["downloaded"] == 1 and report["unchanged"] == 1 and report["removed"] == 1
    assert [f[0] for f in drive.fetched] == ["program"]
    assert not flyer_file.exists()
    assert "flyer" not in _manifest(dest)


def test_unreadable_folder_is_reported_and_blocks_deletions(drive, tmp_path):
    dest = tmp_path / "out"
    sync(drive, ["prices"], dest)
    del drive.items["flyer"]

    report = sync(drive, ["secret", "prices"], dest)

    assert len(report["errors"]) == 1 and "403" in report["errors"][0]
    assert report["removed"] == 0  # a failed listing must never delete good files
    assert "flyer" in _manifest(dest)


def test_local_names_are_safe_and_unique():
    a = local_name({"id": "abcdefghijKLM", "name": 'Demo Product: "v2"/final'}, ".txt")
    b = local_name({"id": "zzzzzzzzzzKLM", "name": 'Demo Product: "v2"/final'}, ".txt")
    assert a != b
    assert not re.search(r'[<>:"/\\|?*]', a)
    assert local_name({"id": "id12345678", "name": "Flyer.pdf"}, ".pdf") == "Flyer__id12345678.pdf"


def test_cli_refuses_without_allowlist(monkeypatch, capsys):
    monkeypatch.setattr(drive_sync.settings, "drive_folder_ids", "")
    assert drive_sync.main([]) == 1
    assert "DRIVE_FOLDER_IDS" in capsys.readouterr().out


def test_downloads_over_the_size_limit_are_skipped(drive, tmp_path):
    drive.add("art", "Print Label FINAL.pdf", PDF, parent="prices", content=b"x" * 3 * 1024 * 1024)
    dest = tmp_path / "out"

    listed = sync(drive, ["prices"], dest, dry_run=True, max_file_mb=2)["listed"]
    assert {r["name"]: r["action"] for r in listed}["Print Label FINAL.pdf"] == "too_large"

    report = sync(drive, ["prices"], dest, max_file_mb=2)
    assert report["too_large"] == ["Print Label FINAL.pdf (3 MB)"]
    assert "art" not in _manifest(dest)
    assert ("art", "media", None) not in drive.fetched
    # Small files still sync, and Google Docs (no size) are exported.
    assert "flyer" in _manifest(dest) and "program" in _manifest(dest)


def test_service_account_is_used_when_configured(monkeypatch):
    import google.oauth2.service_account as sa
    import googleapiclient.discovery as discovery
    from config import settings

    seen = {}
    monkeypatch.setattr(settings, "google_service_account_json",
                        json.dumps({"type": "service_account", "client_email": "robot@demo.iam.gserviceaccount.com"}))
    monkeypatch.setattr(sa.Credentials, "from_service_account_info",
                        classmethod(lambda cls, info, scopes: seen.update(info=info, scopes=scopes) or "creds"))
    monkeypatch.setattr(discovery, "build", lambda *a, **k: seen.update(creds=k["credentials"]) or "service")

    assert drive_sync.get_service() == "service"
    assert seen["scopes"] == ["https://www.googleapis.com/auth/drive.readonly"]
    assert seen["creds"] == "creds"
    assert drive_sync.service_account_email() == "robot@demo.iam.gserviceaccount.com"


def test_bad_service_account_json_gives_clear_error(monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "google_service_account_json", "{not json")
    with pytest.raises(ValueError, match="not valid JSON"):
        drive_sync.get_service()
