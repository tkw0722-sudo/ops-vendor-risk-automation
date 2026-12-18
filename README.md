# ops-vendor-risk-automation

**Automated Vendor Risk Scoring, LLM-Assisted Triage & Human-in-the-Loop (HITL) Governance Pipeline**

> **Data & Security Notice**: This repository uses **100% synthetic mock vendor records** and runs fully offline by default via `MockLLMProvider`. It contains **zero real company data, zero client/vendor records, and zero API keys or secrets**.

---

## Why This Project Exists

In commercial and operations management, vendor risk reviews often break down in two opposite ways:
1. **Manual spreadsheets** don't scale and produce inconsistent escalation decisions.
2. **Unchecked LLM summaries** risk hiding high-impact compliance failures behind plausible-sounding prose.

This project demonstrates a pragmatic **AI Operations architecture** that separates **deterministic governance rules** from **LLM-assisted operational triage**:
- **Deterministic 4-Pillar Scoring Engine** (`scoring.py`): Computes transparent `0–100` scores across SLA Reliability (`35%`), Compliance & Security Hygiene (`30%`), Commercial Concentration (`20%`), and Responsiveness (`15%`), plus non-overridable governance hard-overrides (e.g., missing compliance certification + unsigned DPA always forces `CRITICAL`).
- **Pluggable LLM Triage Layer** (`llm_triage.py`): Uses a deterministic offline `MockLLMProvider` by default (zero keys needed for reproduction & CI), with an optional `OpenAICompatibleProvider` that reads `LLM_API_KEY` strictly from environment variables and safely falls back on error.
- **Human-in-the-Loop (HITL) Governance Gate** (`governance.py`): Automatically routes `CRITICAL`/`HIGH` vendors, hard-override triggers, or low-confidence AI summaries (`confidence < 0.80`) into prioritized review queues (`P1`/`P2`/`P3`) with explicit SLA windows and an immutable `audit_trail.jsonl`.
- **Automated Executive Reporting** (`reporter.py`): Generates a management-ready Markdown brief and structured JSON output in a single command.

## Architecture

```mermaid
flowchart LR
    A["Synthetic Vendor Data (JSON)"] --> B["4-Pillar Deterministic Scorer + Hard Overrides"]
    B --> C["Pluggable LLM Triage (Mock default / Optional Env API)"]
    B --> D["HITL Escalation Gate (Tier + Confidence + Overrides)"]
    C --> D
    D --> E["Executive Markdown Brief"]
    D --> F["Structured JSON Report"]
    D --> G["Immutable JSONL Audit Trail"]
```

## Quick Start (Zero Dependencies, Python 3.10+)

```bash
# Run end-to-end on the bundled 8 synthetic vendors (offline mock mode)
PYTHONPATH=src python3 -m vendor_risk_ops run \
  --input data/synthetic_vendors.json \
  --out-dir outputs \
  --provider mock

# Run the test suite
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Generated artifacts in `outputs/`:
- `outputs/vendor_risk_report.md` — Executive summary, HITL escalation queue, portfolio risk matrix, and vendor-by-vendor action briefs.
- `outputs/vendor_risk_report.json` — Machine-readable full assessment payload.
- `outputs/audit_trail.jsonl` — Line-delimited governance audit log for every evaluated vendor.

### Generating Larger Synthetic Datasets

```bash
python3 scripts/generate_mock_data.py --count 25 --seed 101 --out data/generated_vendors.json
```

### Optional Live LLM Mode (Bring Your Own Key)

Never commit `.env` files. To test against an OpenAI-compatible endpoint locally:

```bash
export LLM_API_KEY="your-key-here"
export LLM_MODEL="gpt-4o-mini"
PYTHONPATH=src python3 -m vendor_risk_ops run --provider openai
```

If the API call fails or returns malformed output, the provider automatically falls back to deterministic triage with `confidence=0.50`, triggering the HITL review queue so no vendor silently slips through.

## Author

Built by **Kelvin Tong (Tong Kai Wing)** — Commercial & Operations Manager focused on AI Operations, Workflow Automation, and Vendor & Risk Governance.
