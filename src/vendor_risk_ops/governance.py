"""Human-in-the-loop (HITL) escalation gate and JSONL audit trail logging."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .models import AuditEvent, EscalationDecision, RiskAssessment, TriageSummary

CONFIDENCE_THRESHOLD = 0.80
DEGRADATION_ALERT_DELTA = 10.0


def build_escalation_decision(
    assessment: RiskAssessment,
    triage: TriageSummary,
    confidence_threshold: float = CONFIDENCE_THRESHOLD,
    score_delta: float | None = None,
    degradation_threshold: float = DEGRADATION_ALERT_DELTA,
) -> EscalationDecision:
    """Route vendors requiring human sign-off based on risk tier, overrides, confidence, and drift."""
    reasons: list[str] = []

    if assessment.risk_tier == "CRITICAL":
        reasons.append("RISK_TIER_CRITICAL")
    elif assessment.risk_tier == "HIGH":
        reasons.append("RISK_TIER_HIGH")

    if assessment.hard_overrides:
        reasons.extend(f"HARD_OVERRIDE:{code}" for code in assessment.hard_overrides)

    if triage.confidence < confidence_threshold:
        reasons.append(
            f"LOW_AI_CONFIDENCE:{triage.confidence:.2f}<{confidence_threshold:.2f}"
        )

    if any(flag.startswith("PROVIDER_FALLBACK") for flag in triage.uncertainty_flags):
        reasons.append("LLM_PROVIDER_FALLBACK_TRIGGERED")

    if score_delta is not None and score_delta >= degradation_threshold:
        reasons.append(f"RISK_DEGRADATION_ALERT:+{score_delta:.1f}")

    requires_review = bool(reasons)

    if assessment.risk_tier == "CRITICAL":
        priority, owner, sla_hours = "P1", "Commercial & Risk Committee", 24
    elif assessment.risk_tier == "HIGH":
        priority, owner, sla_hours = "P2", "Operations Manager", 48
    elif requires_review:
        priority, owner, sla_hours = "P3", "Vendor Ops Analyst", 72
    else:
        priority, owner, sla_hours = "AUTO_LOG", "Automated Monitoring", 0

    return EscalationDecision(
        vendor_id=assessment.vendor_id,
        requires_human_review=requires_review,
        queue_priority=priority,
        owner_role=owner,
        sla_review_hours=sla_hours,
        trigger_reasons=reasons,
    )


def create_audit_event(
    assessment: RiskAssessment,
    triage: TriageSummary,
    escalation: EscalationDecision,
    timestamp_utc: str | None = None,
) -> AuditEvent:
    ts = timestamp_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return AuditEvent(
        timestamp_utc=ts,
        vendor_id=assessment.vendor_id,
        risk_tier=assessment.risk_tier,
        composite_score=assessment.composite_score,
        provider_name=triage.provider_name,
        triage_confidence=triage.confidence,
        requires_human_review=escalation.requires_human_review,
        queue_priority=escalation.queue_priority,
        trigger_reasons=list(escalation.trigger_reasons),
    )


def write_audit_log(events: list[AuditEvent], output_path: Path) -> None:
    """Write immutable JSONL audit records for governance traceability."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as fh:
        for event in events:
            fh.write(json.dumps(event.to_dict(), sort_keys=True) + "\n")
