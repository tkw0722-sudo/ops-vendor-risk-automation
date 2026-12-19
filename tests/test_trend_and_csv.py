"""Unit tests for CSV summary export and period-over-period risk drift alerting."""

import csv
import tempfile
import unittest
from pathlib import Path

from vendor_risk_ops.governance import build_escalation_decision
from vendor_risk_ops.llm_triage import MockLLMProvider
from vendor_risk_ops.models import VendorProfile
from vendor_risk_ops.reporter import run_pipeline
from vendor_risk_ops.scoring import assess_vendor_risk

REPO_ROOT = Path(__file__).resolve().parents[1]


class TrendAndCsvTests(unittest.TestCase):
    def test_low_risk_vendor_with_large_score_spike_triggers_hitl_degradation_alert(self) -> None:
        vendor = VendorProfile(
            vendor_id="VND-DRIFT",
            name="Drifting Low-Tier Mock Vendor",
            category="Localization",
            region="APAC",
            annual_spend_band="MEDIUM",
            single_source_dependency=False,
            sla_uptime_pct=98.9,
            missed_deliveries_90d=2,
            sev1_incidents_90d=0,
            compliance_cert_valid=True,
            data_processing_agreement_signed=True,
            audit_findings_open=1,
            avg_ticket_response_hours=8.5,
            ops_notes="Quarterly delivery performance slipped compared to prior baseline.",
        )
        assessment = assess_vendor_risk(vendor)
        triage = MockLLMProvider().summarize(vendor, assessment)

        # Without degradation delta: stays AUTO_LOG
        no_drift = build_escalation_decision(assessment, triage, score_delta=2.0)
        self.assertFalse(no_drift.requires_human_review)

        # With +12.5 point degradation: escalated early to P3 HITL review
        with_drift = build_escalation_decision(assessment, triage, score_delta=12.5)
        self.assertTrue(with_drift.requires_human_review)
        self.assertEqual(with_drift.queue_priority, "P3")
        self.assertIn("RISK_DEGRADATION_ALERT:+12.5", with_drift.trigger_reasons)

    def test_pipeline_with_baseline_exports_csv_and_flags_degraded_vendors(self) -> None:
        input_path = REPO_ROOT / "data" / "synthetic_vendors.json"
        baseline_path = REPO_ROOT / "data" / "synthetic_baseline_report.json"

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "outputs"
            summary = run_pipeline(
                input_path=input_path,
                out_dir=out_dir,
                provider_name="mock",
                baseline_report=baseline_path,
            )

            self.assertEqual(summary["total_vendors"], 8)
            self.assertEqual(summary["degradation_alerts"], 3)  # VND-1002, VND-1004, VND-1005
            self.assertEqual(summary["escalated_count"], 5)  # VND-1005 newly caught via drift alert!

            csv_path = Path(summary["csv_summary"])
            self.assertTrue(csv_path.exists())
            with csv_path.open("r", encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 8)
            by_id = {row["vendor_id"]: row for row in rows}
            self.assertEqual(by_id["VND-1005"]["requires_human_review"], "True")
            self.assertIn("RISK_DEGRADATION_ALERT:+12.5", by_id["VND-1005"]["trigger_reasons"])
            self.assertEqual(by_id["VND-1001"]["requires_human_review"], "False")

            md_text = Path(summary["markdown_report"]).read_text(encoding="utf-8")
            self.assertIn("Period-over-Period Risk Drift Alerts", md_text)
            self.assertIn("SilverGate Translation Mock Hub", md_text)


if __name__ == "__main__":
    unittest.main()
