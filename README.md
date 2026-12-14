# Intercelex Assistant

[![tests](https://github.com/cjpd/intercelex-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/cjpd/intercelex-assistant/actions/workflows/tests.yml)

An internal AI assistant for Intercelex, a fertilizer company. It answers questions from company documents (products, specs, pricing, safety sheets) and emails reminders and reports to the team. It is built for two users: the owner and one employee.

## How it works

```
Streamlit chat (ui.py)
        │
        ▼
Claude agent loop (agent.py) ── tools ──┬─ search_docs   → BM25 index            (tools/search.py)
                                        ├─ send_reminder → SMTP email            (tools/notify.py)
                                        └─ send_report   → formatted SMTP email  (tools/report.py)

Google Drive (allowlisted folders, read-only) ──drive_sync──▶ drive_docs/ ──ingest──▶ data/index.pkl
```

- **One agent, three tools.** `agent.py` runs a standard Anthropic tool-use loop. If a tool fails, the error goes back to Claude as an `is_error` tool result, so Claude can explain it instead of the chat crashing.
- **Knowledge base.** `knowledge/ingest.py` reads PDF, DOCX, XLSX, TXT and MD files. It splits them into overlapping chunks and saves a BM25 keyword index to `data/index.pkl`. Spreadsheet rows are stored as `Header: value | Header: value`, so a price stays attached to its product name.
- **Drive sync.** `knowledge/drive_sync.py` mirrors only the allowlisted Google Drive folders, read-only. It exports Google Docs and Slides as text and Google Sheets as Excel (all tabs), and only downloads files that changed.
- **Bilingual.** The documents are in English and Spanish. Search ignores accents (`catalogo` matches `Catálogo`), and Claude retries a search in the other language when results are thin, then answers in the user's language.
- **Grounded answers.** The system prompt makes Claude search before answering product questions, cite the source document (with its Drive link), and say so when nothing is found.
- **Email.** Reminders and reports are sent over SMTP (for example Gmail with an App Password) to the addresses in `NOTIFY_EMAILS`.

## Design decisions

The first design was a multi-agent system: an orchestrator routing to a knowledge-base agent and a personal-assistant agent, with a vector database, Google Drive and Calendar MCP servers, FastAPI and a scheduler. I replaced it with the smallest design that does the job for two users:

| Decision | Why |
|---|---|
| **One agent, not an orchestrator with sub-agents** | Three tools fit easily in one context. Routing adds a model call, latency and a new place to fail, with no benefit at this size. |
| **BM25 keyword search, not embeddings** | Questions are about product names, grades (`46-0-0`) and prices: exact terms that keyword search handles well. No embedding API, no vector database, and the index rebuilds in seconds. |
| **Drive sync to a local folder, not live Drive search** | The company's documents live in a shared Drive, many of them Google Sheets and Docs in two languages. Syncing allowlisted folders to disk keeps search fast and offline, and keeps customer lists and finance folders out of the index. Only changed files are downloaded again. |
| **Email, not a calendar or push integration** | Both users already live in email. SMTP is one standard-library module. |
| **Streamlit, not FastAPI plus a frontend** | A working chat UI in about 40 lines. `agent.chat()` has no UI code, so a real API can replace it later. |

Each choice has a clear upgrade path behind the same tool interface: see the roadmap.

## Try it with sample data

`samples/` holds made-up product sheets, a safety summary and an application guide, so you can run the assistant without any company documents.

Run every command from this folder. The `.env`, `docs/` and `data/` paths are relative to it.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # then set ANTHROPIC_API_KEY in .env

$env:DOCS_DIR = "./samples"
python -m knowledge.ingest
streamlit run ui.py
```

Questions to try:

- "How much is a 50 kg bag of urea, and is there free delivery?"
- "What PPE do I need when handling urea?"
- "What should I put on greenhouse tomatoes to prevent blossom-end rot?"

## Setup with real documents

Put company documents in `docs/` (git-ignored), make sure `DOCS_DIR` is not set to `./samples`, and edit `.env`:

| Variable | What to put |
|---|---|
| `ANTHROPIC_API_KEY` | API key from the Claude Console |
| `MODEL` | Claude model ID (default `claude-sonnet-5-5`) |
| `SMTP_USER` / `SMTP_PASSWORD` | Sending account and its App Password |
| `NOTIFY_EMAILS` | Default recipients, comma-separated |

Then run `python -m knowledge.ingest` and `streamlit run ui.py`. Run the ingest again whenever documents change, and after upgrading (the tokenizer changed), then restart Streamlit. The index is cached in memory.

## Google Drive sync

The sync reads only the folders you list, with read-only access, using your own Google account.

**One-time Google Cloud setup (about 10 minutes):**

1. In the [Google Cloud console](https://console.cloud.google.com/), create a project (any name, e.g. `intercelex-assistant`).
2. **APIs & Services → Library**: enable the **Google Drive API**.
3. **Google Auth Platform → Branding / Audience**: user type **External**, then add your own Google address under **Test users**.
4. **Google Auth Platform → Clients → Create client**: type **Desktop app**. Download the JSON and save it as `.secrets/credentials.json` (git-ignored).

**Choose the folders.** Open each folder in Drive. Its ID is the part of the URL after `/folders/`. Put the IDs in `.env`:

```
DRIVE_FOLDER_IDS=<folder id>,<folder id>
DOCS_DIR=./drive_docs
```

List only product folders (price lists, safety sheets, programs, brochures). Leave out customer lists, contacts, sales and finance.

**Run it:**

```powershell
python -m knowledge.drive_sync --list     # dry run: shows what would sync, downloads nothing
python -m knowledge.drive_sync --ingest   # download new and changed files, then rebuild the index
```

The first run opens a browser to sign in and allow read-only access. The token is saved in `.secrets/token.json` (git-ignored).

Notes:
- While the Google app is in **Testing** status, Google expires the sign-in after 7 days, so the sync asks you to sign in again about once a week. A service account added to the shared drive avoids that (it needs a drive manager to add it).
- Downloads over `DRIVE_MAX_FILE_MB` (default 25) are skipped. Print-ready artwork can be 100 MB with almost no searchable text.
- A folder you can't open is reported and skipped. Local copies are never deleted in a run where any folder failed.
- Files with little text are listed after the ingest: under 200 characters, or PDFs under 500 characters a page (scans, or tables pasted as images). They can be found by name, but their numbers need OCR or a text version to be searchable.

## Tests

```powershell
pip install -r requirements-dev.txt
pytest
```

The tests need no API key, SMTP account or network:

- **Search:** ingests `samples/` and checks that each query returns the right document.
- **Drive sync:** uses a fake Drive API to check paging, folder recursion, exports, the allowlist, change detection, deletions and unreadable folders.
- **Ingest:** checks Excel rows, accent folding, Drive citations and that a broken file doesn't stop the ingest.
- **Agent loop:** uses a fake Anthropic client to check tool results, tool errors and unknown tools.
- **Reports:** checks formatting and the email hand-off with SMTP replaced by a fake.

GitHub Actions runs them on Python 3.11–3.13 for every push and pull request.

## Data and secrets

`.env`, `.secrets/` (Google credentials and token), everything in `docs/` and `drive_docs/`, and the index in `data/` are git-ignored. Company documents and keys must never be committed. Everything in `samples/` is fictional.

## Known limitations

- Legacy `.doc` and `.xls` files are skipped. Save them as `.docx` or `.xlsx`.
- Scanned or image-only PDFs aren't searchable without OCR.
- Search is keyword-based, so synonyms ("nitrogen fertilizer" for "urea") match less well than with embeddings, and an English question only finds a Spanish document when Claude retries in Spanish.
- Emails go to any address the model picks. Only the system prompt asks it to confirm with the user first.

## Roadmap (v1.1)

- Semantic search: ChromaDB with Voyage embeddings, swapped in behind `tools/search.py`.
- Recipient allowlist for email tools.
- OCR for scanned PDFs.
- Multilingual embeddings, so English questions find Spanish documents directly.
- More notification channels (Slack, push) in `tools/notify.py`.
- FastAPI backend and a proper frontend, reusing `agent.py`.
