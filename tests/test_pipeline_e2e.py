"""End-to-end pipeline verification using the bundled synthetic dataset."""

import json
import tempfile
import unittest
from pathlib import Path

from vendor_risk_ops.reporter import run_pipeline

REPO_ROOT = Path(__file__).resolve().parents[1]


class PipelineE2ETests(unittest.TestCase):
    def test_full_pipeline_generates_reports_and_audit_trail(self) -> None:
        input_path = REPO_ROOT / "data" / "synthetic_vendors.json"
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "outputs"
            summary = run_pipeline(input_path=input_path, out_dir=out_dir, provider_name="mock")

            self.assertEqual(summary["total_vendors"], 8)
            self.assertGreaterEqual(summary["escalated_count"], 3)

            md_path = Path(summary["markdown_report"])
            json_path = Path(summary["json_report"])
            audit_path = Path(summary["audit_trail"])

            self.assertTrue(md_path.exists())
            self.assertTrue(json_path.exists())
            self.assertTrue(audit_path.exists())

            md_content = md_path.read_text(encoding="utf-8")
            self.assertIn("Human-in-the-Loop Escalation Queue", md_content)
            self.assertIn("Meridian Data Processing (Synthetic)", md_content)

            audit_lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(audit_lines), 8)
            parsed_first = json.loads(audit_lines[0])
            self.assertIn("risk_tier", parsed_first)
            self.assertIn("requires_human_review", parsed_first)


if __name__ == "__main__":
    unittest.main()
