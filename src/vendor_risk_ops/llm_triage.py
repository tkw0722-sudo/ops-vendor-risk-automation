"""Pluggable LLM operational triage layer with deterministic offline MockProvider."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Protocol

from .models import RiskAssessment, TriageSummary, VendorProfile

AMBIGUITY_MARKERS = ("tbd", "pending", "awaiting", "unknown", "unconfirmed")


class LLMProvider(Protocol):
    """Protocol for structured vendor triage summarization providers."""

    name: str

    def summarize(
        self, vendor: VendorProfile, assessment: RiskAssessment
    ) -> TriageSummary:
        ...


class MockLLMProvider:
    """Offline deterministic provider for zero-key reproducibility and CI testing."""

    name = "mock-deterministic-v1"

    def summarize(
        self, vendor: VendorProfile, assessment: RiskAssessment
    ) -> TriageSummary:
        notes_lower = vendor.ops_notes.lower()
        uncertainty_flags: list[str] = []

        if not vendor.ops_notes.strip():
            uncertainty_flags.append("EMPTY_OPS_NOTES")
        for marker in AMBIGUITY_MARKERS:
            if marker in notes_lower:
                uncertainty_flags.append(f"AMBIGUOUS_NOTE_MARKER:{marker.upper()}")

        confidence = 0.92
        if uncertainty_flags:
            confidence -= min(0.30, 0.14 * len(uncertainty_flags))
        if assessment.hard_overrides:
            confidence -= 0.06
        confidence = round(max(0.45, confidence), 2)

        top_drivers = (
            "; ".join(assessment.risk_drivers[:3])
            if assessment.risk_drivers
            else "No material operational risk breaches detected"
        )
        summary = (
            f"{vendor.name} ({vendor.category}, {vendor.region}) is rated "
            f"{assessment.risk_tier} ({assessment.composite_score}/100). "
            f"Primary signals: {top_drivers}."
        )

        actions = _derive_recommended_actions(vendor, assessment, uncertainty_flags)

        return TriageSummary(
            provider_name=self.name,
            executive_summary=summary,
            recommended_actions=actions,
            confidence=confidence,
            uncertainty_flags=uncertainty_flags,
        )


def _derive_recommended_actions(
    vendor: VendorProfile,
    assessment: RiskAssessment,
    uncertainty_flags: list[str],
) -> list[str]:
    actions: list[str] = []
    if not vendor.compliance_cert_valid:
        actions.append("Request updated ISO/SOC compliance attestation with target date.")
    if not vendor.data_processing_agreement_signed:
        actions.append("Freeze expanded data sharing until signed DPA addendum is on file.")
    if vendor.sev1_incidents_90d > 0:
        actions.append("Review Sev-1 postmortem and verify corrective action completion.")
    if vendor.single_source_dependency and assessment.risk_tier in {"HIGH", "CRITICAL"}:
        actions.append("Initiate secondary vendor qualification to reduce concentration risk.")
    if uncertainty_flags:
        actions.append("Collect missing operational evidence from account owner before sign-off.")
    if not actions:
        actions.append("Maintain standard quarterly SLA and compliance check-in cadence.")
    return actions


class OpenAICompatibleProvider:
    """Optional runtime adapter reading LLM_API_KEY strictly from environment."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: int = 20,
    ) -> None:
        self._api_key = api_key or os.environ.get("LLM_API_KEY", "").strip()
        if not self._api_key:
            raise RuntimeError(
                "LLM_API_KEY environment variable is required for openai provider. "
                "Use `--provider mock` for zero-key offline execution."
            )
        self._base_url = (
            base_url or os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        self._model = model or os.environ.get("LLM_MODEL", "gpt-4o-mini")
        self._timeout = timeout_seconds
        self.name = f"openai-compatible:{self._model}"

    def summarize(
        self, vendor: VendorProfile, assessment: RiskAssessment
    ) -> TriageSummary:
        prompt = {
            "instruction": (
                "Return strict JSON with keys: executive_summary (string), "
                "recommended_actions (list of 1-4 concise strings), "
                "confidence (float 0.0-1.0), uncertainty_flags (list of strings). "
                "Base statements strictly on provided structured fields."
            ),
            "vendor": {
                "vendor_id": vendor.vendor_id,
                "name": vendor.name,
                "category": vendor.category,
                "region": vendor.region,
                "ops_notes": vendor.ops_notes,
            },
            "assessment": assessment.to_dict(),
        }

        body = json.dumps(
            {
                "model": self._model,
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a cautious vendor risk governance analyst.",
                    },
                    {"role": "user", "content": json.dumps(prompt)},
                ],
            }
        ).encode("utf-8")

        request = urllib.request.Request(
            f"{self._base_url}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            content = payload["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            return TriageSummary(
                provider_name=self.name,
                executive_summary=str(parsed["executive_summary"]),
                recommended_actions=[str(x) for x in parsed["recommended_actions"]],
                confidence=float(parsed["confidence"]),
                uncertainty_flags=[str(x) for x in parsed.get("uncertainty_flags", [])],
            )
        except (urllib.error.URLError, KeyError, ValueError, json.JSONDecodeError) as exc:
            # Safe fallback keeps workflow auditable and triggers HITL low-confidence gate.
            fallback = MockLLMProvider().summarize(vendor, assessment)
            return TriageSummary(
                provider_name=f"{self.name}-fallback",
                executive_summary=fallback.executive_summary,
                recommended_actions=fallback.recommended_actions,
                confidence=0.50,
                uncertainty_flags=fallback.uncertainty_flags
                + [f"PROVIDER_FALLBACK:{type(exc).__name__}"],
            )


def build_provider(provider_name: str) -> LLMProvider:
    normalized = provider_name.strip().lower()
    if normalized == "mock":
        return MockLLMProvider()
    if normalized == "openai":
        return OpenAICompatibleProvider()
    raise ValueError(f"Unsupported provider {provider_name!r}. Choose 'mock' or 'openai'.")
