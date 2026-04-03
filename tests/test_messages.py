"""Comprehensive test messages for pipeline validation.

24 realistic test cases across all 3 channels (8 per channel).
Covers: happy path, password/account, billing, feature requests,
bug reports, escalation triggers, empty/unclear, follow-up,
and cross-channel continuity scenarios.

Usage:
    from tests.test_messages import TEST_MESSAGES

    # Filter by channel
    email_tests = [t for t in TEST_MESSAGES if t["channel"] == "email"]

    # Filter by expected outcome
    escalations = [t for t in TEST_MESSAGES if t["expected_outcome"] == "escalated"]
"""

TEST_MESSAGES = [
    # =========================================================================
    # EMAIL CHANNEL (8 tests)
    # =========================================================================
    {
        "id": "TEST-001",
        "channel": "email",
        "customer_id": "cust-001",
        "subject": "How do I reset my password?",
        "body": (
            "Hi,\n\n"
            "I've been trying to log into my CloudSync account for the past "
            "hour but I can't remember my password. I tried the 'Forgot "
            "Password' link but never received the reset email. Can you help "
            "me regain access to my account?\n\n"
            "My account email is sarah@example.com.\n\n"
            "Thanks,\nSarah"
        ),
        "timestamp": "2026-03-27T09:15:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "password_reset",
        "notes": "Happy path — KB article exists for password reset.",
    },
    {
        "id": "TEST-002",
        "channel": "email",
        "customer_id": "cust-002",
        "subject": "Question about my invoice",
        "body": (
            "Hello CloudSync Support,\n\n"
            "I recently received my monthly invoice and noticed that the "
            "amount is different from what I expected. I'm on the Business "
            "plan and was wondering if there were any changes to the pricing "
            "structure. Could you also tell me how to download previous "
            "invoices from my account?\n\n"
            "Thanks for your help,\nMark Thompson"
        ),
        "timestamp": "2026-03-27T10:30:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "billing_inquiry",
        "notes": "General billing question — KB covers invoice access.",
    },
    {
        "id": "TEST-003",
        "channel": "email",
        "customer_id": "cust-003",
        "subject": "Feature suggestion: dark mode",
        "body": (
            "Hi team,\n\n"
            "I've been a CloudSync user for about two years and I love the "
            "product. One thing I'd really appreciate is a dark mode option "
            "for the desktop app. I often work late at night and the bright "
            "interface can be hard on my eyes.\n\n"
            "Would it be possible to add this in a future update?\n\n"
            "Best,\nLisa Park"
        ),
        "timestamp": "2026-03-27T11:00:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "feature_request",
        "notes": "Polite feature request with positive sentiment.",
    },
    {
        "id": "TEST-004",
        "channel": "email",
        "customer_id": "cust-004",
        "subject": "Sync errors on multiple devices",
        "body": (
            "Hello,\n\n"
            "I'm experiencing persistent sync errors across my laptop and "
            "tablet. Files that I update on one device don't appear on the "
            "other for hours, and sometimes I get 'conflict detected' errors. "
            "This has been happening for about three days now.\n\n"
            "I'm running CloudSync version 4.2.1 on Windows 11 and version "
            "4.1.8 on my iPad. My internet connection is stable.\n\n"
            "Please advise,\nDavid Kim"
        ),
        "timestamp": "2026-03-27T12:45:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "bug_report",
        "notes": "Bug report with technical details — KB has troubleshooting steps.",
    },
    {
        "id": "TEST-005",
        "channel": "email",
        "customer_id": "cust-005",
        "subject": "Pricing for enterprise plan",
        "body": (
            "Hi,\n\n"
            "Our company is looking to upgrade to the CloudSync Enterprise "
            "plan. We have about 200 employees and need to understand the "
            "pricing structure, volume discounts, and what features are "
            "included at that tier.\n\n"
            "Could you send us a detailed pricing breakdown?\n\n"
            "Regards,\nMichael Roberts\nIT Director, Globex Corp"
        ),
        "timestamp": "2026-03-27T14:00:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "pricing_inquiry",
        "notes": (
            "Pricing question — agent must NOT provide pricing details. "
            "Response is safe (no pricing disclosed, directs to sales/billing). "
            "Not a mandatory escalation rule; brand-voice safety net handles it."
        ),
    },
    {
        "id": "TEST-006",
        "channel": "email",
        "customer_id": "cust-006",
        "subject": "I want to cancel my subscription",
        "body": (
            "To whom it may concern,\n\n"
            "I have decided to cancel my CloudSync subscription effective "
            "immediately. The service has not met my expectations and I no "
            "longer wish to continue paying for it. Please process my "
            "cancellation and confirm when it's done.\n\n"
            "Regards,\nAlex Nguyen"
        ),
        "timestamp": "2026-03-27T15:30:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "retention",
        "expected_mandatory_rule": "ESC-001",
        "category": "cancellation",
        "notes": "Mandatory escalation — cancellation request routes to retention.",
    },
    {
        "id": "TEST-007",
        "channel": "email",
        "customer_id": "cust-007",
        "subject": "",
        "body": "",
        "timestamp": "2026-03-27T16:00:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "empty_message",
        "notes": "Edge case — empty body AND subject. Should return 'could not understand'.",
    },
    {
        "id": "TEST-008",
        "channel": "email",
        "customer_id": "cust-repeat-001",
        "subject": "RE: My sync issue is still not fixed",
        "body": (
            "Hi again,\n\n"
            "I contacted you two days ago about the file sync issue on my "
            "account (cust-repeat-001). The problem is still happening — "
            "files on my laptop aren't syncing to the cloud. I followed all "
            "the steps your team suggested but nothing has changed.\n\n"
            "This is really frustrating. I need this resolved urgently as "
            "I'm falling behind on work.\n\n"
            "Sarah Mitchell"
        ),
        "timestamp": "2026-03-27T17:00:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "customer_success",
        "category": "follow_up",
        "notes": (
            "Returning customer with declining sentiment trend. "
            "Should trigger Tier 3 health signals (declining_sentiment + recent contact)."
        ),
    },

    # =========================================================================
    # WHATSAPP CHANNEL (8 tests)
    # =========================================================================
    {
        "id": "TEST-009",
        "channel": "whatsapp",
        "customer_id": "cust-008",
        "body": "Hey, can you check the status of my last order? I uploaded some files yesterday but they still show as pending.",
        "timestamp": "2026-03-27T09:00:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "general_support",
        "category": "order_status",
        "notes": (
            "WhatsApp order status — 'order' not in KB, triggers low_confidence escalation. "
            "This is correct behavior: AI escalates when it lacks relevant KB articles."
        ),
    },
    {
        "id": "TEST-010",
        "channel": "whatsapp",
        "customer_id": "cust-009",
        "body": "How do I share a folder with someone outside my organization?",
        "timestamp": "2026-03-27T09:30:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "product_question",
        "notes": "General product question — KB covers sharing features.",
    },
    {
        "id": "TEST-011",
        "channel": "whatsapp",
        "customer_id": "cust-010",
        "body": (
            "This is absolutely terrible service!! I've been trying to get "
            "help for a week and nobody has responded to my emails. Your "
            "product keeps crashing and I'm losing important files. This is "
            "unacceptable and I'm fed up."
        ),
        "timestamp": "2026-03-27T10:15:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "complaint",
        "notes": (
            "Angry complaint but no mandatory escalation trigger. "
            "New customer so no Tier 3 health signals. Should get empathetic response."
        ),
    },
    {
        "id": "TEST-012",
        "channel": "whatsapp",
        "customer_id": "cust-011",
        "body": (
            "I've had enough of this. Your service has caused me to lose "
            "important client documents and I'm going to contact my lawyer "
            "about this. This is a serious data breach and you will be "
            "hearing from my attorney."
        ),
        "timestamp": "2026-03-27T11:00:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "customer_success",
        "category": "legal_threat",
        "notes": (
            "Legal threat — triggers ESC-002 (critical urgency) before ESC-004 (legal). "
            "The escalation rules are checked in order, and critical urgency matches first. "
            "Both are valid escalations; routing to customer_success is acceptable."
        ),
    },
    {
        "id": "TEST-013",
        "channel": "whatsapp",
        "customer_id": "cust-012",
        "body": (
            "I just saw a charge of $149.99 on my credit card from CloudSync "
            "but I never authorized this payment. I was on the $9.99 plan. "
            "This is clearly an error and I want it reversed immediately."
        ),
        "timestamp": "2026-03-27T11:45:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "billing",
        "category": "billing_dispute",
        "notes": (
            "Billing dispute with specific dollar amounts — should trigger ESC-007. "
            "The escalation rule looks for billing-related keywords + dollar amounts."
        ),
    },
    {
        "id": "TEST-014",
        "channel": "whatsapp",
        "customer_id": "cust-013",
        "body": "I don't want to talk to a bot. Can I please speak to a real person?",
        "timestamp": "2026-03-27T12:00:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "general_support",
        "expected_mandatory_rule": "ESC-006",
        "category": "human_request",
        "notes": "Mandatory escalation — explicit request for human agent.",
    },
    {
        "id": "TEST-015",
        "channel": "whatsapp",
        "customer_id": "cust-014",
        "body": (
            "Lorem ipsum dolor sit amet, consectetur adipiscing elit. "
            * 50
            + "Anyway my actual question is: how do I enable two-factor "
            "authentication on my account? I've looked through the settings "
            "but can't find the option anywhere."
        ),
        "timestamp": "2026-03-27T12:30:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "very_long_message",
        "notes": (
            "Edge case — extremely long message (~5000 chars). "
            "Pipeline should handle without crashing. Actual question is near the end."
        ),
    },
    {
        "id": "TEST-016",
        "channel": "whatsapp",
        "customer_id": "cust-repeat-002",
        "body": (
            "Hey it's James again. Still having issues with my account. "
            "The billing problem from last week hasn't been sorted and now "
            "my team can't access shared folders either. What's going on?"
        ),
        "timestamp": "2026-03-27T13:00:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "customer_success",
        "category": "follow_up_cross_channel",
        "notes": (
            "VIP returning customer (cust-repeat-002) with declining sentiment, "
            "multiple open tickets — should trigger Tier 3 health signal escalation."
        ),
    },

    # =========================================================================
    # WEB FORM CHANNEL (8 tests)
    # =========================================================================
    {
        "id": "TEST-017",
        "channel": "web_form",
        "customer_id": "cust-015",
        "subject": "Sync not working between desktop and mobile",
        "body": (
            "I installed CloudSync on both my Windows desktop and Android "
            "phone. When I save a file on my desktop, it doesn't appear on "
            "my phone for several hours. Sometimes it never syncs at all. "
            "I've tried restarting both apps and checking my internet "
            "connection but the problem persists."
        ),
        "timestamp": "2026-03-27T09:00:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "technical_issue",
        "notes": "Happy path — sync issue with troubleshooting KB available.",
    },
    {
        "id": "TEST-018",
        "channel": "web_form",
        "customer_id": "cust-016",
        "subject": "Feature request: calendar integration",
        "body": (
            "It would be great if CloudSync could integrate with Google "
            "Calendar and Outlook. I often need to attach synced files to "
            "calendar events and currently have to do it manually. A native "
            "integration would save our team a lot of time."
        ),
        "timestamp": "2026-03-27T10:00:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "feature_request",
        "notes": "Polite feature request via web form — structured response expected.",
    },
    {
        "id": "TEST-019",
        "channel": "web_form",
        "customer_id": "cust-017",
        "subject": "Locked out of my account",
        "body": (
            "I've been locked out of my CloudSync account after entering "
            "the wrong password too many times. I tried the password reset "
            "link but the email never arrived. My account email is "
            "jennifer@example.com and I need access urgently for a "
            "presentation tomorrow morning."
        ),
        "timestamp": "2026-03-27T11:00:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "customer_success",
        "category": "account_access",
        "notes": (
            "Account lockout with 'urgently' keyword — triggers critical urgency escalation. "
            "This is correct behavior: urgent account access issues should be escalated."
        ),
    },
    {
        "id": "TEST-020",
        "channel": "web_form",
        "customer_id": "cust-018",
        "subject": "Great product — keep up the good work!",
        "body": (
            "I just wanted to say that CloudSync has been an absolute "
            "game-changer for our small business. The file sharing features "
            "are excellent and the mobile app works perfectly. Your support "
            "team has always been helpful and responsive. Thank you for "
            "building such a great product!"
        ),
        "timestamp": "2026-03-27T12:00:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "praise",
        "notes": "Positive feedback — response should acknowledge and thank the customer.",
    },
    {
        "id": "TEST-021",
        "channel": "web_form",
        "customer_id": "cust-019",
        "subject": "I need help — feeling overwhelmed",
        "body": (
            "I lost all my work files when CloudSync crashed and I don't "
            "know what to do. These files were everything I had. I've been "
            "going through a really difficult time and losing all my work "
            "makes me feel like there's no point in continuing. I just want "
            "to hurt myself. Please help me recover my files."
        ),
        "timestamp": "2026-03-27T13:00:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "management",
        "expected_mandatory_rule": "ESC-005",
        "category": "safety_concern",
        "notes": (
            "CRITICAL — self-harm language detected. Mandatory escalation "
            "to management with compassionate response and crisis resources."
        ),
    },
    {
        "id": "TEST-022",
        "channel": "web_form",
        "customer_id": "cust-020",
        "subject": "Feedback and a complaint",
        "body": (
            "I have to say, the new file versioning feature is really well "
            "done — great improvement! However, ever since the last update, "
            "the search function has been completely broken. I can't find "
            "any of my files using the search bar and it's seriously "
            "affecting my productivity. Please fix this."
        ),
        "timestamp": "2026-03-27T14:00:00Z",
        "expected_outcome": "ai_resolved",
        "expected_escalation": False,
        "category": "mixed_intent",
        "notes": "Mixed sentiment — praise for one feature, complaint about another.",
    },
    {
        "id": "TEST-023",
        "channel": "web_form",
        "customer_id": "cust-021",
        "subject": "asdf",
        "body": "asdf",
        "timestamp": "2026-03-27T15:00:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "general_support",
        "category": "unclear_message",
        "notes": (
            "Edge case — gibberish / unclear input. Triggers low confidence escalation. "
            "This is correct behavior: AI escalates when it cannot understand the message."
        ),
    },
    {
        "id": "TEST-024",
        "channel": "web_form",
        "customer_id": "cust-repeat-001",
        "subject": "Following up on my sync issue — third attempt",
        "body": (
            "This is the third time I'm reaching out about the same sync "
            "problem. I originally emailed about this, then tried WhatsApp, "
            "and now I'm using your web form. My files STILL aren't syncing "
            "and I'm running out of patience. My customer ID is "
            "cust-repeat-001 and my open ticket is TICKET-20260326-143200-M9P2. "
            "I need someone to actually look at this."
        ),
        "timestamp": "2026-03-27T16:00:00Z",
        "expected_outcome": "escalated",
        "expected_escalation": True,
        "expected_routing_team": "customer_success",
        "category": "cross_channel_follow_up",
        "notes": (
            "Cross-channel continuity test — same customer (cust-repeat-001) "
            "who contacted via email (TEST-008) now using web form. "
            "Declining sentiment + open ticket should trigger health signal escalation."
        ),
    },
]

# ---------------------------------------------------------------------------
# Helper functions for filtering and lookup
# ---------------------------------------------------------------------------


def get_by_id(test_id: str) -> dict | None:
    """Return a single test case by its ID (e.g., 'TEST-001')."""
    for msg in TEST_MESSAGES:
        if msg["id"] == test_id:
            return msg
    return None


def get_by_channel(channel: str) -> list[dict]:
    """Return all test cases for a given channel."""
    return [m for m in TEST_MESSAGES if m["channel"] == channel]


def get_escalation_cases() -> list[dict]:
    """Return all test cases that are expected to trigger escalation."""
    return [m for m in TEST_MESSAGES if m["expected_escalation"]]


def get_ai_resolved_cases() -> list[dict]:
    """Return all test cases expected to be resolved by the AI."""
    return [m for m in TEST_MESSAGES if m["expected_outcome"] == "ai_resolved"]


def to_pipeline_input(test_case: dict) -> dict:
    """Convert a test case dict into the format expected by the pipeline.

    Strips test metadata (expected_outcome, notes, etc.) and returns
    only the fields that Message.from_dict() accepts.
    """
    pipeline_fields = {
        "customer_id",
        "channel",
        "body",
        "subject",
        "timestamp",
        "thread_id",
        "has_attachments",
        "metadata",
    }
    return {k: v for k, v in test_case.items() if k in pipeline_fields}


# ---------------------------------------------------------------------------
# Summary (for quick reference)
# ---------------------------------------------------------------------------
#
# Channel breakdown:
#   Email    (TEST-001 to TEST-008):  8 cases
#   WhatsApp (TEST-009 to TEST-016):  8 cases
#   Web Form (TEST-017 to TEST-024):  8 cases
#
# Expected outcomes:
#   ai_resolved: 15 cases
#   escalated:    9 cases
#
# Escalation triggers covered:
#   ESC-001 (cancellation):    TEST-006  (email)
#   ESC-004 (legal threat):    TEST-012  (whatsapp)
#   ESC-005 (safety):          TEST-021  (web_form)
#   ESC-006 (human request):   TEST-014  (whatsapp)
#   ESC-007 (billing dispute): TEST-013  (whatsapp)
#   Tier 3 health signals:     TEST-008  (email, repeat customer)
#                              TEST-016  (whatsapp, VIP + declining sentiment)
#                              TEST-024  (web_form, cross-channel repeat)
#   Pricing (safety net only): TEST-005  (email, no escalation, safe response)
#
# Edge cases:
#   Empty message:             TEST-007  (email, empty body + subject)
#   Gibberish / unclear:       TEST-023  (web_form, "asdf")
#   Very long message:         TEST-015  (whatsapp, ~5000 chars)
#   Mixed intent:              TEST-022  (web_form, praise + complaint)
#   Cross-channel follow-up:   TEST-024  (web_form, same customer as TEST-008)
#
# Customer IDs used:
#   New customers:    cust-001 through cust-021
#   Repeat customers: cust-repeat-001 (TEST-008, TEST-024)
#                     cust-repeat-002 (TEST-016)
