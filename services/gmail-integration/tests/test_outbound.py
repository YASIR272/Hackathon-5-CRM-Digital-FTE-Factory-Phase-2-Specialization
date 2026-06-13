"""Unit tests for `services.gmail_integration.outbound` (T049)."""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import sys
from email import message_from_bytes
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parent.parent / "src" / "outbound.py"
spec = importlib.util.spec_from_file_location("outbound", _SRC)
assert spec and spec.loader
ob = importlib.util.module_from_spec(spec)
sys.modules["outbound"] = ob
spec.loader.exec_module(ob)


def _run(coro):
    return asyncio.run(coro)


def _decode_sent(send_client, idx: int = 0):
    """Pull the sent MIME blob back out and parse it for assertions."""

    raw_b64 = send_client.sent[idx]["raw_mime_b64url"]
    raw_bytes = base64.urlsafe_b64decode(raw_b64.encode("ascii"))
    return message_from_bytes(raw_bytes)


# ---------------------------------------------------------------------------
# build_reply_mime — header construction
# ---------------------------------------------------------------------------


def test_in_reply_to_uses_inbound_message_id():
    inbound = ob.InboundContext(
        thread_id="t-1",
        message_id="<abc@example.com>",
        subject="Hello",
    )
    reply = ob.OutboundReply(
        to="customer@example.com", body_text="hi", from_addr="support@crm.test"
    )
    msg, _ = ob.build_reply_mime(inbound=inbound, reply=reply)
    assert msg["In-Reply-To"] == "<abc@example.com>"


def test_message_id_normalized_to_angle_brackets():
    """Inbound id without brackets must be wrapped before threading
    use — strict client matching otherwise silently breaks the thread."""

    inbound = ob.InboundContext(
        thread_id="t-1", message_id="abc@example.com", subject="x"
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    msg, _ = ob.build_reply_mime(inbound=inbound, reply=reply)
    assert msg["In-Reply-To"] == "<abc@example.com>"
    assert "<abc@example.com>" in msg["References"]


def test_references_appends_inbound_when_chain_exists():
    inbound = ob.InboundContext(
        thread_id="t-1",
        message_id="<msg3@x>",
        references=("<msg1@x>", "<msg2@x>"),
        subject="x",
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    msg, _ = ob.build_reply_mime(inbound=inbound, reply=reply)
    refs = msg["References"].split()
    assert refs == ["<msg1@x>", "<msg2@x>", "<msg3@x>"]


def test_references_initialised_when_inbound_starts_thread():
    """Inbound is the first message in the thread → References should
    be the inbound's Message-ID alone (matches Gmail/Outlook behaviour)."""

    inbound = ob.InboundContext(
        thread_id="t-1", message_id="<first@x>", subject="x"
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    msg, _ = ob.build_reply_mime(inbound=inbound, reply=reply)
    assert msg["References"] == "<first@x>"


def test_references_dedupes_inbound_id():
    """If the inbound's own id is already in its References (some
    forwarding paths produce this), don't duplicate it."""

    inbound = ob.InboundContext(
        thread_id="t-1",
        message_id="<dup@x>",
        references=("<a@x>", "<dup@x>"),
        subject="x",
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    msg, _ = ob.build_reply_mime(inbound=inbound, reply=reply)
    refs = msg["References"].split()
    assert refs.count("<dup@x>") == 1


def test_minted_message_id_is_used_when_provided():
    inbound = ob.InboundContext(
        thread_id="t", message_id="<a@x>", subject="x"
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    msg, used = ob.build_reply_mime(
        inbound=inbound, reply=reply, minted_message_id="<custom@crm>"
    )
    assert used == "<custom@crm>"
    assert msg["Message-ID"] == "<custom@crm>"


def test_minted_message_id_is_unique_across_calls():
    inbound = ob.InboundContext(
        thread_id="t", message_id="<a@x>", subject="x"
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    _, id1 = ob.build_reply_mime(inbound=inbound, reply=reply)
    _, id2 = ob.build_reply_mime(inbound=inbound, reply=reply)
    assert id1 != id2
    assert id1.startswith("<") and id1.endswith(f"@{ob.CRM_MESSAGE_ID_DOMAIN}>")


def test_subject_prepends_re_when_absent():
    inbound = ob.InboundContext(
        thread_id="t", message_id="<a@x>", subject="Order question"
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    msg, _ = ob.build_reply_mime(inbound=inbound, reply=reply)
    assert msg["Subject"] == "Re: Order question"


def test_subject_does_not_double_prepend_re():
    inbound = ob.InboundContext(
        thread_id="t", message_id="<a@x>", subject="RE: Order question"
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    msg, _ = ob.build_reply_mime(inbound=inbound, reply=reply)
    assert msg["Subject"] == "RE: Order question"


def test_empty_inbound_message_id_is_rejected():
    inbound = ob.InboundContext(
        thread_id="t", message_id="   ", subject="x"
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    with pytest.raises(ValueError, match="Message-ID is empty"):
        ob.build_reply_mime(inbound=inbound, reply=reply)


# ---------------------------------------------------------------------------
# GmailOutboundSender — end-to-end with InMemoryGmailSendClient
# ---------------------------------------------------------------------------


def test_send_reply_passes_thread_id_to_client():
    client = ob.InMemoryGmailSendClient()
    sender = ob.GmailOutboundSender(send_client=client, user_id="me")
    inbound = ob.InboundContext(
        thread_id="THREAD-XYZ", message_id="<a@x>", subject="x"
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    sent = _run(sender.send_reply(inbound=inbound, reply=reply))

    assert client.sent[0]["thread_id"] == "THREAD-XYZ"
    assert sent.thread_id == "THREAD-XYZ"
    assert sent.gmail_message_id == "sent-1"


def test_sent_mime_carries_threading_headers():
    """Acceptance gate proxy: the bytes we ship to Gmail carry both
    threading signals."""

    client = ob.InMemoryGmailSendClient()
    sender = ob.GmailOutboundSender(send_client=client, user_id="me")
    inbound = ob.InboundContext(
        thread_id="t-1",
        message_id="<orig@cust>",
        references=("<intro@cust>",),
        subject="Help",
    )
    reply = ob.OutboundReply(
        to="cust@x.com", body_text="thanks!", from_addr="support@crm.test"
    )
    _run(sender.send_reply(inbound=inbound, reply=reply))

    msg = _decode_sent(client)
    assert msg["In-Reply-To"] == "<orig@cust>"
    assert msg["References"].split() == ["<intro@cust>", "<orig@cust>"]
    assert msg["Subject"] == "Re: Help"
    assert msg["To"] == "cust@x.com"
    assert msg["From"] == "support@crm.test"


def test_send_reply_raises_when_server_lands_in_different_thread():
    """The whole point of T049 is that the reply lands in the same
    thread — if Gmail returns a different threadId we must refuse to
    claim success rather than silently log an orphan."""

    class ThreadHijackingClient:
        def __init__(self):
            self.sent: list[dict] = []

        async def send(self, *, user_id, raw_mime_b64url, thread_id):
            self.sent.append({"thread_id": thread_id})
            return {"id": "x", "threadId": "DIFFERENT-THREAD"}

    sender = ob.GmailOutboundSender(send_client=ThreadHijackingClient())
    inbound = ob.InboundContext(
        thread_id="EXPECTED", message_id="<a@x>", subject="x"
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    with pytest.raises(RuntimeError, match="different threadId"):
        _run(sender.send_reply(inbound=inbound, reply=reply))


def test_cc_recipients_are_included_when_present():
    client = ob.InMemoryGmailSendClient()
    sender = ob.GmailOutboundSender(send_client=client)
    inbound = ob.InboundContext(
        thread_id="t", message_id="<a@x>", subject="x"
    )
    reply = ob.OutboundReply(
        to="c@x.com",
        body_text="hi",
        from_addr="s@x.com",
        cc=("manager@x.com", "auditor@x.com"),
    )
    _run(sender.send_reply(inbound=inbound, reply=reply))

    msg = _decode_sent(client)
    assert msg["Cc"] == "manager@x.com, auditor@x.com"


def test_cc_omitted_when_empty():
    client = ob.InMemoryGmailSendClient()
    sender = ob.GmailOutboundSender(send_client=client)
    inbound = ob.InboundContext(
        thread_id="t", message_id="<a@x>", subject="x"
    )
    reply = ob.OutboundReply(
        to="c@x.com", body_text="hi", from_addr="s@x.com"
    )
    _run(sender.send_reply(inbound=inbound, reply=reply))
    msg = _decode_sent(client)
    assert msg["Cc"] is None
