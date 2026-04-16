"""E2E tests for the email (Gmail) channel."""

import pytest


class TestEmailChannelE2E:
    """End-to-end tests for Gmail integration flow."""

    def test_inbound_email_creates_ticket(self):
        """Email received via Gmail -> Kafka -> agent processes -> ticket created."""
        # TODO: Send test email via Gmail API
        # TODO: Wait for Kafka consumer to process inbound.email topic
        # TODO: Assert ticket created in database
        pytest.skip("Not implemented yet")

    def test_email_response_sent_back(self):
        """Agent generates response -> published to responses.generated -> Gmail sends reply."""
        # TODO: Trigger agent response for existing ticket
        # TODO: Wait for response on responses.generated topic
        # TODO: Assert Gmail sends reply email
        pytest.skip("Not implemented yet")

    def test_email_thread_continuity(self):
        """Follow-up email on same thread links to existing ticket."""
        # TODO: Send initial email -> create ticket
        # TODO: Send follow-up email on same thread
        # TODO: Assert follow-up links to same ticket (not new one)
        pytest.skip("Not implemented yet")

    def test_email_with_attachments(self):
        """Email with attachments is processed correctly."""
        # TODO: Send email with attachment via Gmail API
        # TODO: Assert attachment metadata stored
        # TODO: Assert agent receives attachment context
        pytest.skip("Not implemented yet")
