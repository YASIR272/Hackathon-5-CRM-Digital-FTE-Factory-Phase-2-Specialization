"""E2E tests for the WhatsApp channel."""

import pytest


class TestWhatsAppChannelE2E:
    """End-to-end tests for WhatsApp (Twilio) integration flow."""

    def test_inbound_whatsapp_creates_ticket(self):
        """WhatsApp message via Twilio webhook -> Kafka -> agent processes -> ticket created."""
        # TODO: Send POST to Twilio webhook endpoint with test message
        # TODO: Wait for Kafka consumer to process inbound.whatsapp topic
        # TODO: Assert ticket created in database
        pytest.skip("Not implemented yet")

    def test_whatsapp_response_sent_back(self):
        """Agent generates response -> published to responses.generated -> Twilio sends reply."""
        # TODO: Trigger agent response for existing ticket
        # TODO: Wait for response on responses.generated topic
        # TODO: Assert Twilio API called with reply message
        pytest.skip("Not implemented yet")

    def test_whatsapp_webhook_signature_verification(self):
        """Webhook rejects requests with invalid Twilio signature."""
        # TODO: Send POST with invalid X-Twilio-Signature header
        # TODO: Assert 403 Forbidden response
        pytest.skip("Not implemented yet")

    def test_whatsapp_conversation_continuity(self):
        """Follow-up WhatsApp message links to existing ticket."""
        # TODO: Send initial message -> create ticket
        # TODO: Send follow-up from same phone number
        # TODO: Assert follow-up links to same ticket
        pytest.skip("Not implemented yet")
