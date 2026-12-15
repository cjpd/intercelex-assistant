"""Make sure the search index exists and is fresh when the app starts.

On a hosted server the disk starts empty (the documents and index are never in
the repo), so the app syncs the Drive folders with the service account and
builds the index itself. It does that again once the index is older than
INDEX_REFRESH_HOURS.

On your own computer, with no service account set, it uses the index you built
with `python -m knowledge.drive_sync --ingest` and never opens a browser.
"""
import time
from pathlib import Path

from config import settings


def index_age_hours() -> float | None:
    path = Path(settings.index_path)
    if not path.exists():
        return None
    return (time.time() - path.stat().st_mtime) / 3600


def can_sync() -> bool:
    return bool(settings.google_service_account_json and settings.drive_folder_list)


def ensure_index() -> str:
    """Return "ready", "refreshed" or "stale" (refresh failed, old index kept).

    Raises RuntimeError with a setup hint when there is no index and none can be built.
    """
    age = index_age_hours()
    if age is not None and (age < settings.index_refresh_hours or not can_sync()):
        return "ready"
    if not can_sync():
        raise RuntimeError(
            "No search index yet. On a server, set GOOGLE_SERVICE_ACCOUNT_JSON and "
            "DRIVE_FOLDER_IDS so the app can read Drive. On your computer, run: "
            "python -m knowledge.drive_sync --ingest"
        )

    from knowledge import drive_sync
    from knowledge.ingest import build_index
    from tools.search import reset_cache

    try:
        report = drive_sync.sync(
            drive_sync.get_service(), settings.drive_folder_list, settings.drive_sync_dir,
            max_file_mb=settings.drive_max_file_mb,
        )
        print(f"Drive sync: downloaded {report['downloaded']}, unchanged {report['unchanged']}, "
              f"removed {report['removed']}, not read {len(report['errors'])}, "
              f"failed {len(report['failed'])}")
        chunks = build_index(docs_dir=settings.drive_sync_dir)
        if not chunks:
            raise RuntimeError(_nothing_synced_hint(report))
    except Exception as e:
        if age is not None:
            print(f"Index refresh failed, keeping the old index: {type(e).__name__}: {e}")
            return "stale"
        raise
    reset_cache()
    return "refreshed"


def _nothing_synced_hint(report: dict) -> str:
    from knowledge.drive_sync import service_account_email

    # Folder IDs go to the server log only, not to the page that viewers see.
    for line in report["errors"]:
        print(f"Drive folder not read: {line}")
    who = service_account_email() or "the service account"
    unread = f" {len(report['errors'])} folder(s) could not be read." if report["errors"] else ""
    return (f"No documents could be read from Drive.{unread} Make sure {who} has Viewer "
            f"access to the shared drive (or each folder in DRIVE_FOLDER_IDS).")
