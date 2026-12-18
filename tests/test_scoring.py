"""Unit tests for deterministic 4-pillar vendor risk scoring."""

import unittest

from vendor_risk_ops.models import VendorProfile
from vendor_risk_ops.scoring import assess_vendor_risk


def _make_vendor(**overrides) -> VendorProfile:
    base = {
        "vendor_id": "VND-TEST-1",
        "name": "Baseline Mock Vendor",
        "category": "Logistics",
        "region": "APAC",
        "annual_spend_band": "LOW",
        "single_source_dependency": False,
        "sla_uptime_pct": 99.8,
        "missed_deliveries_90d": 0,
        "sev1_incidents_90d": 0,
        "compliance_cert_valid": True,
        "data_processing_agreement_signed": True,
        "audit_findings_open": 0,
        "avg_ticket_response_hours": 2.5,
        "ops_notes": "Clean baseline record.",
    }
    base.update(overrides)
    return VendorProfile(**base)


class ScoringTests(unittest.TestCase):
    def test_low_risk_vendor_scores_low(self) -> None:
        assessment = assess_vendor_risk(_make_vendor())
        self.assertEqual(assessment.risk_tier, "LOW")
        self.assertLess(assessment.composite_score, 25.0)
        self.assertEqual(assessment.hard_overrides, [])

    def test_missing_cert_and_dpa_forces_critical_override(self) -> None:
        vendor = _make_vendor(
            compliance_cert_valid=False,
            data_processing_agreement_signed=False,
        )
        assessment = assess_vendor_risk(vendor)
        self.assertEqual(assessment.risk_tier, "CRITICAL")
        self.assertIn("MISSING_CERT_AND_DPA_FORCE_CRITICAL", assessment.hard_overrides)

    def test_expired_cert_with_sev1_forces_at_least_high(self) -> None:
        vendor = _make_vendor(
            compliance_cert_valid=False,
            sev1_incidents_90d=1,
        )
        assessment = assess_vendor_risk(vendor)
        self.assertIn(assessment.risk_tier, {"HIGH", "CRITICAL"})
        self.assertIn("EXPIRED_CERT_WITH_SEV1_FORCE_HIGH", assessment.hard_overrides)

    def test_invalid_uptime_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            _make_vendor(sla_uptime_pct=105.0)


if __name__ == "__main__":
    unittest.main()
