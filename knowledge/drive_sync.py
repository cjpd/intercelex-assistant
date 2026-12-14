"""Download allowlisted Google Drive folders into a local folder for ingest.

Only the folder (or file) IDs listed in DRIVE_FOLDER_IDS are read, recursively.
Access is read-only (drive.readonly scope) and uses your own Google account.

    python -m knowledge.drive_sync --list      # dry run: show what would sync
    python -m knowledge.drive_sync             # download new and changed files
    python -m knowledge.drive_sync --ingest    # sync, then rebuild the search index

Google Docs and Slides are exported as plain text, Google Sheets as .xlsx (all
tabs). PDFs, Word, Excel, TXT and MD files are downloaded as they are. Other
types (images, video, shortcuts) are skipped.

A manifest (.manifest.json in the sync folder) records each file's Drive name,
link and modified time. Unchanged files are not downloaded again, files removed
from Drive are deleted locally, and ingest uses the manifest to cite the Drive
name and link.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from config import settings

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
MANIFEST_NAME = ".manifest.json"

FOLDER_MIME = "application/vnd.google-apps.folder"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# Google-native type -> (export MIME type, local extension)
EXPORTS = {
    "application/vnd.google-apps.document": ("text/plain", ".txt"),
    "application/vnd.google-apps.presentation": ("text/plain", ".txt"),
    # xlsx, not CSV: CSV export returns only the first tab.
    "application/vnd.google-apps.spreadsheet": (XLSX_MIME, ".xlsx"),
}

# Regular files downloaded as they are: MIME type -> local extension
DOWNLOADS = {
    "application/pdf": ".pdf",
    DOCX_MIME: ".docx",
    XLSX_MIME: ".xlsx",
    "text/plain": ".txt",
    "text/markdown": ".md",
}

LIST_FIELDS = "nextPageToken, files(id, name, mimeType, modifiedTime, size, webViewLink)"
GET_FIELDS = "id, name, mimeType, modifiedTime, size, webViewLink"


# ---------------------------------------------------------------- auth

def get_service():
    """Build an authorized Drive API client, running the browser sign-in if needed."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    token_path = Path(settings.google_token_path)
    creds_path = Path(settings.google_credentials_path)
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                creds = None  # refresh token expired or revoked: sign in again
        if not creds or not creds.valid:
            if not creds_path.exists():
                raise FileNotFoundError(
                    f"OAuth client file not found at {creds_path}. "
                    "See 'Google Drive sync' in the README."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return build("drive", "v3", credentials=creds, cache_discovery=False)


# ---------------------------------------------------------------- listing

def _list_children(service, folder_id: str) -> list[dict]:
    items, page_token = [], None
    while True:
        resp = service.files().list(
            q=f"'{folder_id}' in parents and trashed = false",
            fields=LIST_FIELDS,
            pageSize=1000,
            pageToken=page_token,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        ).execute()
        items.extend(resp.get("files", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            return items


def walk(service, root_ids: list[str]) -> tuple[list[dict], list[str]]:
    """Return (files, errors) for everything under the allowlisted IDs.

    Each file dict gets a "path" (folder names joined by " / ") for display.
    An ID that cannot be read (no permission, not found) is reported in errors
    and skipped; the rest of the sync goes on.
    """
    files, errors, seen = [], [], set()
    for root_id in root_ids:
        try:
            root = service.files().get(
                fileId=root_id, fields=GET_FIELDS, supportsAllDrives=True
            ).execute()
        except Exception as e:
            errors.append(f"{root_id}: {_short_error(e)}")
            continue
        if root["mimeType"] != FOLDER_MIME:
            if root["id"] not in seen:
                seen.add(root["id"])
                files.append({**root, "path": ""})
            continue

        stack = [(root, root["name"])]
        while stack:
            folder, path = stack.pop()
            if folder["id"] in seen:
                continue
            seen.add(folder["id"])
            try:
                children = _list_children(service, folder["id"])
            except Exception as e:
                errors.append(f"{path}: {_short_error(e)}")
                continue
            for item in children:
                if item["mimeType"] == FOLDER_MIME:
                    stack.append((item, f"{path} / {item['name']}"))
                elif item["id"] not in seen:
                    seen.add(item["id"])
                    files.append({**item, "path": path})
    return files, errors


def _short_error(e: Exception) -> str:
    status = getattr(getattr(e, "resp", None), "status", None)
    if status in (403, 404):
        return f"no access or not found (HTTP {status})"
    return f"{type(e).__name__}: {str(e)[:200]}"


# ---------------------------------------------------------------- sync

def classify(f: dict) -> tuple[str, str | None, str | None]:
    """Return (action, export MIME or None, extension) for one Drive file."""
    mime = f["mimeType"]
    if mime in EXPORTS:
        export_mime, ext = EXPORTS[mime]
        return "export", export_mime, ext
    if mime in DOWNLOADS:
        return "download", None, DOWNLOADS[mime]
    return "skip", None, None


_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def local_name(f: dict, ext: str) -> str:
    """Flat, Windows-safe, unique filename: '<name>__<id prefix><ext>'.

    Drive allows duplicate names and characters Windows forbids; the ID suffix
    keeps files apart, and a flat layout avoids long nested paths.
    """
    stem = f["name"]
    if stem.lower().endswith(ext):
        stem = stem[: -len(ext)]
    stem = _UNSAFE.sub("_", stem).strip().rstrip(". ")[:80] or "file"
    return f"{stem}__{f['id'][:10]}{ext}"


def load_manifest(dest: Path) -> dict:
    path = dest / MANIFEST_NAME
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _fetch(service, f: dict, action: str, export_mime: str | None) -> bytes:
    if action == "export":
        return service.files().export(fileId=f["id"], mimeType=export_mime).execute()
    return service.files().get_media(fileId=f["id"], supportsAllDrives=True).execute()


def sync(service, root_ids: list[str], dest: str | Path, dry_run: bool = False) -> dict:
    """Mirror the allowlisted Drive files into dest. Returns a report dict."""
    dest = Path(dest)
    files, errors = walk(service, root_ids)
    report = {"listed": [], "downloaded": 0, "unchanged": 0, "removed": 0,
              "skipped": [], "errors": errors, "failed": []}

    if dry_run:
        for f in files:
            action, _, _ = classify(f)
            report["listed"].append({
                "path": f["path"], "name": f["name"], "mimeType": f["mimeType"],
                "size": f.get("size"), "modifiedTime": f.get("modifiedTime"), "action": action,
            })
        return report

    dest.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(dest)
    current_ids = set()

    for f in files:
        action, export_mime, ext = classify(f)
        if action == "skip":
            report["skipped"].append(f"{f['name']} ({f['mimeType']})")
            continue
        current_ids.add(f["id"])
        name = local_name(f, ext)
        old = manifest.get(f["id"])
        if old and old["modifiedTime"] == f.get("modifiedTime") and (dest / old["local"]).exists():
            report["unchanged"] += 1
            continue
        try:
            content = _fetch(service, f, action, export_mime)
        except Exception as e:
            report["failed"].append(f"{f['name']}: {_short_error(e)}")
            continue
        if isinstance(content, str):
            content = content.encode("utf-8")
        (dest / name).write_bytes(content)
        if old and old["local"] != name:
            (dest / old["local"]).unlink(missing_ok=True)
        manifest[f["id"]] = {
            "name": f["name"], "local": name, "modifiedTime": f.get("modifiedTime"),
            "link": f.get("webViewLink"), "path": f["path"],
        }
        report["downloaded"] += 1

    # Remove local copies of files that are gone from Drive. Skip this when any
    # folder failed to list, so a temporary error never deletes good files.
    if not errors:
        for file_id in list(manifest):
            if file_id not in current_ids:
                (dest / manifest[file_id]["local"]).unlink(missing_ok=True)
                del manifest[file_id]
                report["removed"] += 1

    (dest / MANIFEST_NAME).write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return report


# ---------------------------------------------------------------- CLI

def _print_report(report: dict, dry_run: bool) -> None:
    if dry_run:
        for row in report["listed"]:
            size = f"{int(row['size']) // 1024} KB" if row["size"] else "-"
            where = f"{row['path']} / " if row["path"] else ""
            print(f"[{row['action']:8}] {where}{row['name']}  ({row['mimeType']}, {size}, {row['modifiedTime']})")
        counts = {}
        for row in report["listed"]:
            counts[row["action"]] = counts.get(row["action"], 0) + 1
        print(f"\nWould sync {counts.get('download', 0) + counts.get('export', 0)} files, "
              f"skip {counts.get('skip', 0)}. Nothing was downloaded.")
    else:
        print(f"Downloaded {report['downloaded']}, unchanged {report['unchanged']}, "
              f"removed {report['removed']}, skipped {len(report['skipped'])} unsupported.")
        for line in report["failed"]:
            print(f"FAILED: {line}")
    for line in report["errors"]:
        print(f"NOT READ: {line}")
    if report["errors"] and not dry_run:
        print("Deletions were skipped because some folders could not be read.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--list", action="store_true", help="dry run: list files, download nothing")
    parser.add_argument("--ingest", action="store_true", help="rebuild the search index after syncing")
    args = parser.parse_args(argv)

    root_ids = settings.drive_folder_list
    if not root_ids:
        print("DRIVE_FOLDER_IDS is empty in .env. Add the folder IDs to sync (comma-separated).")
        return 1

    report = sync(get_service(), root_ids, settings.drive_sync_dir, dry_run=args.list)
    _print_report(report, dry_run=args.list)

    if args.ingest and not args.list:
        from knowledge.ingest import build_index
        build_index(docs_dir=settings.drive_sync_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
