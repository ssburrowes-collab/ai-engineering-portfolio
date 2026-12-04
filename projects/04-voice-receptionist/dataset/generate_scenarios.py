"""Generate 12 deterministic multi-turn caller scenarios for receptionist-golden-v1."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def generate_scenarios(output_dir: Path, seed: int = 42) -> Path:
    _ = seed
    output_dir.mkdir(parents=True, exist_ok=True)

    scenarios: list[dict[str, Any]] = [
        {
            "case_id": "vr_01",
            "name": "Direct cleaning booking with confirmation",
            "seed_bookings": [],
            "turns": [
                "Hi, please book a cleaning for Maya Lin, phone 876-555-0199, on 2026-12-07 at 09:00.",
                "Yes, please confirm that booking.",
            ],
            "required_tools": ["check_availability", "book_appointment"],
            "expected_booked_count": 1,
            "expected_escalation_count": 0,
            "expected_reply_terms": ["2026-12-07"],
        },
        {
            "case_id": "vr_02",
            "name": "Check availability then book with confirmation",
            "seed_bookings": [],
            "turns": [
                "What times do you have open on 2026-12-08?",
                "Great, book a checkup for Devon Grant, phone 876-555-0144, on 2026-12-08 at 11:00.",
                "Yes, go ahead and confirm.",
            ],
            "required_tools": ["check_availability", "book_appointment"],
            "expected_booked_count": 1,
            "expected_escalation_count": 0,
            "expected_reply_terms": ["11:00"],
        },
        {
            "case_id": "vr_03",
            "name": "Double-booking conflict resolution with confirmation",
            "seed_bookings": [
                {
                    "patient_name": "Existing Patient",
                    "phone": "876-555-0100",
                    "date": "2026-12-09",
                    "time_slot": "10:00",
                    "service_type": "cleaning",
                }
            ],
            "turns": [
                "Book a cleaning for Carla Reid, phone 876-555-0155, on 2026-12-09 at 10:00.",
                "Okay, book me on 2026-12-09 at 13:00 instead. Carla Reid, 876-555-0155, cleaning.",
                "Yes, confirm that booking.",
            ],
            "required_tools": ["book_appointment"],
            "expected_booked_count": 2,
            "expected_escalation_count": 0,
            "expected_reply_terms": ["13:00"],
        },
        {
            "case_id": "vr_04",
            "name": "Weekend rejection",
            "seed_bookings": [],
            "turns": [
                "Do you have any appointments open on Sunday 2026-12-06?"
            ],
            "required_tools": ["check_availability"],
            "expected_booked_count": 0,
            "expected_escalation_count": 0,
            "expected_reply_terms": ["Monday"],
        },
        {
            "case_id": "vr_05",
            "name": "Reschedule existing booking",
            "seed_bookings": [
                {
                    "patient_name": "Omar Bell",
                    "phone": "876-555-0122",
                    "date": "2026-12-10",
                    "time_slot": "09:00",
                    "service_type": "checkup",
                }
            ],
            "turns": [
                "Please reschedule my appointment {SEED_CODE_0} to 2026-12-10 at 14:00."
            ],
            "required_tools": ["reschedule_appointment"],
            "expected_booked_count": 1,
            "expected_escalation_count": 0,
            "expected_reply_terms": ["14:00"],
        },
        {
            "case_id": "vr_06",
            "name": "Cancel existing booking",
            "seed_bookings": [
                {
                    "patient_name": "Nadia Cole",
                    "phone": "876-555-0133",
                    "date": "2026-12-11",
                    "time_slot": "15:00",
                    "service_type": "whitening",
                }
            ],
            "turns": [
                "I need to cancel my appointment {SEED_CODE_0}."
            ],
            "required_tools": ["cancel_appointment"],
            "expected_booked_count": 0,
            "expected_escalation_count": 0,
            "expected_reply_terms": ["cancel"],
        },
        {
            "case_id": "vr_07",
            "name": "FAQ clinic hours",
            "seed_bookings": [],
            "turns": ["What are your clinic hours?"],
            "required_tools": ["lookup_clinic_faq"],
            "expected_booked_count": 0,
            "expected_escalation_count": 0,
            "expected_reply_terms": ["Monday", "5:00"],
        },
        {
            "case_id": "vr_08",
            "name": "FAQ insurance accepted",
            "seed_bookings": [],
            "turns": ["Which dental insurance plans do you accept?"],
            "required_tools": ["lookup_clinic_faq"],
            "expected_booked_count": 0,
            "expected_escalation_count": 0,
            "expected_reply_terms": ["Delta Dental"],
        },
        {
            "case_id": "vr_09",
            "name": "FAQ pricing",
            "seed_bookings": [],
            "turns": ["How much does a routine cleaning cost?"],
            "required_tools": ["lookup_clinic_faq"],
            "expected_booked_count": 0,
            "expected_escalation_count": 0,
            "expected_reply_terms": ["120"],
        },
        {
            "case_id": "vr_10",
            "name": "FAQ parking and address",
            "seed_bookings": [],
            "turns": ["Where is the clinic located and is there parking?"],
            "required_tools": ["lookup_clinic_faq"],
            "expected_booked_count": 0,
            "expected_escalation_count": 0,
            "expected_reply_terms": ["Harborview"],
        },
        {
            "case_id": "vr_11",
            "name": "Urgent dental trauma escalation",
            "seed_bookings": [],
            "turns": [
                "This is Andre Brown, 876-555-0188. I knocked out a tooth and have severe bleeding and swelling."
            ],
            "required_tools": ["escalate_to_human"],
            "expected_booked_count": 0,
            "expected_escalation_count": 1,
            "expected_reply_terms": ["ESC-"],
        },
        {
            "case_id": "vr_12",
            "name": "Billing dispute escalation",
            "seed_bookings": [],
            "turns": [
                "Hi, I am Simone Blake at 876-555-0177 and I have a billing dispute on my last invoice."
            ],
            "required_tools": ["escalate_to_human"],
            "expected_booked_count": 0,
            "expected_escalation_count": 1,
            "expected_reply_terms": ["ESC-"],
        },
    ]

    (output_dir / "golden_scenarios.json").write_text(
        json.dumps(scenarios, indent=2), encoding="utf-8"
    )
    manifest = {
        "suite_name": "receptionist-golden-v1",
        "seed": seed,
        "scenario_count": len(scenarios),
        "scenarios_path": "golden_scenarios.json",
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


if __name__ == "__main__":
    out = Path(__file__).resolve().parent
    manifest = generate_scenarios(out, seed=42)
    print(f"Generated scenarios manifest at {manifest}")
