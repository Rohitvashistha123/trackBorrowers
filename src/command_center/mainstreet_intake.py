"""Scoped MainStreet Bank communication fixtures and rule metadata."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


MAINSTREET_CUSTOMER_NAME = "MainStreet Bank"
MAINSTREET_START_DATE = "2026-08-01"
MAINSTREET_END_DATE = "2026-08-06"
MAINSTREET_SLACK_DM_ID = "D08E9PMMSDR"
CS_TASK_PREFIX = "CS:"
MAINSTREET_TIMEZONE = "America/Los_Angeles"
BRIAN_SLACK_USER_ID = "U08CCHX0WTC"
ROHIT_SLACK_USER_ID = "U08BPJJB7CP"


def default_slack_import_path(db_path: str | Path) -> Path:
    if os.environ.get("SLACK_IMPORT_PATH"):
        return Path(os.environ["SLACK_IMPORT_PATH"])
    return Path(db_path).with_name("slack_mainstreet_messages.json")


def _message_date_from_ts(ts: str) -> str:
    return datetime.fromtimestamp(float(ts), UTC).isoformat()


def _slack_boundary_timestamp(sync_filters: dict[str, str] | None, edge: str) -> str | None:
    if not sync_filters:
        return None
    value = sync_filters.get(f"slack_{edge}_date")
    if not value:
        return None
    hour = 0 if edge == "start" else 23
    minute = 0 if edge == "start" else 59
    second = 0 if edge == "start" else 59
    boundary = datetime.fromisoformat(value).replace(
        hour=hour,
        minute=minute,
        second=second,
        tzinfo=ZoneInfo(MAINSTREET_TIMEZONE),
    )
    return str(boundary.timestamp())


def has_live_slack_token() -> bool:
    return bool(os.environ.get("SLACK_BOT_TOKEN") or os.environ.get("SLACK_USER_TOKEN"))


def mainstreet_today_iso() -> str:
    return datetime.now(ZoneInfo(MAINSTREET_TIMEZONE)).date().isoformat()


def _clean_text(value: str) -> str:
    return " ".join(value.replace("\u00a0", " ").split())


def _excerpt(value: str, limit: int = 700) -> str:
    cleaned = _clean_text(value)
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "..."


def _borrower_from_text(text: str) -> str | None:
    lowered = text.lower()
    aliases = {
        "Kitchen Concepts": ("kitchen concepts", "kcp"),
        "CultureWise": ("culturewise", "culture wise", "cw"),
        "Associated HVAC": ("associated hvac", "ahvac", "associate hvac"),
        "Roundhouse": ("roundhouse", "roundhouse electric"),
        "All States Medical": ("all states medical", "all states m.e.d", "all states med", "american states m.e.d"),
        "American Wires": ("american wires",),
    }
    for borrower, terms in aliases.items():
        if any(re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", lowered) for term in terms):
            return borrower
    return None


def _is_cs_task(text: str) -> bool:
    lowered = text.lower()
    return lowered.lstrip().startswith(CS_TASK_PREFIX.lower()) or any(
        marker in lowered
        for marker in (
            "any luck scheduling",
            "to-do",
            "to do",
            "todo",
            "updates /",
            "need to",
            "we need to",
            "please",
            "would you please",
            "request stephen",
            "send miles",
            "send the invite",
            "should add",
            "should be",
            "makes most sense for you to",
            "are you able to",
            "can you",
            "create a new",
            "build this",
            "draft an email",
            "go ahead and",
            "re-open",
            "re-calculate",
            "re-attest",
            "reconcile",
            "discrepancies",
            "make any changes",
            "alert the",
            "may need updating",
            "assigning borrowers to lenders",
            "list out the questions",
            "borrower-related issues",
            "focus on configuring",
            "load them into",
            "follow up with him",
            "get the term loan amortization schedule",
            "downloaded and organized",
            "work with",
            "worth you discussing",
            "worth providing",
            "i'll let you reply",
            "attest",
            "publish",
            "update the",
            "remove ",
            "change this",
        )
    )


def _category_for_text(text: str) -> str:
    lowered = text.lower()
    if "assigning borrowers to lenders" in lowered:
        return "Implementation"
    if "product" in lowered and any(term in lowered for term in ("alert", "issue", "bug", "broken", "not working")):
        return "Product issue"
    if any(term in lowered for term in ("covenant", "operating metric", "monthly revenue", "monthly booking")):
        return "Covenant configuration"
    if any(term in lowered for term in ("amortization", "credit agreement", "loan")):
        return "Loan configuration"
    if any(term in lowered for term in ("validation", "mapping", "historical payment", "row")):
        return "Data validation"
    return "Implementation"


def _title_for_slack_task(borrower: str, text: str) -> str:
    lowered = text.lower()
    if borrower == "Roundhouse" and "to-do" in lowered:
        return "Complete Roundhouse borrower setup to-dos"
    if borrower == "Roundhouse" and "request stephen" in lowered and "covenant compliance certificate" in lowered:
        return "Request Roundhouse Q2 Covenant Compliance Certificate from Stephen"
    if borrower == "Roundhouse" and "send miles" in lowered and "invite" in lowered:
        return "Send Miles Roundhouse CIQ invite"
    if "assigning borrowers to lenders" in lowered:
        return f"Review {borrower} borrower-to-lender configuration"
    if borrower == "American Wires" and "downloaded and organized" in lowered:
        return "Review American Wires organized diligence files"
    if borrower == "American Wires" and ("list out the questions" in lowered or "borrower-related issues" in lowered):
        return "Prepare American Wires questions for MainStreet review"
    if borrower == "All States Medical" and "focus on configuring" in lowered:
        return "Configure All States Medical borrower instance"
    if borrower == "All States Medical" and "term loan amortization schedule" in lowered:
        return "Request All States Medical term loan amortization schedule from Leo"
    if borrower == "Kitchen Concepts" and "load them into" in lowered and "covenant compliance certificate" in lowered:
        return "Load KCP Q2 covenant compliance certificate materials"
    if borrower == "Roundhouse" and "follow up with him" in lowered:
        return "Follow up with Stephen on missing Roundhouse email"
    if borrower == "Kitchen Concepts" and ("reconcile" in lowered or "discrepancies" in lowered):
        return "Reconcile KCP covenant compliance calculation discrepancies"
    if "alert the" in lowered and "product" in lowered:
        return f"Alert product team about {borrower} reporting issue"
    if "draft an email" in lowered and "stephen" in lowered:
        return f"Draft Stephen email for {borrower} update"
    if "go ahead and send" in lowered and "cc me" in lowered:
        return f"Send Stephen {borrower} update email and cc Brian"
    if "go ahead and do it now" in lowered or ("made the changes" in lowered and "email" in lowered):
        return f"Make {borrower} adjustment changes before Stephen email"
    if any(term in lowered for term in ("re-open", "recalculate", "re-calculate", "re-attest", "reattest")):
        return f"Review {borrower} re-open and re-attest workflow"
    if ("ahvac" in lowered or "associated hvac" in lowered) and re.search(r"(?<![a-z0-9])cw(?![a-z0-9])|culturewise|culture wise", lowered):
        return "Schedule AHVAC and CultureWise review with Stephen"
    if "anthony" in lowered and ("attest" in lowered or "publish" in lowered or "accessing ciq" in lowered):
        return "Reply to Anthony with CIQ access and attest/publish instructions"
    if "covenant compliance certificate" in lowered or "custom report" in lowered:
        return f"Build {borrower} covenant compliance certificate report"
    if borrower == "CultureWise" and "operating metric" in lowered:
        return "Work CultureWise operating metrics and amortization updates"
    if "due date" in lowered or "financial statement" in lowered:
        return f"Review {borrower} reporting due-date change"
    if "amortization" in lowered:
        return f"Update {borrower} amortization schedule"
    if "remove" in lowered:
        return f"Remove {borrower} mistaken data entry"
    return f"Review {borrower} Slack CS task"


def _description_for_slack_task(borrower: str, text: str) -> str:
    return f"Review Brian's Slack task for {borrower} and decide whether to create or update the related CS implementation issue.\n\n{text.strip()}"


def _slack_permalink(message: dict[str, Any]) -> str:
    permalink = str(message.get("permalink") or "").strip()
    if permalink:
        return permalink
    channel_id = str(message.get("channel_id") or MAINSTREET_SLACK_DM_ID)
    ts = str(message["ts"])
    compact_ts = ts.replace(".", "")
    return f"https://slack.com/archives/{channel_id}/p{compact_ts}"


def _live_slack_messages(sync_filters: dict[str, str] | None = None) -> list[dict[str, Any]]:
    token = os.environ.get("SLACK_BOT_TOKEN") or os.environ.get("SLACK_USER_TOKEN")
    if not token:
        return []

    channel_id = os.environ.get("MAINSTREET_SLACK_CHANNEL_ID", MAINSTREET_SLACK_DM_ID)
    params = {
        "channel": channel_id,
        "limit": "100",
        "inclusive": "true",
    }
    oldest = _slack_boundary_timestamp(sync_filters, "start")
    latest = _slack_boundary_timestamp(sync_filters, "end")
    if oldest:
        params["oldest"] = oldest
    if latest:
        params["latest"] = latest

    request = Request(
        f"https://slack.com/api/conversations.history?{urlencode(params)}",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urlopen(request, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, TimeoutError, json.JSONDecodeError):
        return []
    if not payload.get("ok"):
        return []

    user_names = {
        BRIAN_SLACK_USER_ID: "Brian Camposano",
        ROHIT_SLACK_USER_ID: "Rohit Vashistha",
    }
    messages = []
    for message in payload.get("messages", []):
        if not isinstance(message, dict) or message.get("subtype"):
            continue
        user_id = str(message.get("user") or "")
        messages.append(
            {
                "channel_id": channel_id,
                "ts": str(message.get("ts") or ""),
                "thread_ts": str(message.get("thread_ts") or message.get("ts") or ""),
                "author_id": user_id,
                "author_name": user_names.get(user_id, "Slack user"),
                "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                "text": str(message.get("text") or ""),
            }
        )
    return messages


def _slack_message_to_fixture(message: dict[str, Any]) -> dict[str, Any] | None:
    text = str(message.get("text") or "").strip()
    ts = str(message.get("ts") or "").strip()
    if not text or not ts:
        return None
    borrower = str(message.get("borrower_name") or "").strip() or (_borrower_from_text(text) or "")
    if not borrower:
        return None

    is_prefixed = text.lower().lstrip().startswith(CS_TASK_PREFIX.lower())
    actionable = is_prefixed or _is_cs_task(text)
    confidence = "High" if actionable and is_prefixed else "High" if actionable else "Low"
    author_name = str(message.get("author_name") or message.get("user_name") or "Brian Camposano")
    author_identifier = str(message.get("author_identifier") or f"{author_name} \u2194 Rohit Vashistha")
    return {
        "source_key": "slack",
        "source_type": "slack_channel",
        "external_message_id": ts,
        "external_thread_id": str(message.get("thread_ts") or ts),
        "subject_or_channel": "Brian Camposano \u2194 Rohit Vashistha / MainStreet Slack DM",
        "message_timestamp": str(message.get("message_timestamp") or _message_date_from_ts(ts)),
        "source_permalink": _slack_permalink(message),
        "author_name": author_name,
        "author_identifier": author_identifier,
        "excerpt": _excerpt(text),
        "borrower_name": borrower,
        "actionable": actionable,
        "proposed_title": _title_for_slack_task(borrower, text),
        "proposed_description": _description_for_slack_task(borrower, text),
        "proposed_category": _category_for_text(text),
        "proposed_owner_email": "rohit.vashistha@covenantiq.test",
        "proposed_status": "Internal action required",
        "proposed_priority": "High" if actionable else "Medium",
        "proposed_due_date": None,
        "proposed_waiting_on_type": "internal",
        "proposed_waiting_on_text": f"{borrower} Slack CS task review",
        "proposed_next_follow_up_date": "2026-08-07",
        "actionability_reason": (
            f"Slack message uses the {CS_TASK_PREFIX} prefix for a CS task."
            if is_prefixed
            else "Slack message contains borrower-specific updates or to-do items that should be reviewed as an issue candidate."
        ),
        "confidence": confidence,
    }


def slack_import_fixtures(
    db_path: str | Path,
    sync_filters: dict[str, str] | None = None,
    *,
    allow_live: bool = False,
) -> list[dict[str, Any]]:
    live_enabled = allow_live and has_live_slack_token()
    messages = _live_slack_messages(sync_filters) if live_enabled else []
    # If live Slack is configured, do not fall back to stale cache/example data.
    # An empty live result should mean "no messages fetched for this window".
    if live_enabled:
        return [
            fixture
            for message in messages
            if isinstance(message, dict)
            for fixture in [_slack_message_to_fixture(message)]
            if fixture
        ]
    if not messages:
        path = default_slack_import_path(db_path)
        if not path.exists():
            return []
        try:
            payload = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return []
        messages = payload.get("messages", payload) if isinstance(payload, dict) else payload
    if not isinstance(messages, list):
        return []
    fixtures = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        fixture = _slack_message_to_fixture(message)
        if fixture:
            fixtures.append(fixture)
    return fixtures

MAINSTREET_USERS = [
    {
        "id": 1,
        "name": "Rohit Vashistha",
        "email": "rohit.vashistha@covenantiq.test",
        "role": "Admin",
    },
    {
        "id": 2,
        "name": "Brian Camposano",
        "email": "brian.camposano@covenantiq.test",
        "role": "Member",
    },
]

MAINSTREET_BORROWERS = [
    "Kitchen Concepts",
    "CultureWise",
    "Associated HVAC",
    "Roundhouse",
    "All States Medical",
    "American Wires",
]

MAINSTREET_APPROVED_CONTACTS = [
    {
        "id": 1,
        "name": "Brent",
        "email": "brent@mainstreetbank.test",
        "role_or_title": "MainStreet relationship manager",
    },
    {
        "id": 2,
        "name": "Stephen",
        "email": "stephen@mainstreetbank.test",
        "role_or_title": "MainStreet credit lead",
    },
    {
        "id": 3,
        "name": "Leon",
        "email": "leon@roundhouse.test",
        "role_or_title": "Roundhouse finance contact",
    },
    {
        "id": 4,
        "name": "Kitchen Concepts Ops",
        "email": "ops@kitchenconcepts.test",
        "role_or_title": "Kitchen Concepts operations",
    },
    {
        "id": 5,
        "name": "CultureWise Finance",
        "email": "finance@culturewise.test",
        "role_or_title": "CultureWise finance team",
    },
    {
        "id": 6,
        "name": "Associated HVAC Controller",
        "email": "controller@associatedhvac.test",
        "role_or_title": "Associated HVAC controller",
    },
]

MAINSTREET_SCOPE = {
    "customer_name": MAINSTREET_CUSTOMER_NAME,
    "focus_people": "Brian Camposano + Rohit Vashistha",
    "borrowers": MAINSTREET_BORROWERS,
    "date_window": {"start": MAINSTREET_START_DATE, "end": MAINSTREET_END_DATE},
    "summary": "MainStreet borrower emails and the Brian/Rohit Slack DM.",
    "source_labels": [
        "MainStreet Gmail / Brian + Rohit",
        "MainStreet Slack DM / Brian + Rohit",
    ],
    "slack_focus_label": "Brian Camposano ↔ Rohit Vashistha DM",
    "cs_task_prefix": CS_TASK_PREFIX,
    "approved_contact_names": [contact["name"] for contact in MAINSTREET_APPROVED_CONTACTS],
}


def conversation_fixtures() -> list[dict[str, Any]]:
    """Return deterministic MainStreet email and Slack fixtures within the scoped date window."""

    return [
        {
            "source_key": "gmail",
            "source_type": "gmail_label",
            "external_message_id": "mainstreet-gmail-kitchen-20260801-01",
            "external_thread_id": "mainstreet-gmail-thread-kitchen",
            "subject_or_channel": "Kitchen Concepts borrower notifications",
            "message_timestamp": "2026-08-01T16:05:00+00:00",
            "source_permalink": "https://mail.test/mainstreet/kitchen/20260801-01",
            "author_name": "Brent",
            "author_identifier": "Brent -> Rohit Vashistha, Brian Camposano",
            "excerpt": (
                "Could you confirm whether Kitchen Concepts should receive borrower "
                "notifications before the August reporting cycle closes?"
            ),
            "borrower_name": "Kitchen Concepts",
            "actionable": True,
            "proposed_title": "Confirm Kitchen Concepts borrower notification setup",
            "proposed_description": (
                "Confirm the notification decision for Kitchen Concepts and update "
                "the borrower settings before the August reporting cycle closes."
            ),
            "proposed_category": "Implementation",
            "proposed_owner_email": "rohit.vashistha@covenantiq.test",
            "proposed_status": "Internal action required",
            "proposed_priority": "High",
            "proposed_due_date": None,
            "proposed_waiting_on_type": "customer",
            "proposed_waiting_on_text": "MainStreet decision on borrower notifications",
            "proposed_next_follow_up_date": "2026-08-07",
            "actionability_reason": (
                "Brent asked for a borrower-specific configuration decision before "
                "the next reporting checkpoint."
            ),
            "confidence": "High",
        },
        {
            "source_key": "slack",
            "source_type": "slack_channel",
            "external_message_id": "mainstreet-slack-culturewise-20260806-091202",
            "external_thread_id": "mainstreet-slack-dm-brian-rohit",
            "subject_or_channel": "Brian Camposano ↔ Rohit Vashistha / MainStreet Slack DM",
            "message_timestamp": "2026-08-06T16:12:02+00:00",
            "source_permalink": "https://slack.test/client/TMAINSTREET/D08E9PMMSDR/p1786057922000000",
            "author_name": "Brian Camposano",
            "author_identifier": "Brian Camposano ↔ Rohit Vashistha",
            "excerpt": (
                "For CultureWise, I think we need to move the due date for the "
                "Financial Statements from 15 days post month end to 20 days post "
                "month end. This is my read of the loan modification agreement."
            ),
            "borrower_name": "CultureWise",
            "actionable": True,
            "proposed_title": "Review CultureWise financial statement due-date change",
            "proposed_description": (
                "Confirm Brian's read of the loan modification agreement and update "
                "the CultureWise reporting rule if the due date should move from 15 "
                "to 20 days post month-end."
            ),
            "proposed_category": "Covenant configuration",
            "proposed_owner_email": "rohit.vashistha@covenantiq.test",
            "proposed_status": "Internal action required",
            "proposed_priority": "High",
            "proposed_due_date": None,
            "proposed_waiting_on_type": "internal",
            "proposed_waiting_on_text": "Agreement interpretation and config review",
            "proposed_next_follow_up_date": "2026-08-07",
            "actionability_reason": (
                "Brian's Slack DM proposes a borrower-specific covenant reporting "
                "change that should become a tracked issue."
            ),
            "confidence": "High",
        },
        {
            "source_key": "gmail",
            "source_type": "gmail_label",
            "external_message_id": "mainstreet-gmail-associated-20260804-01",
            "external_thread_id": "mainstreet-gmail-thread-associated",
            "subject_or_channel": "Associated HVAC missing statements",
            "message_timestamp": "2026-08-04T17:40:00+00:00",
            "source_permalink": "https://mail.test/mainstreet/associated/20260804-01",
            "author_name": "Stephen",
            "author_identifier": "Stephen -> Rohit Vashistha, Brian Camposano",
            "excerpt": (
                "Associated HVAC is still missing June financial statements. What "
                "should we tell MainStreet about the next escalation step?"
            ),
            "borrower_name": "Associated HVAC",
            "actionable": True,
            "proposed_title": "Prepare Associated HVAC missing-statements follow-up",
            "proposed_description": (
                "Define the next escalation step for Associated HVAC's missing June "
                "financial statements and prepare the response back to MainStreet."
            ),
            "proposed_category": "Data collection",
            "proposed_owner_email": "brian.camposano@covenantiq.test",
            "proposed_status": "Waiting on customer",
            "proposed_priority": "High",
            "proposed_due_date": None,
            "proposed_waiting_on_type": "customer",
            "proposed_waiting_on_text": "Borrower reporting package and escalation path",
            "proposed_next_follow_up_date": "2026-08-07",
            "actionability_reason": (
                "Stephen raised a missing borrower deliverable and asked for a "
                "specific customer-facing follow-up plan."
            ),
            "confidence": "High",
        },
        {
            "source_key": "gmail",
            "source_type": "gmail_label",
            "external_message_id": "mainstreet-gmail-roundhouse-20260805-01",
            "external_thread_id": "mainstreet-gmail-thread-roundhouse",
            "subject_or_channel": "Roundhouse borrower mapping blocker",
            "message_timestamp": "2026-08-05T20:05:00+00:00",
            "source_permalink": "https://mail.test/mainstreet/roundhouse/20260805-01",
            "author_name": "Rohit Vashistha",
            "author_identifier": "Rohit Vashistha -> Brian Camposano · cc Leon",
            "excerpt": (
                "Roundhouse is still failing in validation because the borrower name "
                "mapping is not lining up with the loan package."
            ),
            "borrower_name": "Roundhouse",
            "actionable": True,
            "proposed_title": "Resolve Roundhouse borrower-name mapping blocker",
            "proposed_description": (
                "Investigate the Roundhouse borrower-name mapping mismatch that is "
                "blocking validation and decide whether the fix is configuration or "
                "source data."
            ),
            "proposed_category": "Data validation",
            "proposed_owner_email": "rohit.vashistha@covenantiq.test",
            "proposed_status": "Blocked",
            "proposed_priority": "High",
            "proposed_due_date": None,
            "proposed_waiting_on_type": "internal",
            "proposed_waiting_on_text": "Validation and borrower mapping review",
            "proposed_next_follow_up_date": "2026-08-07",
            "actionability_reason": (
                "The email describes an active validation blocker on a named "
                "borrower that needs an internal root-cause review."
            ),
            "confidence": "Medium",
        },
        {
            "source_key": "gmail",
            "source_type": "gmail_label",
            "external_message_id": "mainstreet-gmail-roundhouse-20260806-02",
            "external_thread_id": "mainstreet-gmail-thread-roundhouse",
            "subject_or_channel": "Roundhouse borrower mapping blocker",
            "message_timestamp": "2026-08-06T16:30:00+00:00",
            "source_permalink": "https://mail.test/mainstreet/roundhouse/20260806-02",
            "author_name": "Leon",
            "author_identifier": "Leon -> Rohit Vashistha, Brian Camposano",
            "excerpt": "Thanks, that lines up with what we have on our side.",
            "borrower_name": "Roundhouse",
            "actionable": False,
            "actionability_reason": (
                "This email is only an acknowledgment and does not introduce a new "
                "request, blocker, or decision."
            ),
            "confidence": "Low",
        },
        {
            "source_key": "slack",
            "source_type": "slack_channel",
            "external_message_id": "mainstreet-slack-ahvac-20260805-205644",
            "external_thread_id": "mainstreet-slack-dm-brian-rohit",
            "subject_or_channel": "Brian Camposano ↔ Rohit Vashistha / MainStreet Slack DM",
            "message_timestamp": "2026-08-06T03:56:44+00:00",
            "source_permalink": "https://slack.test/client/TMAINSTREET/D08E9PMMSDR/p1786017404000000",
            "author_name": "Brian Camposano",
            "author_identifier": "Brian Camposano ↔ Rohit Vashistha",
            "excerpt": (
                "In reviewing the Associate HVAC credit agreement, the monthly "
                "financial statements and borrowing base certificates have two "
                "different due dates. Are you able to change this in the AHVAC tenant?"
            ),
            "borrower_name": "Associated HVAC",
            "actionable": True,
            "proposed_title": "Update AHVAC reporting due dates in tenant configuration",
            "proposed_description": (
                "Review the Associated HVAC credit agreement timing and update the "
                "tenant configuration so financial statement and borrowing-base due "
                "dates match the agreement."
            ),
            "proposed_category": "Loan configuration",
            "proposed_owner_email": "rohit.vashistha@covenantiq.test",
            "proposed_status": "Internal action required",
            "proposed_priority": "High",
            "proposed_due_date": None,
            "proposed_waiting_on_type": "internal",
            "proposed_waiting_on_text": "Credit agreement review and tenant update",
            "proposed_next_follow_up_date": "2026-08-07",
            "actionability_reason": (
                "Brian asked in Slack for a borrower-specific configuration change in "
                "the AHVAC tenant."
            ),
            "confidence": "High",
        },
        {
            "source_key": "slack",
            "source_type": "slack_channel",
            "external_message_id": "mainstreet-slack-ahvac-20260806-094721",
            "external_thread_id": "mainstreet-slack-dm-brian-rohit",
            "subject_or_channel": "Brian Camposano ↔ Rohit Vashistha / MainStreet Slack DM",
            "message_timestamp": "2026-08-06T16:47:21+00:00",
            "source_permalink": "https://slack.test/client/TMAINSTREET/D08E9PMMSDR/p1786060041000000",
            "author_name": "Brian Camposano",
            "author_identifier": "Brian Camposano ↔ Rohit Vashistha",
            "excerpt": (
                "In AHVAC, can you remove an extra row for historical loan service "
                "payments for the Seller Note in June 2026? I added it mistakenly "
                "yesterday and can now see it in the Historical Payments widget."
            ),
            "borrower_name": "Associated HVAC",
            "actionable": True,
            "proposed_title": "Remove mistaken AHVAC seller-note payment row",
            "proposed_description": (
                "Remove the mistaken Seller Note historical payment row for June 2026 "
                "from the AHVAC tenant and confirm the Historical Payments widget is "
                "clean afterward."
            ),
            "proposed_category": "Data validation",
            "proposed_owner_email": "rohit.vashistha@covenantiq.test",
            "proposed_status": "Internal action required",
            "proposed_priority": "Medium",
            "proposed_due_date": None,
            "proposed_waiting_on_type": "internal",
            "proposed_waiting_on_text": "Tenant cleanup and validation check",
            "proposed_next_follow_up_date": "2026-08-07",
            "actionability_reason": (
                "Brian identified a mistaken historical-payment row in Slack and "
                "asked for a concrete tenant correction."
            ),
            "confidence": "High",
        },
        {
            "source_key": "slack",
            "source_type": "slack_channel",
            "external_message_id": "mainstreet-slack-roundhouse-20260805-180123",
            "external_thread_id": "mainstreet-slack-dm-brian-rohit",
            "subject_or_channel": "Brian Camposano ↔ Rohit Vashistha / MainStreet Slack DM",
            "message_timestamp": "2026-08-06T01:01:23+00:00",
            "source_permalink": "https://slack.test/client/TMAINSTREET/D08E9PMMSDR/p1786006883000000",
            "author_name": "Brian Camposano",
            "author_identifier": "Brian Camposano ↔ Rohit Vashistha",
            "excerpt": (
                "Roundhouse Electric to-dos: send welcome email, load financials for "
                "7/1/2025 through 6/30/2025, and load EBITDA adjustments through "
                "6/30/2026."
            ),
            "borrower_name": "Roundhouse",
            "actionable": True,
            "proposed_title": "Work Roundhouse onboarding and financial-load to-dos",
            "proposed_description": (
                "Track the Roundhouse onboarding and data-load work Brian outlined in "
                "Slack so the welcome email, financial loads, and EBITDA adjustments "
                "stay visible in one issue."
            ),
            "proposed_category": "Implementation",
            "proposed_owner_email": "brian.camposano@covenantiq.test",
            "proposed_status": "In progress",
            "proposed_priority": "Medium",
            "proposed_due_date": None,
            "proposed_waiting_on_type": "internal",
            "proposed_waiting_on_text": "Rohit and Brian task split",
            "proposed_next_follow_up_date": "2026-08-08",
            "actionability_reason": (
                "Brian used the Slack DM to outline concrete Roundhouse onboarding "
                "and data-load work items."
            ),
            "confidence": "High",
        },
        {
            "source_key": "slack",
            "source_type": "slack_channel",
            "external_message_id": "mainstreet-slack-culturewise-20260805-154655",
            "external_thread_id": "mainstreet-slack-dm-brian-rohit",
            "subject_or_channel": "Brian Camposano ↔ Rohit Vashistha / MainStreet Slack DM",
            "message_timestamp": "2026-08-05T22:46:55+00:00",
            "source_permalink": "https://slack.test/client/TMAINSTREET/D08E9PMMSDR/p1785973615000000",
            "author_name": "Brian Camposano",
            "author_identifier": "Brian Camposano ↔ Rohit Vashistha",
            "excerpt": "Thank you, re: CultureWise. It looks great.",
            "borrower_name": "CultureWise",
            "actionable": False,
            "actionability_reason": (
                "This Slack message is only an acknowledgment and does not add a new "
                "request, blocker, or commitment."
            ),
            "confidence": "Low",
        },
    ]
