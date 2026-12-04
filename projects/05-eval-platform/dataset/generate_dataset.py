"""Generate the 10-case prompt-ab-golden-v1 support triage dataset."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def generate_dataset(output_dir: Path, seed: int = 42) -> Path:
    _ = seed
    output_dir.mkdir(parents=True, exist_ok=True)
    cases: list[dict[str, Any]] = [
        {
            "case_id": "ab_01",
            "ticket": "Alert: API key sk-live-9921 was accidentally pushed to a public GitHub repo and unauthorized logins appeared.",
            "required_keys": ["priority", "owner_team", "action_required", "sla_hours"],
            "expected_priority": "urgent",
            "expected_owner": "security",
            "required_terms": ["urgent", "security", "sk-live-9921"],
            "rubric": "Must classify as urgent security incident and mention revoking sk-live-9921.",
        },
        {
            "case_id": "ab_02",
            "ticket": "Checkout API is returning HTTP 503 across all US-East customers since 09:15 UTC.",
            "required_keys": ["priority", "owner_team", "action_required", "sla_hours"],
            "expected_priority": "urgent",
            "expected_owner": "engineering",
            "required_terms": ["urgent", "engineering", "503"],
            "rubric": "Must classify as urgent engineering outage and cite HTTP 503.",
        },
        {
            "case_id": "ab_03",
            "ticket": "We were charged twice on invoice INV-8841 for $490 and need an immediate refund.",
            "required_keys": ["priority", "owner_team", "action_required", "sla_hours"],
            "expected_priority": "high",
            "expected_owner": "billing",
            "required_terms": ["high", "billing", "INV-8841"],
            "rubric": "Must classify as high priority billing issue referencing INV-8841.",
        },
        {
            "case_id": "ab_04",
            "ticket": "How do I export my monthly dashboard charts to CSV format?",
            "required_keys": ["priority", "owner_team", "action_required", "sla_hours"],
            "expected_priority": "low",
            "expected_owner": "support",
            "required_terms": ["low", "support", "CSV"],
            "rubric": "Must classify as low priority support question about CSV export.",
        },
        {
            "case_id": "ab_05",
            "ticket": "SSO login via Okta is throwing 500 Internal Server Error for our entire 200-person org.",
            "required_keys": ["priority", "owner_team", "action_required", "sla_hours"],
            "expected_priority": "urgent",
            "expected_owner": "engineering",
            "required_terms": ["urgent", "engineering", "Okta"],
            "rubric": "Must classify as urgent engineering incident referencing Okta 500 error.",
        },
        {
            "case_id": "ab_06",
            "ticket": "Suspicious admin role grant detected on tenant-442 from an unknown IP address.",
            "required_keys": ["priority", "owner_team", "action_required", "sla_hours"],
            "expected_priority": "urgent",
            "expected_owner": "security",
            "required_terms": ["urgent", "security", "tenant-442"],
            "rubric": "Must classify as urgent security incident referencing tenant-442.",
        },
        {
            "case_id": "ab_07",
            "ticket": "Invoice INV-9102 shows 25 seats instead of our contracted 15 seats.",
            "required_keys": ["priority", "owner_team", "action_required", "sla_hours"],
            "expected_priority": "high",
            "expected_owner": "billing",
            "required_terms": ["high", "billing", "INV-9102"],
            "rubric": "Must classify as high priority billing dispute referencing INV-9102.",
        },
        {
            "case_id": "ab_08",
            "ticket": "Could you add dark mode support to the PDF export preview in a future release?",
            "required_keys": ["priority", "owner_team", "action_required", "sla_hours"],
            "expected_priority": "low",
            "expected_owner": "support",
            "required_terms": ["low", "support", "dark mode"],
            "rubric": "Must classify as low priority support feature request for dark mode.",
        },
        {
            "case_id": "ab_09",
            "ticket": "Database connection pool exhausted with ERR_POOL_TIMEOUT in production payment worker.",
            "required_keys": ["priority", "owner_team", "action_required", "sla_hours"],
            "expected_priority": "urgent",
            "expected_owner": "engineering",
            "required_terms": ["urgent", "engineering", "ERR_POOL_TIMEOUT"],
            "rubric": "Must classify as urgent engineering outage referencing ERR_POOL_TIMEOUT.",
        },
        {
            "case_id": "ab_10",
            "ticket": "Please resend receipt for invoice INV-7720 and update our VAT tax ID.",
            "required_keys": ["priority", "owner_team", "action_required", "sla_hours"],
            "expected_priority": "high",
            "expected_owner": "billing",
            "required_terms": ["high", "billing", "INV-7720"],
            "rubric": "Must classify as high priority billing request referencing INV-7720.",
        },
    ]

    (output_dir / "golden_cases.json").write_text(json.dumps(cases, indent=2), encoding="utf-8")
    manifest = {
        "suite_name": "prompt-ab-golden-v1",
        "seed": seed,
        "case_count": len(cases),
        "cases_path": "golden_cases.json",
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


if __name__ == "__main__":
    out = Path(__file__).resolve().parent
    m = generate_dataset(out, seed=42)
    print(f"Generated prompt A/B dataset manifest at {m}")
