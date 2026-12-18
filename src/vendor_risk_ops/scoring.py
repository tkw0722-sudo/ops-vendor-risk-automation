"""Deterministic, auditable 4-pillar vendor risk scoring engine."""

from __future__ import annotations

from .models import PillarScores, RiskAssessment, VendorProfile

PILLAR_WEIGHTS = {
    "sla_reliability": 0.35,
    "compliance_hygiene": 0.30,
    "commercial_concentration": 0.20,
    "responsiveness": 0.15,
}


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _score_sla_reliability(vendor: VendorProfile, drivers: list[str]) -> float:
    score = 0.0
    if vendor.sla_uptime_pct < 99.5:
        gap = 99.5 - vendor.sla_uptime_pct
        score += gap * 18.0
        drivers.append(f"SLA uptime below 99.5% target ({vendor.sla_uptime_pct:.2f}%)")
    if vendor.missed_deliveries_90d > 0:
        score += vendor.missed_deliveries_90d * 8.0
        if vendor.missed_deliveries_90d >= 3:
            drivers.append(f"Elevated missed deliveries in 90d ({vendor.missed_deliveries_90d})")
    if vendor.sev1_incidents_90d > 0:
        score += vendor.sev1_incidents_90d * 22.0
        drivers.append(f"Sev-1 operational incidents in 90d ({vendor.sev1_incidents_90d})")
    return round(_clamp(score), 2)


def _score_compliance_hygiene(vendor: VendorProfile, drivers: list[str]) -> float:
    score = 0.0
    if not vendor.compliance_cert_valid:
        score += 45.0
        drivers.append("Security/compliance certification expired or unverified")
    if not vendor.data_processing_agreement_signed:
        score += 35.0
        drivers.append("Data Processing Agreement (DPA) unsigned")
    if vendor.audit_findings_open > 0:
        score += vendor.audit_findings_open * 12.0
        if vendor.audit_findings_open >= 2:
            drivers.append(f"Multiple open audit findings ({vendor.audit_findings_open})")
    return round(_clamp(score), 2)


def _score_commercial_concentration(vendor: VendorProfile, drivers: list[str]) -> float:
    spend_base = {"LOW": 10.0, "MEDIUM": 28.0, "HIGH": 45.0}[vendor.annual_spend_band]
    score = spend_base
    if vendor.single_source_dependency:
        score += 45.0
        drivers.append("Single-source vendor dependency without pre-qualified backup")
    return round(_clamp(score), 2)


def _score_responsiveness(vendor: VendorProfile, drivers: list[str]) -> float:
    if vendor.avg_ticket_response_hours <= 4.0:
        return 5.0
    score = 5.0 + (vendor.avg_ticket_response_hours - 4.0) * 3.5
    if vendor.avg_ticket_response_hours >= 12.0:
        drivers.append(
            f"Slow average ticket response ({vendor.avg_ticket_response_hours:.1f}h)"
        )
    return round(_clamp(score), 2)


def _tier_from_score(score: float) -> str:
    if score >= 70.0:
        return "CRITICAL"
    if score >= 45.0:
        return "HIGH"
    if score >= 25.0:
        return "MEDIUM"
    return "LOW"


def assess_vendor_risk(vendor: VendorProfile) -> RiskAssessment:
    """Compute transparent 0-100 risk score, risk tier, and hard-override controls."""
    drivers: list[str] = []
    pillars = PillarScores(
        sla_reliability=_score_sla_reliability(vendor, drivers),
        compliance_hygiene=_score_compliance_hygiene(vendor, drivers),
        commercial_concentration=_score_commercial_concentration(vendor, drivers),
        responsiveness=_score_responsiveness(vendor, drivers),
    )

    composite = round(
        pillars.sla_reliability * PILLAR_WEIGHTS["sla_reliability"]
        + pillars.compliance_hygiene * PILLAR_WEIGHTS["compliance_hygiene"]
        + pillars.commercial_concentration * PILLAR_WEIGHTS["commercial_concentration"]
        + pillars.responsiveness * PILLAR_WEIGHTS["responsiveness"],
        2,
    )

    tier = _tier_from_score(composite)
    overrides: list[str] = []

    # Governance hard-overrides prevent high-impact compliance/outage failures
    # from being diluted by weighted averaging.
    if (not vendor.compliance_cert_valid) and (not vendor.data_processing_agreement_signed):
        overrides.append("MISSING_CERT_AND_DPA_FORCE_CRITICAL")
        tier = "CRITICAL"
    elif (not vendor.compliance_cert_valid) and vendor.sev1_incidents_90d >= 1:
        overrides.append("EXPIRED_CERT_WITH_SEV1_FORCE_HIGH")
        if tier in {"LOW", "MEDIUM"}:
            tier = "HIGH"
    elif vendor.single_source_dependency and vendor.sev1_incidents_90d >= 2:
        overrides.append("SINGLE_SOURCE_MULTI_SEV1_FORCE_HIGH")
        if tier in {"LOW", "MEDIUM"}:
            tier = "HIGH"

    return RiskAssessment(
        vendor_id=vendor.vendor_id,
        vendor_name=vendor.name,
        composite_score=composite,
        risk_tier=tier,
        pillar_scores=pillars,
        hard_overrides=overrides,
        risk_drivers=drivers,
    )
