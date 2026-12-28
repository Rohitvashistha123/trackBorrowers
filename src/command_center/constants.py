"""Shared enumerations and static configuration."""

ROLES = ["Admin", "Member", "Viewer"]

CATEGORIES = [
    "Implementation",
    "Loan configuration",
    "Covenant configuration",
    "Data collection",
    "Data validation",
    "Training and adoption",
    "Product issue",
    "Product request",
    "Relationship management",
    "Renewal or expansion",
    "Other",
]

STATUSES = [
    "New",
    "Internal action required",
    "In progress",
    "Waiting on customer",
    "Waiting on product or engineering",
    "Blocked",
    "Completed",
    "Closed without action",
]

PRIORITIES = ["Critical", "High", "Medium", "Low"]

LIFECYCLE_STAGES = [
    "Contracted",
    "Internal handoff",
    "Configuration",
    "Data collection",
    "Validation",
    "Training",
    "Go-live",
    "Adoption",
    "Ongoing success",
    "Renewal or expansion",
    "Paused",
    "Churned",
]

HEALTH_OPTIONS = ["Green", "Yellow", "Red", "Not assessed"]

WAITING_ON_TYPES = [
    "none",
    "customer",
    "contact",
    "internal",
    "product_engineering",
    "third_party",
]

CANDIDATE_REVIEW_STATUSES = [
    "Unreviewed",
    "Approved",
    "Merged",
    "Dismissed",
    "Informational",
]

CONFIDENCE_LEVELS = ["High", "Medium", "Low"]

SOURCE_TYPES = ["slack_channel", "gmail_label", "gmail_contact"]

SYNC_STATUSES = ["Success", "Failed", "Running", "Paused"]

BORROWER_UPDATE_STATUSES = ["Proposed", "Queued", "In progress", "Waiting on bank", "Waiting on borrower", "Done", "Archived"]

BORROWER_UPDATE_TYPES = [
    "Covenant setup",
    "Reporting requirement",
    "Compliance certificate",
    "Operating metric",
    "Financial statement",
    "Borrower communication",
    "Data cleanup",
    "Training",
    "Other",
]

BORROWER_UPDATE_IMPACTS = ["High", "Medium", "Low"]

BORROWER_ONBOARDING_STATUSES = [
    "Not started",
    "In progress",
    "Discovery",
    "Data collection",
    "Configuration",
    "Validation",
    "Training",
    "Ready for go-live",
    "Live",
    "Blocked",
    "Paused",
]

BORROWER_DATA_STATUSES = ["Yes", "No", "Not needed", "Partial"]

BORROWER_REPORTING_MODES = ["API", "Upload", "API + Upload", "Not decided"]

DISMISSAL_REASONS = [
    "Not actionable",
    "Duplicate",
    "Already completed",
    "Wrong customer",
    "Noise",
    "Other",
]

DEFAULT_PASSWORD = "CovenantIQ!2026"
