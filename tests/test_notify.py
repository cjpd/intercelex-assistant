"""Email can only go to the configured team addresses."""
import pytest

import tools.notify as notify
from config import settings


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send_email", lambda to, subject, body, html=False: sent.append(to) or {"ok": True, "error": None})
    monkeypatch.setattr(settings, "notify_emails", "owner@example.com, staff@example.com")
    return sent


def test_default_goes_to_whole_team(outbox):
    assert notify.send_reminder("Hi", "Body")["sent_to"] == ["owner@example.com", "staff@example.com"]


def test_subset_of_team_is_allowed_any_case(outbox):
    result = notify.send_reminder("Hi", "Body", recipients=["Owner@Example.com"])
    assert result["ok"] is True and outbox == [["Owner@Example.com"]]


def test_outside_address_is_rejected_and_nothing_sent(outbox):
    result = notify.send_reminder("Hi", "Body", recipients=["owner@example.com", "stranger@evil.test"])
    assert result["ok"] is False
    assert "stranger@evil.test" in result["error"]
    assert outbox == []
