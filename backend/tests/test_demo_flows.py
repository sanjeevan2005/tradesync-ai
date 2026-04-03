"""Smoke tests for the demo pipeline flows."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

import config
import graph_orchestrator
from graph_orchestrator import run_pipeline
from reply_parser import apply_reply_corrections
from tools_and_rag import extract_pdf_text


class _DummyUI:
    """Minimal terminal UI stub for tests."""

    def log_event(self, *args, **kwargs) -> None:
        return None

    def add_email(self, *args, **kwargs) -> None:
        return None

    def update_email_status(self, *args, **kwargs) -> None:
        return None

    def show_payload(self, *args, **kwargs) -> None:
        return None


class _DummyResponse:
    """HTTPX-like response stub for mocked API pushes."""

    status_code = 200

    def json(self) -> dict:
        return {
            "message": "mock accepted",
            "dpworld_reference": "DPW-000111",
        }


class DemoPipelineTestCase(unittest.TestCase):
    """Verify the zero-key demo flows stay stable."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._original_openai_key = config.OPENAI_API_KEY
        cls._original_openai_configured = config.OPENAI_API_KEY_CONFIGURED
        cls._original_post_with_retry = graph_orchestrator._post_with_retry

        config.OPENAI_API_KEY = ""
        config.OPENAI_API_KEY_CONFIGURED = False
        graph_orchestrator._post_with_retry = lambda payload, ui=None: _DummyResponse()

    @classmethod
    def tearDownClass(cls) -> None:
        config.OPENAI_API_KEY = cls._original_openai_key
        config.OPENAI_API_KEY_CONFIGURED = cls._original_openai_configured
        graph_orchestrator._post_with_retry = cls._original_post_with_retry

    def setUp(self) -> None:
        self.ui = _DummyUI()
        self.sample_dir = Path(__file__).resolve().parents[1] / "data" / "sample_invoices"

    def _sample_pdf(self, stem: str) -> Path:
        original = self.sample_dir / f"{stem}.pdf"
        generated = self.sample_dir / f"{stem}.generated.pdf"
        if generated.exists():
            return generated
        return original

    def test_demo_invoices_route_to_expected_statuses(self) -> None:
        """The three bundled demo invoices should keep their expected outcomes."""
        expectations = {
            "invoice_valid": "COMPLETED",
            "invoice_missing_hs": "FOLLOW_UP_SENT",
            "invoice_overweight": "FOLLOW_UP_SENT",
        }

        for index, (stem, expected_status) in enumerate(expectations.items(), start=1):
            pdf_text = extract_pdf_text(str(self._sample_pdf(stem)))
            result = run_pipeline(
                pdf_text=pdf_text,
                sender_email=f"demo-{index}@example.com",
                message_id=f"<demo-{index}@local>",
                terminal_ui=self.ui,
                demo_mode=True,
            )
            self.assertEqual(result["processing_status"], expected_status)

    def test_invoice_text_backfills_missing_contact_fields(self) -> None:
        """Heuristics should recover common missed fields from invoice text."""
        invoice_text = (
            "Sample Invoice\n"
            "To: Gulf Fresh Foods\n"
            "Contact: Mr. Ahmed (+971 6 543 2100)\n"
            "Regards,\n"
            "Punjab Agri Exports\n"
            "tariq@punjabagri.pk | +92 321 456 7890\n"
        )
        recovered, recovered_fields = graph_orchestrator._apply_extraction_backfills(
            {
                "shipper": {
                    "company_name": "Punjab Agri Exports",
                    "address": "GT Road, Lahore, Pakistan",
                    "country": "Pakistan",
                    "country_code": "PK",
                    "contact_phone": None,
                    "contact_email": None,
                },
                "consignee": {
                    "company_name": "Gulf Fresh Foods",
                    "address": "Industrial Area 4, Sharjah, UAE",
                    "country": "United Arab Emirates",
                    "country_code": "AE",
                    "contact_phone": None,
                    "contact_email": None,
                },
                "line_items": [
                    {
                        "description": "Basmati Rice - Premium Grade",
                        "country_of_origin": None,
                    }
                ],
            },
            invoice_text,
        )

        self.assertIn("shipper.contact_email", recovered_fields)
        self.assertIn("shipper.contact_phone", recovered_fields)
        self.assertIn("consignee.contact_phone", recovered_fields)
        self.assertIn("line_items[0].country_of_origin", recovered_fields)
        self.assertEqual(recovered["shipper"]["contact_email"], "tariq@punjabagri.pk")
        self.assertEqual(recovered["shipper"]["contact_phone"], "+92 321 456 7890")
        self.assertEqual(recovered["consignee"]["contact_phone"], "+971 6 543 2100")
        self.assertEqual(recovered["line_items"][0]["country_of_origin"], "Pakistan")

    def test_missing_hs_reply_corrections_complete_the_pipeline(self) -> None:
        """A corrected reply should resume from compliance and complete."""
        pdf_text = extract_pdf_text(str(self._sample_pdf("invoice_missing_hs")))
        initial_result = run_pipeline(
            pdf_text=pdf_text,
            sender_email="reply-test@example.com",
            message_id="<reply-initial@local>",
            terminal_ui=self.ui,
            demo_mode=True,
        )
        self.assertEqual(initial_result["processing_status"], "FOLLOW_UP_SENT")

        reply_body = (
            "The HS code is 100630. Net weight 17650 kg. "
            "Declared value 32000 USD. Please note the packing list and bill of lading are included."
        )
        corrected_extracted, extracted_updates = apply_reply_corrections(
            initial_result["extracted_data"],
            reply_body,
        )
        corrected_hs, hs_updates = apply_reply_corrections(
            initial_result["hs_enriched_data"],
            reply_body,
        )

        self.assertIn("line_items[0].hs_code", extracted_updates)
        self.assertIn("line_items[0].net_weight_kg", extracted_updates)
        self.assertIn("documents_mentioned", hs_updates)

        reply_result = run_pipeline(
            pdf_text=pdf_text,
            sender_email="reply-test@example.com",
            message_id="<reply-follow-up@local>",
            terminal_ui=self.ui,
            demo_mode=False,
            state_overrides={
                "follow_up_count": initial_result["follow_up_count"],
                "thread_references": initial_result.get("thread_references", ""),
                "extracted_data": corrected_extracted,
                "hs_enriched_data": corrected_hs,
            },
            resume_from="validate_compliance",
        )

        self.assertEqual(reply_result["processing_status"], "COMPLETED")
        self.assertTrue(reply_result["final_payload"])

    def test_compliance_issue_filter_keeps_real_permit_warnings(self) -> None:
        """Filtering should not suppress a real permit warning just by keyword."""
        issues = graph_orchestrator._filter_compliance_issues(
            {
                "shipper": {
                    "company_name": "Punjab Agri Exports",
                    "address": "GT Road, Lahore, Pakistan",
                    "country": "Pakistan",
                },
                "consignee": {
                    "company_name": "Gulf Fresh Foods",
                    "address": "Industrial Area 4, Sharjah, UAE",
                    "country": "United Arab Emirates",
                },
                "line_items": [
                    {
                        "description": "Basmati Rice - Premium Grade",
                        "country_of_origin": "Pakistan",
                    }
                ],
            },
            [
                "Missing contact phone for shipper.",
                "Missing contact phone for consignee.",
                "Phytosanitary certificate is required for agricultural products like rice.",
                "Please provide the HS code for the basmati rice cargo line.",
            ],
        )

        self.assertEqual(
            issues,
            [
                "Phytosanitary certificate is required for agricultural products like rice.",
                "Please provide the HS code for the basmati rice cargo line.",
            ],
        )

    def test_compliance_issue_filter_removes_false_overweight_issue(self) -> None:
        """Overweight warnings should be dropped when gross weight is within limits."""
        issues = graph_orchestrator._filter_compliance_issues(
            {
                "container_size": "20FT",
                "container_type": "DRY",
                "shipper": {
                    "company_name": "SteelCraft Industries",
                    "address": "Mumbai, India",
                    "country": "India",
                },
                "consignee": {
                    "company_name": "ECM LLC",
                    "address": "Abu Dhabi, UAE",
                    "country": "United Arab Emirates",
                },
                "line_items": [
                    {
                        "description": "Steel reinforcement bars",
                        "gross_weight_kg": 15000,
                        "country_of_origin": "India",
                    }
                ],
            },
            [
                "Gross weight of the container exceeds the maximum allowed for a 20FT DRY container (15000 kg vs 28000 kg).",
                "Please provide the HS code for the steel cargo line.",
            ],
        )

        self.assertEqual(
            issues,
            ["Please provide the HS code for the steel cargo line."],
        )

    def test_booking_references_are_unique(self) -> None:
        """Booking references should not collide across successive payload builds."""
        refs = {graph_orchestrator._generate_booking_reference() for _ in range(5)}
        self.assertEqual(len(refs), 5)
        for ref in refs:
            self.assertRegex(ref, r"^TS-\d{8}-[A-F0-9]{8}$")

    def test_completed_flow_records_approval_confirmation_metadata(self) -> None:
        """Compliant flows should include approval notification metadata."""
        pdf_text = extract_pdf_text(str(self._sample_pdf("invoice_valid")))

        with mock.patch.object(
            graph_orchestrator,
            "send_reply",
            return_value="<approval@local>",
        ):
            result = run_pipeline(
                pdf_text=pdf_text,
                sender_email="approved@acme-logistics.com",
                message_id="<approved@local>",
                terminal_ui=self.ui,
                demo_mode=False,
            )

        self.assertEqual(result["processing_status"], "COMPLETED")
        self.assertEqual(result.get("approval_confirmation_message_id"), "<approval@local>")
        self.assertEqual(result.get("approval_dpworld_reference"), "DPW-000111")
        self.assertTrue(result.get("approval_confirmation_sent_at"))

    def test_completed_flow_uses_offline_fallback_when_mock_api_unreachable(self) -> None:
        """Compliant flows should complete with an offline DPW reference if API is down."""
        pdf_text = extract_pdf_text(str(self._sample_pdf("invoice_valid")))

        with mock.patch.object(graph_orchestrator, "_post_with_retry", return_value=None):
            result = run_pipeline(
                pdf_text=pdf_text,
                sender_email="offline@example.com",
                message_id="<offline@local>",
                terminal_ui=self.ui,
                demo_mode=True,
            )

        self.assertEqual(result["processing_status"], "COMPLETED")
        self.assertTrue(result.get("final_payload"))
        self.assertTrue(
            str(result.get("approval_dpworld_reference", "")).startswith("DPW-OFFLINE-")
        )

    def test_placeholder_sender_skips_real_smtp_on_completion(self) -> None:
        """Placeholder sender domains should not trigger real SMTP delivery."""
        pdf_text = extract_pdf_text(str(self._sample_pdf("invoice_valid")))

        with mock.patch.object(graph_orchestrator, "send_reply") as mocked_send_reply:
            result = run_pipeline(
                pdf_text=pdf_text,
                sender_email="client.demo@example.com",
                message_id="<portal-like@local>",
                terminal_ui=self.ui,
                demo_mode=False,
            )

        self.assertEqual(result["processing_status"], "COMPLETED")
        self.assertTrue(result.get("approval_confirmation_message_id"))
        mocked_send_reply.assert_not_called()


if __name__ == "__main__":
    unittest.main()
