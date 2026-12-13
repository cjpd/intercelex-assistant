"""Format and optionally email structured reports.

v1: plain-text and simple HTML reports, delivered via email.
v1.1: add PDF export with reportlab or weasyprint.
"""
from datetime import datetime

from tools.notify import send_reminder


REPORT_HEADER = """
Intercelex — {title}
Generated: {date}
{rule}

{body}
"""


def format_report(title: str, body: str) -> str:
    return REPORT_HEADER.format(
        title=title,
        date=datetime.now().strftime("%Y-%m-%d %H:%M"),
        rule="=" * 60,
        body=body,
    ).strip()


def send_report(
    title: str,
    body: str,
    recipients: list[str] | None = None,
) -> dict:
    """Format a report and email it.

    Returns {"ok": bool, "sent_to": list[str], "error": str | None}
    """
    text = format_report(title, body)
    return send_reminder(
        subject=f"[Intercelex Report] {title}",
        body=text,
        recipients=recipients,
    )
