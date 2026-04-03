"""Regression tests for reply-aware correction parsing."""

from __future__ import annotations

import unittest
from unittest import mock

import config
import reply_parser
from models import IncomingEmail
from reply_parser import apply_reply_corrections


class ReplyParserTestCase(unittest.TestCase):
    """Ensure reply corrections target the right cargo line item."""

    def setUp(self) -> None:
        reply_parser._reply_target_llm = None
        reply_parser._reply_target_llm_ready = False

    def test_reply_can_target_second_item_by_ordinal(self) -> None:
        """Explicit item numbering should update the referenced line item only."""
        shipment = {
            "line_items": [
                {"description": "Basmati Rice", "hs_code": "100630"},
                {"description": "Cardamom Pods", "hs_code": None},
            ]
        }

        corrected, updates = apply_reply_corrections(
            shipment,
            "For the second item, the HS code is 090831.",
        )

        self.assertEqual(corrected["line_items"][0]["hs_code"], "100630")
        self.assertEqual(corrected["line_items"][1]["hs_code"], "090831")
        self.assertIn("line_items[1].hs_code", updates)

    def test_reply_can_target_item_by_description_match(self) -> None:
        """Description keywords in the reply should route to the matching cargo line."""
        shipment = {
            "line_items": [
                {"description": "Basmati Rice Premium Grade", "net_weight_kg": 17650},
                {"description": "Cardamom Pods Whole Green", "net_weight_kg": None},
            ]
        }

        corrected, updates = apply_reply_corrections(
            shipment,
            "Cardamom pods net weight is 425 kg.",
        )

        self.assertEqual(corrected["line_items"][0]["net_weight_kg"], 17650)
        self.assertEqual(corrected["line_items"][1]["net_weight_kg"], 425.0)
        self.assertIn("line_items[1].net_weight_kg", updates)

    def test_unique_missing_field_fallback_targets_only_missing_item(self) -> None:
        """When only one item is missing the corrected field, use that item."""
        shipment = {
            "documents_mentioned": [],
            "line_items": [
                {"description": "Basmati Rice", "hs_code": "100630"},
                {"description": "Mango Pulp", "hs_code": None},
            ],
        }

        corrected, updates = apply_reply_corrections(
            shipment,
            "HS code is 200899. Packing list attached.",
        )

        self.assertEqual(corrected["line_items"][0]["hs_code"], "100630")
        self.assertEqual(corrected["line_items"][1]["hs_code"], "200899")
        self.assertEqual(corrected["documents_mentioned"], ["Packing List"])
        self.assertIn("line_items[1].hs_code", updates)

    def test_ambiguous_multi_item_reply_does_not_guess_first_item(self) -> None:
        """Ambiguous replies should not silently mutate line_items[0]."""
        shipment = {
            "line_items": [
                {"description": "Basmati Rice", "hs_code": None},
                {"description": "Cardamom Pods", "hs_code": None},
            ]
        }

        with mock.patch.object(config, "OPENAI_API_KEY_CONFIGURED", False):
            corrected, updates = apply_reply_corrections(
                shipment,
                "HS code is 100630.",
            )

        self.assertIsNone(corrected["line_items"][0]["hs_code"])
        self.assertIsNone(corrected["line_items"][1]["hs_code"])
        self.assertFalse([item for item in updates if item.startswith("line_items[")])

    def test_incoming_email_timestamps_are_timezone_aware(self) -> None:
        """Incoming email timestamps should be stored as aware UTC datetimes."""
        incoming = IncomingEmail(
            sender="demo@example.com",
            subject="Invoice",
            body="Test",
            message_id="<timezone-test@example.com>",
        )

        self.assertIsNotNone(incoming.received_at.tzinfo)
        self.assertEqual(incoming.received_at.utcoffset().total_seconds(), 0)


if __name__ == "__main__":
    unittest.main()
