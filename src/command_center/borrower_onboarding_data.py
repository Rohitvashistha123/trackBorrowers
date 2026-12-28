"""Verified borrower onboarding data from MainStreet's status spreadsheet."""

from __future__ import annotations


SOURCE_URL = "https://docs.google.com/spreadsheets/d/14QQnPc5eb6GbSn1K4UGuHwDw0mmYXo9WoBBiv8gal3I/edit"

DATA_STATUSES = ("Yes", "No", "Not needed", "Partial")


def split_status_detail(value: str) -> tuple[str, str]:
    """Separate a sheet's free-form status cell into status and note fields."""
    cleaned = value.strip()
    if not cleaned:
        return "", ""
    if cleaned in {"Yes", "No", "Not needed"}:
        return cleaned, ""
    if cleaned.startswith("No;"):
        return "No", cleaned[3:].strip()
    if cleaned.startswith("Not needed;"):
        return "Not needed", cleaned[len("Not needed;"):].strip()
    if cleaned == "Not present":
        return "No", cleaned
    return "Partial", cleaned

CHECKLIST_ITEMS = [
    ("Credit Agreement Documentation", "Credit Agreement: Term Loan (All Loan Documents)"),
    ("Credit Agreement Documentation", "Credit Agreement: Revolver (If Applicable)"),
    ("Credit Agreement Documentation", "Credit Agreement Amendments (if any)"),
    ("Covenant Compliance", "Historical Covenant Compliance Certificates"),
    ("Covenant Compliance", "Historical Covenant Calculations (including details on all adjustments)"),
    ("Covenant Compliance", "Historical Reporting Covenant Borrower-Provided Responses"),
    ("Loan Servicing", "Historical Debt Service Payment Details (by loan, for each loan)"),
    ("Loan Servicing", "Projected Debt Service Payment Details (by loan, for each loan)"),
    ("Borrower Bank Account Data", "Borrower Historical Bank Account Balance (24 months prior to closing)"),
    ("Borrower Financial Data", "Borrower Historical Income Statement"),
    ("Borrower Financial Data", "Borrower Historical Balance Sheet"),
    ("Borrower Financial Data", "Borrower Provided Forecast Model"),
    ("Borrower Financial Data", "Details on other/external loans held by the Borrower"),
]

CONFIGURATION_STEPS = [
    "Onboarding Meeting Scheduled",
    "Company Details Configured",
    "Credit Agreement Loaded",
    "Loan(s) Configured",
    "Historical Debt Service Data Loaded",
    "Lender Loan Amortization Schedules Loaded",
    "External Debt Configured",
    "Operating Metrics Configured",
    "Financial Covenants Configured",
    "EBITDA Adjustments Configured",
    "Adjustments to Cash Flow Available for Debt Service Configured",
    "Reporting Covenants Configured",
    "Covenant Compliance Certificate Created as DocuSign Template",
    "Financials Loaded & Mapped",
    "Borrower Users Invited",
    "Borrower User Accounts Created",
]

SELECT_OILS_DETAILS = [
    "Yes", "Yes", "Yes", "Yes", "Yes", "Yes",
    "Need historical payments from Leo",
    "Need am schedule from Leo",
    "Not needed",
    "Financials till Nov'25 are granular on IS, BS; Consolidated financials available from March'26 onward",
    "Financials till Nov'25 are granular on IS, BS; Consolidated financials available from March'26 onward",
    "Need to check",
    "",
]

POOLWEB_DETAILS = [
    "Yes", "Yes", "Yes", "Yes", "Yes", "Yes",
    "Yes",
    "Need am schedule from Leo",
    "",
    "Since march'23",
    "Since march'23",
    "Not present",
    "Need to research",
]

FEAST_FETTLE_COVENANT_NOTE = (
    "No; A September 30, 2026, balance sheet is not required as part of the monthly reporting package "
    "but was provided as supplemental information to validate the Company's month-end cash balances. "
    "The first quarterly financial statements and covenant compliance certificate are due for the "
    "quarter ending December 31, 2026."
)

FEAST_FETTLE_DETAILS = [
    "Yes", "Yes", "Yes",
    FEAST_FETTLE_COVENANT_NOTE,
    FEAST_FETTLE_COVENANT_NOTE,
    "No",
    "Yes", "Yes",
    "Not needed",
    "IS Data available historically till Jan'26 and then from July-September'26",
    "BS Data is not available",
    "No",
    "No",
]

ACQUIREMED_DETAILS = [
    "Yes", "Yes", "Yes",
    "Not needed; it will be their first submission for Dec'26",
    "First submission in Dec'26; historical adjustments provided",
    "Not needed; it will be their first submission for Dec'26",
    "Yes", "Yes",
    "Not needed",
    "IS/BS monthly data, non-account-level, is available through May'26 (Acquire Med - TTM May Rollforward)",
    "IS/BS monthly data, non-account-level, is available through May'26 (Acquire Med - TTM May Rollforward)",
    "No",
    "No",
]


BORROWERS = [
    {
        "name": "Select Oils",
        "status": "In progress",
        "publishing": "Monthly",
        "attestation": "Quarterly",
        "loan_start": "March'26",
        "latest_email_date": "2026-11-12",
        "latest_email_excerpt": (
            "Thanks for kicking this off. Is there any way we can push this back for a couple of weeks? "
            "Ideally we focus on this in December if that works for you."
        ),
        "bank_contacts": "Stephen; Leo; Brent",
        "borrower_contacts": "Jeremy Coutinho — Silver Swan Capital; Kyle Detwiler — Silver Swan Capital",
        "meeting_status": "TBD in December",
        "details": SELECT_OILS_DETAILS,
    },
    {
        "name": "PoolWeb",
        "status": "In progress",
        "publishing": "Quarterly",
        "attestation": "Quarterly",
        "loan_start": "March'23",
        "latest_email_date": "2026-11-06",
        "latest_email_excerpt": (
            "PoolWeb will provide quarterly financial reporting by file upload rather than API. "
            "CovenantIQ will calculate quarterly covenants and support compliance certificate signing."
        ),
        "bank_contacts": "Stephen; Leo; Brent",
        "borrower_contacts": (
            "Chris Smith — Cottonwood Acquisitions; John Frye — PoolWeb; "
            "John Helenek — Cottonwood Acquisitions"
        ),
        "meeting_status": "November 10, 2026",
        "details": POOLWEB_DETAILS,
    },
    {
        "name": "Feast & Fettle",
        "status": "In progress",
        "publishing": "Quarterly",
        "attestation": "Quarterly",
        "loan_start": "March'23",
        "latest_email_date": "2026-11-10",
        "latest_email_excerpt": (
            "Brian introduced CovenantIQ and requested a one-hour onboarding call during the week of "
            "November 16. The team has not replied yet."
        ),
        "bank_contacts": "Stephen; Leo; Brent",
        "borrower_contacts": (
            "Carlos Ventura — Feast & Fettle; David Homonoff — Feast & Fettle; "
            "Max Breslau — Feast & Fettle"
        ),
        "meeting_status": "TBD; the team has not replied yet",
        "details": FEAST_FETTLE_DETAILS,
    },
    {
        "name": "AcquireMed",
        "status": "In progress",
        "publishing": "Monthly",
        "attestation": "Quarterly",
        "loan_start": "September'26",
        "latest_email_excerpt": (
            "The AcquireMed team was asked to schedule a one-hour onboarding call during the week of "
            "November 30 or December 7 and provide monthly account-level income statements and balance "
            "sheets for October 2024 through September 2026."
        ),
        "bank_contacts": "Stephen; Leo; Brent",
        "borrower_contacts": "Daniel Reichman — AcquireMed",
        "meeting_status": "TBD; the team has not replied yet",
        "details": ACQUIREMED_DETAILS,
    },
    {"name": "Donovon Equipment", "status": "Not started", "details": []},
    {"name": "Weyland Group", "status": "Not started", "details": []},
    {"name": "Pedestrian Traffic Management", "status": "Not started", "details": []},
]
