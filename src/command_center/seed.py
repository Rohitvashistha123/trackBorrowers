"""Seed the application with a MainStreet-only workspace."""

from __future__ import annotations

from datetime import UTC, datetime
import os

from .auth import hash_password
from .constants import DEFAULT_PASSWORD
from .db import _sync_verified_onboarding_data, transaction
from .mainstreet_intake import (
    MAINSTREET_APPROVED_CONTACTS,
    MAINSTREET_BORROWERS,
    MAINSTREET_CUSTOMER_NAME,
    MAINSTREET_SLACK_DM_ID,
    MAINSTREET_USERS,
)


LEGACY_USER_EMAILS = {
    "rohit@covenantiq.test",
    "maya@covenantiq.test",
    "jordan@covenantiq.test",
    "elena@covenantiq.test",
}

LEGACY_CUSTOMERS = {
    "Northstar Commercial Bank",
    "Harbor Point Capital",
    "Summit Rural Lending",
    "Meridian Community Bank",
}


def _ts(day: int, hour: int, minute: int = 0) -> str:
    return datetime(2026, 8, day, hour, minute, tzinfo=UTC).isoformat()


def _clear_workspace(connection) -> None:
    tables = [
        "ticket_notes",
        "ticket_source_links",
        "candidates",
        "source_messages",
        "sync_runs",
        "audit_events",
        "sessions",
        "tickets",
        "monitored_sources",
        "contacts",
        "borrowers",
        "customers",
        "users",
    ]
    for table in tables:
        connection.execute(f"DELETE FROM {table}")
    connection.execute("DELETE FROM sqlite_sequence")


def _has_legacy_demo_data(connection) -> bool:
    existing_user_emails = {
        row["email"]
        for row in connection.execute("SELECT email FROM users").fetchall()
    }
    if existing_user_emails & LEGACY_USER_EMAILS:
        return True

    existing_customer_names = {
        row["name"]
        for row in connection.execute("SELECT name FROM customers").fetchall()
    }
    if existing_customer_names & LEGACY_CUSTOMERS:
        return True

    source_types = {
        row["source_type"]
        for row in connection.execute("SELECT source_type FROM monitored_sources").fetchall()
    }
    if source_types and {"slack_channel", "gmail_label"} - source_types:
        return True

    return False


def seed_demo_data(db_path: str) -> None:
    with transaction(db_path) as connection:
        if _has_legacy_demo_data(connection):
            _clear_workspace(connection)

        existing = connection.execute("SELECT COUNT(*) AS count FROM users").fetchone()
        if existing["count"]:
            return

        created_at = _ts(1, 9)
        password_hash = hash_password(os.environ.get("COMMAND_CENTER_DEFAULT_PASSWORD", DEFAULT_PASSWORD))

        connection.executemany(
            """
            INSERT INTO users (id, name, email, password_hash, role, active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            [
                (
                    user["id"],
                    user["name"],
                    user["email"],
                    password_hash,
                    user["role"],
                    created_at,
                    created_at,
                )
                for user in MAINSTREET_USERS
            ],
        )

        connection.execute(
            """
            INSERT INTO customers (
                id, name, account_owner_user_id, lifecycle_stage, health, health_note,
                success_objectives, risks, next_meeting_at, target_go_live_date,
                renewal_date, last_meaningful_touch_at, archived_at, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
            """,
            (
                1,
                MAINSTREET_CUSTOMER_NAME,
                1,
                "Ongoing success",
                "Yellow",
                "MainStreet borrower decisions are tracked through a focused Brian/Rohit workspace across both Gmail and Slack.",
                "Keep borrower reporting, notifications, validation work, and Slack follow-ups visible across the MainStreet portfolio.",
                "Borrower-specific requests can still get lost if Brian and Rohit's Gmail and Slack conversations are not converted into issues quickly.",
                "2026-08-11",
                "2026-08-20",
                "2027-05-31",
                "2026-08-06",
                created_at,
                created_at,
            ),
        )

        connection.executemany(
            """
            INSERT INTO borrowers (id, customer_id, name, external_reference_url, active, created_at, updated_at)
            VALUES (?, 1, ?, ?, 1, ?, ?)
            """,
            [
                (
                    borrower_id,
                    borrower_name,
                    f"https://bankmainstreet.test/borrowers/{borrower_name.lower().replace(' ', '-')}",
                    created_at,
                    created_at,
                )
                for borrower_id, borrower_name in enumerate(MAINSTREET_BORROWERS, start=1)
            ],
        )
        _sync_verified_onboarding_data(connection)

        connection.executemany(
            """
            INSERT INTO contacts (
                id, customer_id, name, email, role_or_title, approved_for_gmail_ingestion,
                active, created_at, updated_at
            )
            VALUES (?, 1, ?, ?, ?, 1, 1, ?, ?)
            """,
            [
                (
                    contact["id"],
                    contact["name"],
                    contact["email"],
                    contact["role_or_title"],
                    created_at,
                    created_at,
                )
                for contact in MAINSTREET_APPROVED_CONTACTS
            ],
        )

        connection.executemany(
            """
            INSERT INTO monitored_sources (
                id, customer_id, source_type, external_source_id, display_name, enabled,
                last_successful_sync_at, sync_cursor, initial_lookback_days, created_at, updated_at
            )
            VALUES (?, 1, ?, ?, ?, 1, NULL, NULL, 6, ?, ?)
            """,
            [
                (
                    1,
                    "slack_channel",
                    MAINSTREET_SLACK_DM_ID,
                    "MainStreet Slack DM / Brian + Rohit",
                    created_at,
                    created_at,
                ),
                (
                    2,
                    "gmail_label",
                    "MainStreet_Brian_Rohit_Email",
                    "MainStreet Gmail / Brian + Rohit",
                    created_at,
                    created_at,
                ),
            ],
        )
