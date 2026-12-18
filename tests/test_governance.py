"""Unit tests for HITL escalation governance and confidence gating."""

import unittest

from vendor_risk_ops.governance import build_escalation_decision
from vendor_risk_ops.llm_triage import MockLLMProvider
from vendor_risk_ops.models import VendorProfile
from vendor_risk_ops.scoring import assess_vendor_risk


class GovernanceTests(unittest.TestCase):
    def test_ambiguous_notes_trigger_low_confidence_hitl_review(self) -> None:
        vendor = VendorProfile(
            vendor_id="VND-AMBIG",
            name="Ambiguous Notes Mock Vendor",
            category="Finance",
            region="Global",
            annual_spend_band="LOW",
            single_source_dependency=False,
            sla_uptime_pct=99.6,
            missed_deliveries_90d=0,
            sev1_incidents_90d=0,
            compliance_cert_valid=True,
            data_processing_agreement_signed=True,
            audit_findings_open=0,
            avg_ticket_response_hours=3.0,
            ops_notes="TBD - pending updated evidence from account team.",
        )
        assessment = assess_vendor_risk(vendor)
        triage = MockLLMProvider().summarize(vendor, assessment)
        escalation = build_escalation_decision(assessment, triage)

        self.assertEqual(assessment.risk_tier, "LOW")
        self.assertLess(triage.confidence, 0.80)
        self.assertTrue(escalation.requires_human_review)
        self.assertEqual(escalation.queue_priority, "P3")

    def test_clean_low_risk_vendor_bypasses_manual_queue(self) -> None:
        vendor = VendorProfile(
            vendor_id="VND-CLEAN",
            name="Clean Vendor Demo",
            category="Packaging",
            region="APAC",
            annual_spend_band="LOW",
            single_source_dependency=False,
            sla_uptime_pct=99.9,
            missed_deliveries_90d=0,
            sev1_incidents_90d=0,
            compliance_cert_valid=True,
            data_processing_agreement_signed=True,
            audit_findings_open=0,
            avg_ticket_response_hours=2.0,
            ops_notes="All controls verified on schedule.",
        )
        assessment = assess_vendor_risk(vendor)
        triage = MockLLMProvider().summarize(vendor, assessment)
        escalation = build_escalation_decision(assessment, triage)

        self.assertFalse(escalation.requires_human_review)
        self.assertEqual(escalation.queue_priority, "AUTO_LOG")


if __name__ == "__main__":
    unittest.main()
