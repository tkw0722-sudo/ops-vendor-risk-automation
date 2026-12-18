"""Executive Markdown/JSON report generation and end-to-end pipeline orchestration."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .governance import build_escalation_decision, create_audit_event, write_audit_log
from .llm_triage import LLMProvider, build_provider
from .models import (
    EscalationDecision,
    RiskAssessment,
    TriageSummary,
    VendorProfile,
)
from .scoring import assess_vendor_risk

TIER_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def load_vendors(input_path: Path) -> list[VendorProfile]:
    raw = json.loads(input_path.read_text(encoding="utf-8"))
    vendor_rows = raw["vendors"] if isinstance(raw, dict) else raw
    return [VendorProfile.from_dict(row) for row in vendor_rows]


def generate_markdown_report(
    records: list[tuple[VendorProfile, RiskAssessment, TriageSummary, EscalationDecision]],
    generated_at: str,
) -> str:
    """Render an executive-ready Markdown vendor risk governance report."""
    tier_counts = Counter(assessment.risk_tier for _, assessment, _, _ in records)
    hitl_records = [r for r in records if r[3].requires_human_review]

    lines = [
        "# Vendor Risk & Operations Governance Brief (Synthetic Data)",
        "",
        f"- **Generated (UTC)**: `{generated_at}`",
        f"- **Total Vendors Evaluated**: `{len(records)}`",
        f"- **Human-in-the-Loop Escalations**: `{len(hitl_records)}`",
        f"- **Tier Breakdown**: "
        f"CRITICAL `{tier_counts.get('CRITICAL', 0)}` | "
        f"HIGH `{tier_counts.get('HIGH', 0)}` | "
        f"MEDIUM `{tier_counts.get('MEDIUM', 0)}` | "
        f"LOW `{tier_counts.get('LOW', 0)}`",
        "",
        "## 1. Human-in-the-Loop Escalation Queue",
        "",
        "| Priority | Vendor | Tier | Score | AI Confidence | Owner | SLA | Trigger Reasons |",
        "| --- | --- | --- | ---: | ---: | --- | ---: | --- |",
    ]

    if hitl_records:
        for vendor, assessment, triage, esc in hitl_records:
            reasons = ", ".join(esc.trigger_reasons)
            lines.append(
                f"| `{esc.queue_priority}` | {vendor.name} (`{vendor.vendor_id}`) | "
                f"**{assessment.risk_tier}** | {assessment.composite_score:.1f} | "
                f"{triage.confidence:.2f} | {esc.owner_role} | {esc.sla_review_hours}h | {reasons} |"
            )
    else:
        lines.append("| — | No vendors escalated for manual review | — | — | — | — | — | — |")

    lines.extend(
        [
            "",
            "## 2. Portfolio Summary Table",
            "",
            "| Vendor ID | Vendor Name | Category | Tier | Score | SLA | Compliance | Concentration | Response | HITL |",
            "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )

    for vendor, assessment, _, esc in records:
        p = assessment.pillar_scores
        hitl_badge = f"YES ({esc.queue_priority})" if esc.requires_human_review else "No"
        lines.append(
            f"| `{vendor.vendor_id}` | {vendor.name} | {vendor.category} | "
            f"**{assessment.risk_tier}** | {assessment.composite_score:.1f} | "
            f"{p.sla_reliability:.1f} | {p.compliance_hygiene:.1f} | "
            f"{p.commercial_concentration:.1f} | {p.responsiveness:.1f} | {hitl_badge} |"
        )

    lines.extend(["", "## 3. Triage Briefs & Recommended Actions", ""])
    for vendor, assessment, triage, esc in records:
        lines.append(f"### {vendor.name} (`{vendor.vendor_id}`) — {assessment.risk_tier}")
        lines.append(f"- **Summary** (`{triage.provider_name}`, confidence `{triage.confidence:.2f}`): {triage.executive_summary}")
        if assessment.hard_overrides:
            lines.append(f"- **Hard Overrides**: `{', '.join(assessment.hard_overrides)}`")
        if triage.uncertainty_flags:
            lines.append(f"- **Uncertainty Flags**: `{', '.join(triage.uncertainty_flags)}`")
        lines.append(f"- **Routing**: `{esc.queue_priority}` → {esc.owner_role}")
        lines.append("- **Recommended Actions**:")
        for action in triage.recommended_actions:
            lines.append(f"  - {action}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def run_pipeline(
    input_path: Path,
    out_dir: Path,
    provider_name: str = "mock",
    provider: LLMProvider | None = None,
) -> dict[str, Any]:
    """Execute end-to-end scoring, LLM triage, HITL routing, and report export."""
    vendors = load_vendors(input_path)
    active_provider = provider or build_provider(provider_name)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    records: list[tuple[VendorProfile, RiskAssessment, TriageSummary, EscalationDecision]] = []
    audit_events = []

    for vendor in vendors:
        assessment = assess_vendor_risk(vendor)
        triage = active_provider.summarize(vendor, assessment)
        escalation = build_escalation_decision(assessment, triage)
        audit_events.append(
            create_audit_event(assessment, triage, escalation, timestamp_utc=generated_at)
        )
        records.append((vendor, assessment, triage, escalation))

    records.sort(key=lambda item: (TIER_ORDER[item[1].risk_tier], -item[1].composite_score))

    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "vendor_risk_report.md"
    json_path = out_dir / "vendor_risk_report.json"
    audit_path = out_dir / "audit_trail.jsonl"

    markdown = generate_markdown_report(records, generated_at)
    md_path.write_text(markdown, encoding="utf-8")

    structured_payload = {
        "generated_at_utc": generated_at,
        "provider": active_provider.name,
        "total_vendors": len(records),
        "escalated_count": sum(1 for r in records if r[3].requires_human_review),
        "results": [
            {
                "assessment": assessment.to_dict(),
                "triage": triage.to_dict(),
                "escalation": escalation.to_dict(),
            }
            for _, assessment, triage, escalation in records
        ],
    }
    json_path.write_text(json.dumps(structured_payload, indent=2), encoding="utf-8")
    write_audit_log(audit_events, audit_path)

    return {
        "markdown_report": str(md_path),
        "json_report": str(json_path),
        "audit_trail": str(audit_path),
        "total_vendors": len(records),
        "escalated_count": structured_payload["escalated_count"],
    }
