"""Unit tests for `services.gmail_integration.watch_renewer` (T047)."""

from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parent.parent / "src" / "watch_renewer.py"
spec = importlib.util.spec_from_file_location("watch_renewer", _SRC)
assert spec and spec.loader
watch_renewer = importlib.util.module_from_spec(spec)
sys.modules["watch_renewer"] = watch_renewer
spec.loader.exec_module(watch_renewer)


class _FakeClient:
    """Records every watch() call and returns a synthetic Gmail body."""

    def __init__(self, history_id: int = 99, expiration_ms: int = 1_714_579_200_000) -> None:
        self.calls = []
        self._history_id = history_id
        self._expiration_ms = expiration_ms

    def watch(self, *, mailbox, body):
        self.calls.append({"mailbox": mailbox, "body": body})
        return {"historyId": str(self._history_id), "expiration": str(self._expiration_ms)}


# ---------------------------------------------------------------------------
# renew_watch — happy path + log assertion
# ---------------------------------------------------------------------------


def test_renew_watch_calls_api_and_emits_event(caplog):
    client = _FakeClient(history_id=42)
    caplog.set_level(logging.INFO, logger=watch_renewer.logger.name)

    result = watch_renewer.renew_watch(
        mailbox="support@example.com",
        topic="projects/p/topics/gmail-updates",
        label_ids=("INBOX",),
        client=client,
    )

    assert result.mailbox == "support@example.com"
    assert result.history_id == 42
    assert result.topic == "projects/p/topics/gmail-updates"
    assert result.label_ids == ("INBOX",)

    assert len(client.calls) == 1
    body = client.calls[0]["body"]
    assert body["topicName"] == "projects/p/topics/gmail-updates"
    assert body["labelIds"] == ["INBOX"]
    assert body["labelFilterAction"] == "include"

    renewal_records = [
        r for r in caplog.records if getattr(r, "event", None) == "gmail.watch.renewed"
    ]
    assert len(renewal_records) == 1
    rec = renewal_records[0]
    assert rec.mailbox == "support@example.com"
    assert rec.history_id == 42
    assert rec.topic == "projects/p/topics/gmail-updates"


def test_renew_watch_with_multiple_labels():
    client = _FakeClient()
    result = watch_renewer.renew_watch(
        mailbox="m@x.com",
        topic="projects/p/topics/t",
        label_ids=("INBOX", "Label_42"),
        client=client,
    )
    assert result.label_ids == ("INBOX", "Label_42")
    assert client.calls[0]["body"]["labelIds"] == ["INBOX", "Label_42"]


# ---------------------------------------------------------------------------
# Label parsing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, ("INBOX",)),
        ("", ("INBOX",)),
        ("   ", ("INBOX",)),
        ("INBOX", ("INBOX",)),
        ("INBOX,Label_1", ("INBOX", "Label_1")),
        (" INBOX , Label_1 ", ("INBOX", "Label_1")),
    ],
)
def test_parse_label_ids(raw, expected):
    assert watch_renewer._parse_label_ids(raw) == expected


# ---------------------------------------------------------------------------
# main() CLI surface
# ---------------------------------------------------------------------------


def test_main_returns_64_when_required_env_missing(monkeypatch, caplog):
    monkeypatch.delenv(watch_renewer.ENV_MAILBOX, raising=False)
    monkeypatch.delenv(watch_renewer.ENV_PUBSUB_TOPIC, raising=False)
    caplog.set_level(logging.ERROR, logger=watch_renewer.logger.name)

    rc = watch_renewer.main([])
    assert rc == 64
    bad_records = [
        r for r in caplog.records if getattr(r, "event", None) == "gmail.watch.config_invalid"
    ]
    assert len(bad_records) == 1


def test_main_renews_when_env_complete(monkeypatch, caplog):
    monkeypatch.setenv(watch_renewer.ENV_MAILBOX, "m@x.com")
    monkeypatch.setenv(watch_renewer.ENV_PUBSUB_TOPIC, "projects/p/topics/t")

    fake_client = _FakeClient()
    monkeypatch.setattr(watch_renewer, "_build_default_client", lambda: fake_client)
    caplog.set_level(logging.INFO, logger=watch_renewer.logger.name)

    rc = watch_renewer.main([])
    assert rc == 0
    assert len(fake_client.calls) == 1
    renewal_records = [
        r for r in caplog.records if getattr(r, "event", None) == "gmail.watch.renewed"
    ]
    assert len(renewal_records) == 1


def test_main_returns_1_on_renewal_failure(monkeypatch, caplog):
    monkeypatch.setenv(watch_renewer.ENV_MAILBOX, "m@x.com")
    monkeypatch.setenv(watch_renewer.ENV_PUBSUB_TOPIC, "projects/p/topics/t")

    class _BoomClient:
        def watch(self, *, mailbox, body):
            raise RuntimeError("upstream 503")

    monkeypatch.setattr(watch_renewer, "_build_default_client", lambda: _BoomClient())
    caplog.set_level(logging.ERROR, logger=watch_renewer.logger.name)

    rc = watch_renewer.main([])
    assert rc == 1
    fail_records = [
        r for r in caplog.records if getattr(r, "event", None) == "gmail.watch.renewal_failed"
    ]
    assert len(fail_records) == 1
    assert "upstream 503" in fail_records[0].error
