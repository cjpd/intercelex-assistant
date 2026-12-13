# Intercelex Assistant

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

- **One agent, three tools.** `agent.py` runs a standard Anthropic tool-use loop. If a tool fails, the error goes back to Claude so it can explain it to the user.
- **Knowledge base.** `knowledge/ingest.py` reads PDF, DOCX, TXT and MD files from `docs/`. It splits them into chunks and saves a BM25 keyword index to `data/index.pkl`.
- **Email.** Reminders and reports are sent over SMTP (for example Gmail with an App Password) to the addresses in `NOTIFY_EMAILS`.

## Setup (Windows / PowerShell)

Run every command from this folder (`company-agents/`). The `.env`, `docs/` and `data/` paths are relative to it.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env`:

| Variable | What to put |
|---|---|
| `ANTHROPIC_API_KEY` | API key from the Claude Console |
| `MODEL` | Claude model ID (default `claude-sonnet-4-6`) |
| `SMTP_USER` / `SMTP_PASSWORD` | Sending account and its App Password |
| `NOTIFY_EMAILS` | Default recipients, comma-separated |

## Run

```powershell
# 1. Put company documents in docs/ (they are git-ignored), then build the index
python -m knowledge.ingest

# 2. Start the chat UI
streamlit run ui.py
```

Run the ingest again whenever documents change, then restart Streamlit. The index is cached in memory.

## Data and secrets

`.env`, everything in `docs/`, and the index in `data/` are git-ignored. Company documents and keys must never be committed.

## Known limitations

- Legacy `.doc` files are not supported. Save them as `.docx`.
- Search is keyword-based (BM25), not semantic.
- Emails go to any address the model picks. Only the system prompt asks it to confirm with the user first.

## Roadmap (v1.1)

- Semantic search: ChromaDB with Voyage embeddings, swapped in behind `tools/search.py`.
- Google Drive sync: extend `knowledge/ingest.py`.
- More notification channels (Slack, push) in `tools/notify.py`.
- FastAPI backend and a proper frontend, reusing `agent.py`.
