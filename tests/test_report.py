"""Report formatting and email hand-off, with SMTP replaced by a fake."""
import tools.notify as notify
from config import settings
from tools.report import format_report, send_report


def test_format_report_has_title_rule_and_body():
    text = format_report("Weekly sales", "Sold 40 bags.")
    assert "Weekly sales" in text
    assert "=" * 60 in text
    assert text.endswith("Sold 40 bags.")


def test_send_report_emails_default_recipients(monkeypatch):
    sent = {}

    def fake_send_email(to, subject, body, html=False):
        sent.update(to=to, subject=subject, body=body)
        return {"ok": True, "error": None}

    monkeypatch.setattr(notify, "send_email", fake_send_email)
    monkeypatch.setattr(settings, "notify_emails", "owner@example.com, staff@example.com")

    result = send_report("Stock check", "All good.")

    assert result["ok"] is True
    assert sent["to"] == ["owner@example.com", "staff@example.com"]
    assert sent["subject"] == "[Intercelex Report] Stock check"
    assert "All good." in sent["body"]


def test_send_email_without_credentials_fails_cleanly(monkeypatch):
    monkeypatch.setattr(settings, "smtp_user", "")
    monkeypatch.setattr(settings, "smtp_password", "")
    result = notify.send_email(["a@example.com"], "s", "b")
    assert result == {"ok": False, "error": "SMTP credentials not configured in .env"}
