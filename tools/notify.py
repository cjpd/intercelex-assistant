"""Send email reminders or reports via SMTP.

v1.1 upgrade path: add a Slack webhook or push notification channel by
adding a new send_* function and a `channel` parameter to send_reminder.
"""
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import settings


def send_email(to: list[str], subject: str, body: str, html: bool = False) -> dict:
    """Send an email. Returns {"ok": bool, "error": str | None}."""
    if not settings.smtp_user or not settings.smtp_password:
        return {"ok": False, "error": "SMTP credentials not configured in .env"}

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.smtp_user
    msg["To"] = ", ".join(to)
    msg.attach(MIMEText(body, "html" if html else "plain"))

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
            server.starttls()
            server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(settings.smtp_user, to, msg.as_string())
        return {"ok": True, "error": None}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def send_reminder(
    subject: str,
    body: str,
    recipients: list[str] | None = None,
) -> dict:
    """Send a reminder email to the configured team (NOTIFY_EMAILS), or a subset of it.

    Only configured addresses can receive email, so a hosted app can't be used
    to send mail to anyone else.

    Returns {"ok": bool, "sent_to": list[str], "error": str | None}
    """
    team = settings.recipient_list
    allowed = {e.lower() for e in team}
    to = [r.strip() for r in recipients if r.strip()] if recipients else team
    if not to:
        return {"ok": False, "sent_to": [], "error": "No recipients configured"}
    blocked = [r for r in to if r.lower() not in allowed]
    if blocked:
        return {"ok": False, "sent_to": [],
                "error": f"Not a configured team address: {', '.join(blocked)}. "
                         f"Email can only go to: {', '.join(team) or '(none configured)'}."}
    result = send_email(to, subject=subject, body=body)
    return {**result, "sent_to": to}
