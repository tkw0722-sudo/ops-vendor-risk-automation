"""Command-line entry point for vendor_risk_ops."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .reporter import run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vendor-risk-ops",
        description="Automated vendor risk scoring, LLM triage, and HITL governance pipeline.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_cmd = subparsers.add_parser("run", help="Run vendor risk pipeline on a JSON dataset.")
    run_cmd.add_argument(
        "--input",
        type=Path,
        default=Path("data/synthetic_vendors.json"),
        help="Path to synthetic vendor JSON file.",
    )
    run_cmd.add_argument(
        "--out-dir",
        type=Path,
        default=Path("outputs"),
        help="Directory for generated Markdown/JSON reports and audit trail.",
    )
    run_cmd.add_argument(
        "--provider",
        choices=("mock", "openai"),
        default="mock",
        help="LLM triage provider (default: offline deterministic mock).",
    )
    run_cmd.add_argument(
        "--baseline-report",
        type=Path,
        default=None,
        help="Optional prior-period report JSON to detect risk score degradation (>= +10 pts).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        summary = run_pipeline(
            input_path=args.input,
            out_dir=args.out_dir,
            provider_name=args.provider,
            baseline_report=args.baseline_report,
        )
        print(json.dumps(summary, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
