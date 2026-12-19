"""Executive Markdown/JSON/CSV report generation and end-to-end pipeline orchestration."""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .governance import (
    DEGRADATION_ALERT_DELTA,
    build_escalation_decision,
    create_audit_event,
    write_audit_log,
)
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


def load_baseline_scores(baseline_path: Path) -> dict[str, float]:
    """Load prior-period composite scores from a previous report JSON or vendor->score map."""
    raw = json.loads(baseline_path.read_text(encoding="utf-8"))
    scores: dict[str, float] = {}
    if isinstance(raw, dict) and "results" in raw:
        for entry in raw["results"]:
            assessment = entry.get("assessment", {})
            vid = assessment.get("vendor_id")
            if vid is not None and "composite_score" in assessment:
                scores[str(vid)] = float(assessment["composite_score"])
    elif isinstance(raw, dict) and "scores" in raw and isinstance(raw["scores"], dict):
        for vid, score in raw["scores"].items():
            scores[str(vid)] = float(score)
    elif isinstance(raw, dict):
        for vid, score in raw.items():
            if isinstance(score, (int, float)):
                scores[str(vid)] = float(score)
    return scores


def _format_delta(delta: float | None) -> str:
    if delta is None:
        return "NEW"
    return f"{delta:+.1f}"


def write_csv_summary(
    records: list[tuple[VendorProfile, RiskAssessment, TriageSummary, EscalationDecision]],
    csv_path: Path,
    baseline_scores: dict[str, float] | None = None,
) -> None:
    """Export flat spreadsheet/BI-ready CSV summary of evaluated vendors."""
    prior_map = baseline_scores or {}
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "vendor_id",
        "vendor_name",
        "category",
        "region",
        "risk_tier",
        "composite_score",
        "prior_score",
        "score_delta",
        "sla_reliability",
        "compliance_hygiene",
        "commercial_concentration",
        "responsiveness",
        "ai_confidence",
        "requires_human_review",
        "queue_priority",
        "owner_role",
        "trigger_reasons",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for vendor, assessment, triage, esc in records:
            prior = prior_map.get(vendor.vendor_id)
            delta = round(assessment.composite_score - prior, 2) if prior is not None else None
            p = assessment.pillar_scores
            writer.writerow(
                {
                    "vendor_id": vendor.vendor_id,
                    "vendor_name": vendor.name,
                    "category": vendor.category,
                    "region": vendor.region,
                    "risk_tier": assessment.risk_tier,
                    "composite_score": f"{assessment.composite_score:.2f}",
                    "prior_score": f"{prior:.2f}" if prior is not None else "",
                    "score_delta": f"{delta:+.2f}" if delta is not None else "",
                    "sla_reliability": f"{p.sla_reliability:.2f}",
                    "compliance_hygiene": f"{p.compliance_hygiene:.2f}",
                    "commercial_concentration": f"{p.commercial_concentration:.2f}",
                    "responsiveness": f"{p.responsiveness:.2f}",
                    "ai_confidence": f"{triage.confidence:.2f}",
                    "requires_human_review": str(esc.requires_human_review),
                    "queue_priority": esc.queue_priority,
                    "owner_role": esc.owner_role,
                    "trigger_reasons": "; ".join(esc.trigger_reasons),
                }
            )


def generate_markdown_report(
    records: list[tuple[VendorProfile, RiskAssessment, TriageSummary, EscalationDecision]],
    generated_at: str,
    baseline_scores: dict[str, float] | None = None,
) -> str:
    """Render an executive-ready Markdown vendor risk governance report."""
    prior_map = baseline_scores or {}
    has_baseline = bool(prior_map)
    tier_counts = Counter(assessment.risk_tier for _, assessment, _, _ in records)
    hitl_records = [r for r in records if r[3].requires_human_review]
    degraded_records = [
        (vendor, assessment, round(assessment.composite_score - prior_map[vendor.vendor_id], 2))
        for vendor, assessment, _, _ in records
        if vendor.vendor_id in prior_map
        and (assessment.composite_score - prior_map[vendor.vendor_id]) >= DEGRADATION_ALERT_DELTA
    ]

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
    ]
    if has_baseline:
        lines.append(
            f"- **Period-over-Period Degradation Alerts (>= +{DEGRADATION_ALERT_DELTA:.0f} pts)**: `{len(degraded_records)}`"
        )

    lines.extend(
        [
            "",
            "## 1. Human-in-the-Loop Escalation Queue",
            "",
            "| Priority | Vendor | Tier | Score | AI Confidence | Owner | SLA | Trigger Reasons |",
            "| --- | --- | --- | ---: | ---: | --- | ---: | --- |",
        ]
    )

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

    if has_baseline:
        lines.extend(["", "## 2. Period-over-Period Risk Drift Alerts", ""])
        if degraded_records:
            lines.extend(
                [
                    "| Vendor | Prior Score | Current Score | Score Delta | Current Tier |",
                    "| --- | ---: | ---: | ---: | --- |",
                ]
            )
            for vendor, assessment, delta in sorted(degraded_records, key=lambda x: -x[2]):
                prior = prior_map[vendor.vendor_id]
                lines.append(
                    f"| {vendor.name} (`{vendor.vendor_id}`) | {prior:.1f} | "
                    f"{assessment.composite_score:.1f} | **+{delta:.1f}** | **{assessment.risk_tier}** |"
                )
        else:
            lines.append("No vendors breached the period-over-period risk degradation threshold.")

    section_idx = 3 if has_baseline else 2
    if has_baseline:
        lines.extend(
            [
                "",
                f"## {section_idx}. Portfolio Summary Table",
                "",
                "| Vendor ID | Vendor Name | Category | Tier | Score | Delta | SLA | Compliance | Concentration | Response | HITL |",
                "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
            ]
        )
    else:
        lines.extend(
            [
                "",
                f"## {section_idx}. Portfolio Summary Table",
                "",
                "| Vendor ID | Vendor Name | Category | Tier | Score | SLA | Compliance | Concentration | Response | HITL |",
                "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
            ]
        )

    for vendor, assessment, _, esc in records:
        p = assessment.pillar_scores
        hitl_badge = f"YES ({esc.queue_priority})" if esc.requires_human_review else "No"
        if has_baseline:
            prior = prior_map.get(vendor.vendor_id)
            delta = round(assessment.composite_score - prior, 2) if prior is not None else None
            lines.append(
                f"| `{vendor.vendor_id}` | {vendor.name} | {vendor.category} | "
                f"**{assessment.risk_tier}** | {assessment.composite_score:.1f} | {_format_delta(delta)} | "
                f"{p.sla_reliability:.1f} | {p.compliance_hygiene:.1f} | "
                f"{p.commercial_concentration:.1f} | {p.responsiveness:.1f} | {hitl_badge} |"
            )
        else:
            lines.append(
                f"| `{vendor.vendor_id}` | {vendor.name} | {vendor.category} | "
                f"**{assessment.risk_tier}** | {assessment.composite_score:.1f} | "
                f"{p.sla_reliability:.1f} | {p.compliance_hygiene:.1f} | "
                f"{p.commercial_concentration:.1f} | {p.responsiveness:.1f} | {hitl_badge} |"
            )

    lines.extend(["", f"## {section_idx + 1}. Triage Briefs & Recommended Actions", ""])
    for vendor, assessment, triage, esc in records:
        lines.append(f"### {vendor.name} (`{vendor.vendor_id}`) — {assessment.risk_tier}")
        lines.append(
            f"- **Summary** (`{triage.provider_name}`, confidence `{triage.confidence:.2f}`): {triage.executive_summary}"
        )
        if has_baseline and vendor.vendor_id in prior_map:
            prior = prior_map[vendor.vendor_id]
            delta = round(assessment.composite_score - prior, 2)
            lines.append(f"- **Score Drift vs Prior Period**: `{prior:.1f}` → `{assessment.composite_score:.1f}` (`{delta:+.1f}`)")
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
    baseline_report: Path | None = None,
) -> dict[str, Any]:
    """Execute end-to-end scoring, LLM triage, HITL routing, drift alerting, and report export."""
    vendors = load_vendors(input_path)
    baseline_scores = load_baseline_scores(baseline_report) if baseline_report else {}
    active_provider = provider or build_provider(provider_name)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    records: list[tuple[VendorProfile, RiskAssessment, TriageSummary, EscalationDecision]] = []
    audit_events = []
    degradation_alert_count = 0

    for vendor in vendors:
        assessment = assess_vendor_risk(vendor)
        triage = active_provider.summarize(vendor, assessment)
        prior = baseline_scores.get(vendor.vendor_id)
        delta = round(assessment.composite_score - prior, 2) if prior is not None else None
        if delta is not None and delta >= DEGRADATION_ALERT_DELTA:
            degradation_alert_count += 1
        escalation = build_escalation_decision(assessment, triage, score_delta=delta)
        audit_events.append(
            create_audit_event(assessment, triage, escalation, timestamp_utc=generated_at)
        )
        records.append((vendor, assessment, triage, escalation))

    records.sort(key=lambda item: (TIER_ORDER[item[1].risk_tier], -item[1].composite_score))

    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "vendor_risk_report.md"
    json_path = out_dir / "vendor_risk_report.json"
    csv_path = out_dir / "vendor_risk_summary.csv"
    audit_path = out_dir / "audit_trail.jsonl"

    markdown = generate_markdown_report(records, generated_at, baseline_scores=baseline_scores)
    md_path.write_text(markdown, encoding="utf-8")
    write_csv_summary(records, csv_path, baseline_scores=baseline_scores)

    structured_payload = {
        "generated_at_utc": generated_at,
        "provider": active_provider.name,
        "total_vendors": len(records),
        "escalated_count": sum(1 for r in records if r[3].requires_human_review),
        "degradation_alerts": degradation_alert_count,
        "results": [
            {
                "assessment": assessment.to_dict(),
                "prior_score": baseline_scores.get(vendor.vendor_id),
                "score_delta": (
                    round(assessment.composite_score - baseline_scores[vendor.vendor_id], 2)
                    if vendor.vendor_id in baseline_scores
                    else None
                ),
                "triage": triage.to_dict(),
                "escalation": escalation.to_dict(),
            }
            for vendor, assessment, triage, escalation in records
        ],
    }
    json_path.write_text(json.dumps(structured_payload, indent=2), encoding="utf-8")
    write_audit_log(audit_events, audit_path)

    return {
        "markdown_report": str(md_path),
        "json_report": str(json_path),
        "csv_summary": str(csv_path),
        "audit_trail": str(audit_path),
        "total_vendors": len(records),
        "escalated_count": structured_payload["escalated_count"],
        "degradation_alerts": degradation_alert_count,
    }
