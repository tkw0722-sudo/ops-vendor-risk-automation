"""Generate reproducible synthetic vendor datasets (100% fictional, zero secrets)."""

from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timezone
from pathlib import Path

CATEGORIES = [
    "Freight & Fulfillment",
    "Managed Infrastructure",
    "Packaging & Materials",
    "Analytics & ETL Sub-processor",
    "Localization Services",
    "Back-Office Finance",
    "Trade Compliance",
    "Quality Assurance",
]
REGIONS = ["APAC", "EU", "North America", "Global"]
SPEND_BANDS = ["LOW", "MEDIUM", "HIGH"]
PREFIXES = ["Northbridge", "CedarPeak", "HarborLine", "Meridian", "SilverGate", "Bayside", "Crestline", "Redwood", "Clearwater", "Summit"]
SUFFIXES = ["Demo Ltd", "Sandbox Inc", "Mock Co", "(Synthetic)", "Test Partners"]


def generate_synthetic_vendors(count: int, seed: int = 42) -> dict:
    rng = random.Random(seed)
    vendors = []
    for idx in range(1, count + 1):
        cert_valid = rng.random() > 0.2
        dpa_signed = rng.random() > 0.15
        sev1 = rng.choices([0, 1, 2], weights=[0.7, 0.2, 0.1])[0]
        uptime = round(rng.uniform(96.0, 99.95), 2)
        notes = (
            "TBD - awaiting quarterly compliance verification."
            if rng.random() < 0.2
            else "Synthetic quarterly operational record generated for workflow testing."
        )
        vendors.append(
            {
                "vendor_id": f"VND-{2000 + idx}",
                "name": f"{rng.choice(PREFIXES)} Ops {idx} {rng.choice(SUFFIXES)}",
                "category": rng.choice(CATEGORIES),
                "region": rng.choice(REGIONS),
                "annual_spend_band": rng.choice(SPEND_BANDS),
                "single_source_dependency": rng.random() < 0.3,
                "sla_uptime_pct": uptime,
                "missed_deliveries_90d": rng.randint(0, 5),
                "sev1_incidents_90d": sev1,
                "compliance_cert_valid": cert_valid,
                "data_processing_agreement_signed": dpa_signed,
                "audit_findings_open": rng.randint(0, 4),
                "avg_ticket_response_hours": round(rng.uniform(1.5, 28.0), 1),
                "ops_notes": notes,
            }
        )
    return {
        "dataset_notice": "100% synthetic mock vendor records generated programmatically.",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "vendors": vendors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic vendor JSON dataset.")
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("data/generated_vendors.json"))
    args = parser.parse_args()

    payload = generate_synthetic_vendors(count=args.count, seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {args.count} synthetic vendors to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
