"""Typed data models and validation helpers for vendor risk governance."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

VALID_SPEND_BANDS = {"LOW", "MEDIUM", "HIGH"}
VALID_RISK_TIERS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")


@dataclass(frozen=True)
class VendorProfile:
    """Normalized vendor operational profile (synthetic/sanitized input)."""

    vendor_id: str
    name: str
    category: str
    region: str
    annual_spend_band: str
    single_source_dependency: bool
    sla_uptime_pct: float
    missed_deliveries_90d: int
    sev1_incidents_90d: int
    compliance_cert_valid: bool
    data_processing_agreement_signed: bool
    audit_findings_open: int
    avg_ticket_response_hours: float
    ops_notes: str = ""

    def __post_init__(self) -> None:
        if not self.vendor_id.strip():
            raise ValueError("vendor_id must be non-empty")
        if self.annual_spend_band not in VALID_SPEND_BANDS:
            raise ValueError(
                f"annual_spend_band must be one of {sorted(VALID_SPEND_BANDS)}, "
                f"got {self.annual_spend_band!r}"
            )
        if not (0.0 <= self.sla_uptime_pct <= 100.0):
            raise ValueError("sla_uptime_pct must be between 0.0 and 100.0")
        if self.missed_deliveries_90d < 0 or self.sev1_incidents_90d < 0:
            raise ValueError("incident/delivery counts cannot be negative")
        if self.audit_findings_open < 0:
            raise ValueError("audit_findings_open cannot be negative")
        if self.avg_ticket_response_hours < 0:
            raise ValueError("avg_ticket_response_hours cannot be negative")

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "VendorProfile":
        return cls(
            vendor_id=str(payload["vendor_id"]),
            name=str(payload["name"]),
            category=str(payload["category"]),
            region=str(payload["region"]),
            annual_spend_band=str(payload["annual_spend_band"]).upper(),
            single_source_dependency=bool(payload["single_source_dependency"]),
            sla_uptime_pct=float(payload["sla_uptime_pct"]),
            missed_deliveries_90d=int(payload["missed_deliveries_90d"]),
            sev1_incidents_90d=int(payload["sev1_incidents_90d"]),
            compliance_cert_valid=bool(payload["compliance_cert_valid"]),
            data_processing_agreement_signed=bool(payload["data_processing_agreement_signed"]),
            audit_findings_open=int(payload["audit_findings_open"]),
            avg_ticket_response_hours=float(payload["avg_ticket_response_hours"]),
            ops_notes=str(payload.get("ops_notes", "")),
        )


@dataclass(frozen=True)
class PillarScores:
    """Individual pillar scores on a 0 (best) to 100 (highest risk) scale."""

    sla_reliability: float
    compliance_hygiene: float
    commercial_concentration: float
    responsiveness: float

    def to_dict(self) -> dict[str, float]:
        return asdict(self)


@dataclass(frozen=True)
class RiskAssessment:
    """Auditable deterministic risk scoring output."""

    vendor_id: str
    vendor_name: str
    composite_score: float
    risk_tier: str
    pillar_scores: PillarScores
    hard_overrides: list[str] = field(default_factory=list)
    risk_drivers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "vendor_id": self.vendor_id,
            "vendor_name": self.vendor_name,
            "composite_score": self.composite_score,
            "risk_tier": self.risk_tier,
            "pillar_scores": self.pillar_scores.to_dict(),
            "hard_overrides": list(self.hard_overrides),
            "risk_drivers": list(self.risk_drivers),
        }


@dataclass(frozen=True)
class TriageSummary:
    """Structured LLM-assisted operational triage output."""

    provider_name: str
    executive_summary: str
    recommended_actions: list[str]
    confidence: float
    uncertainty_flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class EscalationDecision:
    """Human-in-the-loop (HITL) governance routing decision."""

    vendor_id: str
    requires_human_review: bool
    queue_priority: str
    owner_role: str
    sla_review_hours: int
    trigger_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AuditEvent:
    """Immutable audit record emitted for governance traceability."""

    timestamp_utc: str
    vendor_id: str
    risk_tier: str
    composite_score: float
    provider_name: str
    triage_confidence: float
    requires_human_review: bool
    queue_priority: str
    trigger_reasons: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
