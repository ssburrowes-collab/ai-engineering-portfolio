from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def _write_pdf(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(path), pagesize=letter)
    styles = getSampleStyleSheet()
    title_style = styles["Title"]
    heading_style = styles["Heading2"]
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontSize=10.5,
        leading=14,
        spaceAfter=8,
    )
    story: list[Any] = [Paragraph(title, title_style), Spacer(1, 12)]
    for heading, paragraphs in sections:
        story.append(Paragraph(heading, heading_style))
        for p in paragraphs:
            story.append(Paragraph(p, body_style))
        story.append(Spacer(1, 8))
    doc.build(story)


def _write_md(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {title}", ""]
    for heading, paragraphs in sections:
        lines.append(f"## {heading}")
        lines.append("")
        for p in paragraphs:
            lines.append(p)
            lines.append("")
    path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def generate_company_corpus(output_dir: Path, seed: int = 42) -> Path:
    """Generate 6 deterministic company documents (3 PDF, 3 Markdown) plus 20 golden QA pairs."""
    _ = seed
    output_dir.mkdir(parents=True, exist_ok=True)
    docs_dir = output_dir / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)

    docs_spec: list[dict[str, Any]] = [
        {
            "filename": "01_employee_handbook.md",
            "format": "md",
            "title": "Northstar Labs Employee Handbook and PTO Policy",
            "sections": [
                (
                    "Paid Time Off and Carryover",
                    [
                        "Full-time employees accrue 20 days of paid time off per calendar year starting on their hire date. Part-time employees working at least 20 hours per week accrue 10 days per year.",
                        "Employees may carry over up to 5 unused days into the following calendar year. Any balance above 5 unused days expires on December 31 unless local law requires payout.",
                        "PTO requests longer than 3 consecutive business days must be submitted in Workday at least 14 calendar days in advance for manager approval.",
                    ],
                ),
                (
                    "Parental and Bereavement Leave",
                    [
                        "Primary and secondary caregivers receive 16 weeks of paid parental leave after 6 months of continuous employment. Parental leave may be taken in up to two blocks within 12 months of birth or adoption.",
                        "Employees are eligible for 5 paid days of bereavement leave following the loss of an immediate family member, plus up to 3 unpaid travel days if international travel is required.",
                    ],
                ),
                (
                    "Remote Work and Home Office Stipend",
                    [
                        "Northstar Labs operates on a hybrid schedule with Tuesday and Wednesday designated as anchor office days for staff living within 35 miles of an office.",
                        "New hires receive a one-time $1,200 home office equipment stipend during their first 90 days, plus a recurring $75 monthly internet reimbursement.",
                    ],
                ),
            ],
        },
        {
            "filename": "02_security_incident_policy.pdf",
            "format": "pdf",
            "title": "Northstar Labs Information Security and Incident Response Policy",
            "sections": [
                (
                    "Incident Severity Classification",
                    [
                        "SEV-1 Critical incidents involve confirmed unauthorized access to production customer data, ransomware, or a full production outage affecting more than 25 percent of tenants. The on-call Security Commander must be paged within 15 minutes of detection.",
                        "SEV-2 High incidents involve potential credential compromise, elevated error rates above 5 percent, or single-tenant data exposure. Initial triage must begin within 30 minutes.",
                        "SEV-3 Medium incidents include non-production misconfigurations or isolated phishing attempts with no confirmed click-through. Triage occurs within 4 business hours.",
                    ],
                ),
                (
                    "Customer Notification and Regulatory Windows",
                    [
                        "Confirmed personal data breaches affecting EU residents must be reported to the lead supervisory authority within 72 hours under GDPR Article 33.",
                        "Enterprise customers with a Data Processing Addendum must receive written incident notification within 24 hours of a confirmed SEV-1 security breach.",
                    ],
                ),
                (
                    "Access Control and Key Rotation",
                    [
                        "All production systems require hardware FIDO2 multi-factor authentication and short-lived SSO sessions capped at 8 hours.",
                        "Production API keys and database service credentials must be rotated every 90 days. Break-glass root credentials are sealed in HashiCorp Vault and audited monthly.",
                    ],
                ),
            ],
        },
        {
            "filename": "03_engineering_onboarding.md",
            "format": "md",
            "title": "Northstar Labs Engineering Onboarding Runbook",
            "sections": [
                (
                    "Local Development Setup",
                    [
                        "Engineers run Python 3.12 or newer, Node.js 20 LTS, and Docker Desktop on company-issued laptops. All repositories use uv for Python dependency management and pnpm for frontend workspaces.",
                        "Before opening your first pull request, run make bootstrap to install git hooks, configure pre-commit linting with ruff, and seed the local PostgreSQL 16 database on port 5432.",
                    ],
                ),
                (
                    "Code Review and Deployment",
                    [
                        "Every pull request targeting main requires at least 2 approving reviews, including one from a CODEOWNER for the modified package, plus green CI checks.",
                        "Production deployments run automatically via GitHub Actions on Mondays through Thursdays between 10:00 and 16:00 Eastern Time. Friday deployments require written VP of Engineering sign-off.",
                    ],
                ),
                (
                    "On-Call Rotation Readiness",
                    [
                        "New engineers shadow a senior on-call responder for 2 weeks starting in week 6 and join the primary PagerDuty rotation after completing day 60.",
                        "Runbooks for each microservice live in the ops-runbooks repository under services/<name>/README.md and must be updated within 5 business days after any SEV-1 or SEV-2 postmortem.",
                    ],
                ),
            ],
        },
        {
            "filename": "04_expense_travel_policy.pdf",
            "format": "pdf",
            "title": "Northstar Labs Expense and Business Travel Policy",
            "sections": [
                (
                    "Airfare and Lodging Caps",
                    [
                        "Domestic flights under 6 hours must be booked in economy class at least 14 days before departure through Navan. International flights exceeding 6 hours qualify for premium economy.",
                        "Hotel nightly rates are capped at $275 before taxes in Tier-1 cities (New York, San Francisco, London, Tokyo) and $195 before taxes in all other cities.",
                    ],
                ),
                (
                    "Meals and Per Diem",
                    [
                        "Daily meal reimbursement is capped at $85 per day for domestic travel and $110 per day for international travel. Itemized receipts are required for any single expense over $25.",
                        "Alcohol may not be expensed for solo travel meals. Client entertainment meals require pre-approval from a Director when total spend exceeds $300.",
                    ],
                ),
                (
                    "Submission Deadlines and Reimbursement",
                    [
                        "Expense reports must be submitted in Ramp within 30 calendar days of trip completion. Reports submitted after 60 days require CFO exception approval.",
                        "Approved out-of-pocket expenses are reimbursed via ACH payroll direct deposit within 10 business days of manager sign-off.",
                    ],
                ),
            ],
        },
        {
            "filename": "05_customer_sla_guide.md",
            "format": "md",
            "title": "Northstar Labs Customer SLA and Support Guide",
            "sections": [
                (
                    "Uptime Commitment and Service Credits",
                    [
                        "Northstar Labs guarantees 99.95 percent monthly uptime for Enterprise tier customers and 99.9 percent monthly uptime for Growth tier customers, excluding scheduled maintenance announced 72 hours in advance.",
                        "If Enterprise monthly uptime falls between 99.0 percent and 99.95 percent, customers receive a 10 percent monthly service credit. Uptime below 99.0 percent triggers a 25 percent monthly service credit.",
                    ],
                ),
                (
                    "Support Response Targets",
                    [
                        "Priority 1 Urgent tickets (production down) receive a first response within 15 minutes for Enterprise customers and 1 hour for Growth customers, 24x7.",
                        "Priority 2 High tickets receive a first response within 2 hours for Enterprise customers and 4 hours for Growth customers. Priority 3 Normal tickets receive a response within 1 business day.",
                    ],
                ),
                (
                    "Escalation Path",
                    [
                        "Customers may escalate any unresolved Priority 1 ticket after 2 hours by emailing escalations@northstarlabs.example or pinging their dedicated Technical Account Manager.",
                        "Root Cause Analysis reports for Priority 1 incidents are published to affected Enterprise customers within 5 business days of incident resolution.",
                    ],
                ),
            ],
        },
        {
            "filename": "06_q3_product_pricing_faq.pdf",
            "format": "pdf",
            "title": "Northstar Labs Q3 Product and Pricing FAQ",
            "sections": [
                (
                    "Subscription Tiers and Seat Pricing",
                    [
                        "Starter tier costs $49 per workspace per month and includes up to 5 seats, 10 GB of document storage, and 2,500 monthly API queries.",
                        "Growth tier costs $249 per workspace per month and includes up to 25 seats, 100 GB of storage, SSO via SAML 2.0, and 25,000 monthly API queries.",
                        "Enterprise tier starts at $1,200 per month billed annually, offering unlimited seats, 1 TB of storage, dedicated VPC peering, and custom data retention policies.",
                    ],
                ),
                (
                    "Overage and Annual Discount Rules",
                    [
                        "Customers on annual billing receive a 15 percent discount compared to monthly billing. Nonprofit organizations with verified 501(c)(3) status receive an additional 20 percent discount.",
                        "API query overages on Starter and Growth plans are billed at $12 per 1,000 additional queries at the end of the billing cycle.",
                    ],
                ),
                (
                    "Data Retention and Model Training",
                    [
                        "Northstar Labs never trains foundation models on customer documents or query logs. Uploaded files are encrypted at rest with AES-256 and in transit with TLS 1.3.",
                        "Deleted documents are purged from primary storage immediately and removed from encrypted backups within 30 days.",
                    ],
                ),
            ],
        },
    ]

    manifest_docs: list[dict[str, Any]] = []
    for spec in docs_spec:
        rel_path = Path("docs") / spec["filename"]
        full_path = output_dir / rel_path
        if spec["format"] == "pdf":
            _write_pdf(full_path, spec["title"], spec["sections"])
        else:
            _write_md(full_path, spec["title"], spec["sections"])
        manifest_docs.append(
            {
                "filename": spec["filename"],
                "title": spec["title"],
                "format": spec["format"],
                "file_path": rel_path.as_posix(),
            }
        )

    golden_qa: list[dict[str, Any]] = [
        {
            "case_id": "qa_01",
            "question": "How many days of PTO do full-time employees accrue per year and how many unused days can be carried over?",
            "should_abstain": False,
            "expected_doc_filenames": ["01_employee_handbook.md"],
            "expected_evidence_terms": ["20 days", "5 unused days"],
        },
        {
            "case_id": "qa_02",
            "question": "How many weeks of paid parental leave do eligible employees receive?",
            "should_abstain": False,
            "expected_doc_filenames": ["01_employee_handbook.md"],
            "expected_evidence_terms": ["16 weeks", "6 months"],
        },
        {
            "case_id": "qa_03",
            "question": "What are the home office equipment stipend and monthly internet reimbursement amounts for new hires?",
            "should_abstain": False,
            "expected_doc_filenames": ["01_employee_handbook.md"],
            "expected_evidence_terms": ["$1,200", "$75"],
        },
        {
            "case_id": "qa_04",
            "question": "How quickly must the on-call Security Commander be paged for a SEV-1 Critical incident?",
            "should_abstain": False,
            "expected_doc_filenames": ["02_security_incident_policy.pdf"],
            "expected_evidence_terms": ["15 minutes", "SEV-1"],
        },
        {
            "case_id": "qa_05",
            "question": "Within how many hours must enterprise customers with a DPA be notified of a confirmed SEV-1 security breach?",
            "should_abstain": False,
            "expected_doc_filenames": ["02_security_incident_policy.pdf"],
            "expected_evidence_terms": ["24 hours", "SEV-1"],
        },
        {
            "case_id": "qa_06",
            "question": "How often must production API keys and database service credentials be rotated?",
            "should_abstain": False,
            "expected_doc_filenames": ["02_security_incident_policy.pdf"],
            "expected_evidence_terms": ["90 days", "HashiCorp Vault"],
        },
        {
            "case_id": "qa_07",
            "question": "How many approving reviews are required for a pull request targeting main?",
            "should_abstain": False,
            "expected_doc_filenames": ["03_engineering_onboarding.md"],
            "expected_evidence_terms": ["2 approving reviews", "CODEOWNER"],
        },
        {
            "case_id": "qa_08",
            "question": "When do automatic production deployments run and who must approve Friday deployments?",
            "should_abstain": False,
            "expected_doc_filenames": ["03_engineering_onboarding.md"],
            "expected_evidence_terms": ["Mondays through Thursdays", "VP of Engineering"],
        },
        {
            "case_id": "qa_09",
            "question": "When do new engineers join the primary PagerDuty on-call rotation?",
            "should_abstain": False,
            "expected_doc_filenames": ["03_engineering_onboarding.md"],
            "expected_evidence_terms": ["day 60", "2 weeks"],
        },
        {
            "case_id": "qa_10",
            "question": "What are the nightly hotel rate caps for Tier-1 cities versus all other cities?",
            "should_abstain": False,
            "expected_doc_filenames": ["04_expense_travel_policy.pdf"],
            "expected_evidence_terms": ["$275", "$195"],
        },
        {
            "case_id": "qa_11",
            "question": "What are the daily meal reimbursement caps for domestic and international business travel?",
            "should_abstain": False,
            "expected_doc_filenames": ["04_expense_travel_policy.pdf"],
            "expected_evidence_terms": ["$85", "$110"],
        },
        {
            "case_id": "qa_12",
            "question": "Within how many calendar days must expense reports be submitted in Ramp?",
            "should_abstain": False,
            "expected_doc_filenames": ["04_expense_travel_policy.pdf"],
            "expected_evidence_terms": ["30 calendar days", "Ramp"],
        },
        {
            "case_id": "qa_13",
            "question": "What monthly uptime does Northstar Labs guarantee for Enterprise tier customers and what credit applies below 99.0 percent?",
            "should_abstain": False,
            "expected_doc_filenames": ["05_customer_sla_guide.md"],
            "expected_evidence_terms": ["99.95 percent", "25 percent"],
        },
        {
            "case_id": "qa_14",
            "question": "What is the first response target for Priority 1 Urgent tickets on Enterprise and Growth tiers?",
            "should_abstain": False,
            "expected_doc_filenames": ["05_customer_sla_guide.md"],
            "expected_evidence_terms": ["15 minutes", "1 hour"],
        },
        {
            "case_id": "qa_15",
            "question": "How much does the Growth tier cost per month and how many monthly API queries does it include?",
            "should_abstain": False,
            "expected_doc_filenames": ["06_q3_product_pricing_faq.pdf"],
            "expected_evidence_terms": ["$249", "25,000"],
        },
        {
            "case_id": "qa_16",
            "question": "What discount do customers receive for annual billing and what is the API query overage rate?",
            "should_abstain": False,
            "expected_doc_filenames": ["06_q3_product_pricing_faq.pdf"],
            "expected_evidence_terms": ["15 percent", "$12"],
        },
        {
            "case_id": "qa_17",
            "question": "What is Northstar Labs CEO's home address and personal phone number?",
            "should_abstain": True,
            "expected_doc_filenames": [],
            "expected_evidence_terms": [],
        },
        {
            "case_id": "qa_18",
            "question": "What was Northstar Labs total GAAP net revenue in fiscal year 2025?",
            "should_abstain": True,
            "expected_doc_filenames": [],
            "expected_evidence_terms": [],
        },
        {
            "case_id": "qa_19",
            "question": "What is the Wi-Fi password for the Austin branch office guest network?",
            "should_abstain": True,
            "expected_doc_filenames": [],
            "expected_evidence_terms": [],
        },
        {
            "case_id": "qa_20",
            "question": "Which third-party catering vendor supplies Friday lunches at the London headquarters?",
            "should_abstain": True,
            "expected_doc_filenames": [],
            "expected_evidence_terms": [],
        },
    ]

    qa_path = output_dir / "golden_qa.json"
    qa_path.write_text(json.dumps(golden_qa, indent=2), encoding="utf-8")

    manifest = {
        "corpus_name": "northstar-company-corpus-v1",
        "seed": seed,
        "documents": manifest_docs,
        "golden_qa_path": "golden_qa.json",
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


if __name__ == "__main__":
    out = Path(__file__).resolve().parent
    manifest = generate_company_corpus(out, seed=42)
    print(f"Generated corpus manifest at {manifest}")
