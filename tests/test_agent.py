"""Agent tool-use loop, driven by a fake Anthropic client (no network, no key)."""
import json
from types import SimpleNamespace as NS

import pytest

import agent
from config import settings


def _tool_use(name, tool_input, tool_id="t1"):
    return NS(stop_reason="tool_use", content=[NS(type="tool_use", id=tool_id, name=name, input=tool_input)])


def _final(text):
    return NS(stop_reason="end_turn", content=[NS(type="text", text=text)])


@pytest.fixture
def fake_client(monkeypatch):
    """Replace the API client; the test sets `responses` to the replies to return."""
    state = NS(responses=[], calls=[])

    def create(**kwargs):
        state.calls.append(kwargs)
        return state.responses.pop(0)

    monkeypatch.setattr(agent, "client", NS(messages=NS(create=create)))
    return state


def test_plain_answer(fake_client):
    fake_client.responses = [_final("Hello!")]
    reply, messages = agent.chat([{"role": "user", "content": "hi"}])
    assert reply == "Hello!"
    assert messages[-1]["role"] == "assistant"


def test_tool_result_is_sent_back_to_claude(fake_client, monkeypatch):
    monkeypatch.setitem(agent.TOOL_HANDLERS, "search_docs", lambda args: [{"text": "x", "source": "a.md"}])
    fake_client.responses = [_tool_use("search_docs", {"query": "urea"}), _final("Found it.")]

    reply, messages = agent.chat([{"role": "user", "content": "urea?"}])

    assert reply == "Found it."
    result = messages[2]["content"][0]
    assert result["tool_use_id"] == "t1"
    assert result["is_error"] is False
    assert json.loads(result["content"]) == [{"text": "x", "source": "a.md"}]


def test_tool_exception_becomes_error_result(fake_client, monkeypatch):
    def broken(args):
        raise FileNotFoundError("Index not found")

    monkeypatch.setitem(agent.TOOL_HANDLERS, "search_docs", broken)
    fake_client.responses = [_tool_use("search_docs", {"query": "urea"}), _final("The index is not built yet.")]

    reply, messages = agent.chat([{"role": "user", "content": "urea?"}])

    assert reply == "The index is not built yet."
    result = messages[2]["content"][0]
    assert result["is_error"] is True
    assert "FileNotFoundError" in result["content"]


def test_unknown_tool_becomes_error_result(fake_client):
    fake_client.responses = [_tool_use("delete_everything", {}), _final("I can't do that.")]
    _, messages = agent.chat([{"role": "user", "content": "go"}])
    assert messages[2]["content"][0]["is_error"] is True


def test_missing_api_key_gives_clear_error(monkeypatch):
    monkeypatch.setattr(agent, "client", None)
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        agent.chat([{"role": "user", "content": "hi"}])


def test_email_tools_hidden_until_email_is_configured(fake_client, monkeypatch):
    monkeypatch.setattr(settings, "smtp_user", "")
    fake_client.responses = [_tool_use("send_reminder", {"subject": "s", "body": "b"}), _final("Email isn't set up.")]

    _, messages = agent.chat([{"role": "user", "content": "remind the team"}])

    offered = [t["name"] for t in fake_client.calls[0]["tools"]]
    assert offered == ["search_docs"]
    assert "Email is not set up" in fake_client.calls[0]["system"]
    assert messages[2]["content"][0]["is_error"] is True  # a call to a hidden tool is refused


def test_email_tools_offered_when_configured(fake_client, monkeypatch):
    monkeypatch.setattr(settings, "smtp_user", "bot@example.com")
    monkeypatch.setattr(settings, "smtp_password", "app-password")
    monkeypatch.setattr(settings, "notify_emails", "owner@example.com")
    fake_client.responses = [_final("ok")]
    agent.chat([{"role": "user", "content": "hi"}])
    assert {t["name"] for t in fake_client.calls[0]["tools"]} == {"search_docs", "send_reminder", "send_report"}
