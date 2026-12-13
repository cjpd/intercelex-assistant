# Intercelex Assistant

[![tests](https://github.com/cjpd/intercelex-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/cjpd/intercelex-assistant/actions/workflows/tests.yml)

An internal AI assistant for Intercelex, a fertilizer company. It answers questions from company documents (products, specs, pricing, safety sheets) and emails reminders and reports to the team. It is built for two users: the owner and one employee.

## How it works

```
Streamlit chat (ui.py)
        │
        ▼
Claude agent loop (agent.py) ── tools ──┬─ search_docs   → BM25 index over docs/  (tools/search.py)
                                        ├─ send_reminder → SMTP email             (tools/notify.py)
                                        └─ send_report   → formatted SMTP email   (tools/report.py)
```

- **One agent, three tools.** `agent.py` runs a standard Anthropic tool-use loop. If a tool fails, the error goes back to Claude as an `is_error` tool result, so Claude can explain it instead of the chat crashing.
- **Knowledge base.** `knowledge/ingest.py` reads PDF, DOCX, TXT and MD files. It splits them into overlapping chunks and saves a BM25 keyword index to `data/index.pkl`.
- **Grounded answers.** The system prompt makes Claude search before answering product questions, cite the source file, and say so when nothing is found.
- **Email.** Reminders and reports are sent over SMTP (for example Gmail with an App Password) to the addresses in `NOTIFY_EMAILS`.

## Design decisions

The first design was a multi-agent system: an orchestrator routing to a knowledge-base agent and a personal-assistant agent, with a vector database, Google Drive and Calendar MCP servers, FastAPI and a scheduler. I replaced it with the smallest design that does the job for two users:

| Decision | Why |
|---|---|
| **One agent, not an orchestrator with sub-agents** | Three tools fit easily in one context. Routing adds a model call, latency and a new place to fail, with no benefit at this size. |
| **BM25 keyword search, not embeddings** | Questions are about product names, grades (`46-0-0`) and prices: exact terms that keyword search handles well. No embedding API, no vector database, and the index rebuilds in seconds. |
| **Local `docs/` folder, not Drive sync** | The document set is small and changes rarely. Re-running the ingest is simpler than OAuth and a sync job. |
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

Then run `python -m knowledge.ingest` and `streamlit run ui.py`. Run the ingest again whenever documents change, then restart Streamlit. The index is cached in memory.

## Tests

```powershell
pip install -r requirements-dev.txt
pytest
```

The tests need no API key, SMTP account or network:

- **Search:** ingests `samples/` and checks that each query returns the right document.
- **Agent loop:** uses a fake Anthropic client to check tool results, tool errors and unknown tools.
- **Reports:** checks formatting and the email hand-off with SMTP replaced by a fake.

GitHub Actions runs them on Python 3.11–3.13 for every push and pull request.

## Data and secrets

`.env`, everything in `docs/`, and the index in `data/` are git-ignored. Company documents and keys must never be committed. Everything in `samples/` is fictional.

## Known limitations

- Legacy `.doc` files are skipped. Save them as `.docx`.
- Search is keyword-based, so synonyms ("nitrogen fertilizer" for "urea") match less well than with embeddings.
- Emails go to any address the model picks. Only the system prompt asks it to confirm with the user first.

## Roadmap (v1.1)

- Semantic search: ChromaDB with Voyage embeddings, swapped in behind `tools/search.py`.
- Recipient allowlist for email tools.
- Google Drive sync: extend `knowledge/ingest.py`.
- More notification channels (Slack, push) in `tools/notify.py`.
- FastAPI backend and a proper frontend, reusing `agent.py`.
