"""Single Claude agent with three tools: search_docs, send_reminder, send_report.

The agent runs a standard tool-use loop:
  1. Send user message + conversation history to Claude
  2. If Claude calls a tool, execute it and send the result back
  3. Repeat until Claude returns a final text response

v1.1 upgrade path: this file stays the same. Add tools to TOOL_DEFINITIONS
and TOOL_HANDLERS to expand capabilities.
"""
import json
from datetime import datetime

import anthropic

from config import settings
from tools.search import search_docs
from tools.notify import send_reminder
from tools.report import send_report

client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    """Create the API client on first use, so importing this module needs no key."""
    global client
    if client is None:
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to .env.")
        client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    return client

SYSTEM_PROMPT = """You are the Intercelex assistant — a helpful, concise AI for a fertilizer company.
You help two people: the owner and one employee. Keep answers short and clear.

You have three tools:
- search_docs: search the company knowledge base (products, specs, pricing, safety sheets)
- send_reminder: email a reminder to the team
- send_report: format and email a report to the team

Rules:
- Always call search_docs before answering any product question. If results are empty, say so honestly.
- Company documents are in English and Spanish, and search matches exact words. If the first search
  finds little, search again with the query translated (e.g. "price list" / "lista de precios").
- Answer in the language the user writes in, even when the source document is in the other language.
- Cite the source document name when answering from documents, with its link when the result has one.
- Before sending any email, confirm the subject and recipients with the user unless they explicitly said "send it".
- Keep reminder and report emails concise and professional.
- Today's date: {today}{email_note}"""

EMAIL_OFF_NOTE = """

Email is not set up in this app, so send_reminder and send_report are unavailable.
If asked to send an email, say that email isn't configured yet."""

EMAIL_TOOLS = {"send_reminder", "send_report"}

TOOL_DEFINITIONS = [
    {
        "name": "search_docs",
        "description": "Search the company knowledge base (English and Spanish documents) for product info, specs, pricing, safety data, or any company document. Keyword search: use the product names and terms likely to appear in the document. Always call this before answering factual product questions.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "What to search for",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of results to return (default 5)",
                    "default": 5,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "send_reminder",
        "description": "Send an email reminder to the team. Use for task reminders, follow-ups, or alerts.",
        "input_schema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string", "description": "Email subject line"},
                "body": {"type": "string", "description": "Email body text"},
                "recipients": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional subset of the configured team addresses. Defaults to the whole team. Other addresses are rejected.",
                },
            },
            "required": ["subject", "body"],
        },
    },
    {
        "name": "send_report",
        "description": "Format and email a structured report to the team.",
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Report title"},
                "body": {"type": "string", "description": "Report content (markdown-style text is fine)"},
                "recipients": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional subset of the configured team addresses. Other addresses are rejected.",
                },
            },
            "required": ["title", "body"],
        },
    },
]

def active_tools() -> list[dict]:
    """Tools offered to Claude: the email tools only when SMTP and recipients are set."""
    if settings.email_enabled:
        return TOOL_DEFINITIONS
    return [t for t in TOOL_DEFINITIONS if t["name"] not in EMAIL_TOOLS]


TOOL_HANDLERS = {
    "search_docs": lambda args: search_docs(**args),
    "send_reminder": lambda args: send_reminder(**args),
    "send_report": lambda args: send_report(**args),
}


def chat(messages: list[dict]) -> tuple[str, list[dict]]:
    """Run one turn of the agent loop.

    Args:
        messages: full conversation history in Anthropic format

    Returns:
        (assistant_reply: str, updated_messages: list[dict])
    """
    system = SYSTEM_PROMPT.format(
        today=datetime.now().strftime("%Y-%m-%d"),
        email_note="" if settings.email_enabled else EMAIL_OFF_NOTE,
    )
    tools = active_tools()
    offered = {t["name"] for t in tools}

    while True:
        response = _get_client().messages.create(
            model=settings.model,
            max_tokens=4096,
            system=system,
            tools=tools,
            messages=messages,
        )

        # Append assistant turn
        messages = messages + [{"role": "assistant", "content": response.content}]

        if response.stop_reason == "end_turn":
            text = next(
                (b.text for b in response.content if b.type == "text"), ""
            )
            return text, messages

        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                handler = TOOL_HANDLERS.get(block.name) if block.name in offered else None
                is_error = False
                if handler is None:
                    result, is_error = {"error": f"Unknown tool: {block.name}"}, True
                else:
                    try:
                        result = handler(block.input)
                    except Exception as e:
                        # Report the failure to Claude instead of crashing the turn,
                        # so it can explain the problem (e.g. "index not built yet").
                        result = {"error": f"{type(e).__name__}: {e}"}
                        is_error = True
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result),
                    "is_error": is_error,
                })
            messages = messages + [{"role": "user", "content": tool_results}]
            continue

        # Unexpected stop reason
        break

    return "", messages
