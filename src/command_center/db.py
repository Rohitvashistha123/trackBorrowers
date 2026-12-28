"""Database setup and connection helpers."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA_PATH = Path(__file__).with_name("schema.sql")

BORROWER_ONBOARDING_COLUMNS = {
    "onboarding_status": "TEXT NOT NULL DEFAULT 'Not started'",
    "onboarding_owner_user_id": "INTEGER REFERENCES users(id) ON DELETE SET NULL",
    "onboarding_target_date": "TEXT",
    "onboarding_next_step": "TEXT",
    "onboarding_source_url": "TEXT",
    "onboarding_publishing": "TEXT",
    "onboarding_attestation": "TEXT",
    "onboarding_loan_start": "TEXT",
    "onboarding_latest_email_date": "TEXT",
    "onboarding_latest_email_excerpt": "TEXT",
    "onboarding_email_context": "TEXT",
    "onboarding_meeting_status": "TEXT",
    "onboarding_bank_contacts": "TEXT",
    "onboarding_borrower_contacts": "TEXT",
    "customer_success_reporting_mode": "TEXT",
    "customer_success_next_submission": "TEXT",
    "customer_success_next_submission_date": "TEXT",
    "customer_success_accounting_system": "TEXT",
    "customer_success_commentary": "TEXT",
}

BORROWER_ONBOARDING_ITEM_COLUMNS = {
    "data_status": "TEXT",
    "note": "TEXT",
    "source_status_detail": "TEXT",
    "user_edited": "INTEGER NOT NULL DEFAULT 0",
}


class ManagedConnection(sqlite3.Connection):
    """Close sqlite connections when exiting a context manager block."""

    def __exit__(self, exc_type, exc_val, exc_tb):  # type: ignore[override]
        outcome = super().__exit__(exc_type, exc_val, exc_tb)
        self.close()
        return outcome


def connect(db_path: str) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path, factory=ManagedConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(db_path: str) -> None:
    with connect(db_path) as connection:
        connection.executescript(SCHEMA_PATH.read_text())
        borrower_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(borrowers)").fetchall()
        }
        for name, definition in BORROWER_ONBOARDING_COLUMNS.items():
            if name not in borrower_columns:
                connection.execute(f"ALTER TABLE borrowers ADD COLUMN {name} {definition}")
        item_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(borrower_onboarding_items)").fetchall()
        }
        for name, definition in BORROWER_ONBOARDING_ITEM_COLUMNS.items():
            if name not in item_columns:
                connection.execute(f"ALTER TABLE borrower_onboarding_items ADD COLUMN {name} {definition}")
        _sync_verified_onboarding_data(connection)


def _sync_verified_onboarding_data(connection: sqlite3.Connection) -> None:
    """Upsert only values verified in the linked onboarding spreadsheet."""
    from .borrower_onboarding_data import BORROWERS, CHECKLIST_ITEMS, CONFIGURATION_STEPS, SOURCE_URL, split_status_detail

    customer = connection.execute("SELECT id FROM customers WHERE name = 'MainStreet Bank'").fetchone()
    if customer is None:
        return
    now = "2026-11-18T00:00:00+00:00"
    for source in BORROWERS:
        borrower = connection.execute(
            "SELECT id FROM borrowers WHERE customer_id = ? AND name = ?",
            (customer["id"], source["name"]),
        ).fetchone()
        if borrower is None:
            cursor = connection.execute(
                """
                INSERT INTO borrowers (
                    customer_id, name, external_reference_url, onboarding_status,
                    onboarding_source_url, active, created_at, updated_at
                ) VALUES (?, ?, NULL, ?, ?, 1, ?, ?)
                """,
                (customer["id"], source["name"], source["status"], SOURCE_URL, now, now),
            )
            borrower_id = cursor.lastrowid
        else:
            borrower_id = borrower["id"]
        connection.execute(
            """
            UPDATE borrowers SET
                onboarding_status = CASE
                    WHEN onboarding_status = 'Not started' AND ? = 'In progress' THEN 'In progress'
                    ELSE onboarding_status END,
                onboarding_source_url = ?, onboarding_publishing = ?,
                onboarding_attestation = ?, onboarding_loan_start = ?, onboarding_latest_email_date = ?,
                onboarding_latest_email_excerpt = ?,
                onboarding_email_context = CASE
                    WHEN onboarding_email_context IS NULL OR TRIM(onboarding_email_context) = '' THEN ?
                    ELSE onboarding_email_context END,
                onboarding_meeting_status = ?,
                onboarding_bank_contacts = ?,
                onboarding_borrower_contacts = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                source.get("status"), SOURCE_URL, source.get("publishing"), source.get("attestation"),
                source.get("loan_start"), source.get("latest_email_date"),
                source.get("latest_email_excerpt"), source.get("latest_email_excerpt"),
                source.get("meeting_status"), source.get("bank_contacts"),
                source.get("borrower_contacts"), now, borrower_id,
            ),
        )
        details = source.get("details", [])
        for index, ((category, item_name), status_detail) in enumerate(zip(CHECKLIST_ITEMS, details), start=1):
            data_status, note = split_status_detail(status_detail)
            connection.execute(
                """
                INSERT INTO borrower_onboarding_items
                    (borrower_id, category, item_name, status_detail, data_status, note,
                     source_status_detail, user_edited, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                ON CONFLICT(borrower_id, item_name) DO UPDATE SET
                    category = excluded.category,
                    status_detail = excluded.status_detail,
                    source_status_detail = excluded.source_status_detail,
                    data_status = CASE
                        WHEN borrower_onboarding_items.user_edited = 0 THEN excluded.data_status
                        ELSE borrower_onboarding_items.data_status END,
                    note = CASE
                        WHEN borrower_onboarding_items.user_edited = 0 THEN excluded.note
                        ELSE borrower_onboarding_items.note END,
                    sort_order = excluded.sort_order,
                    updated_at = excluded.updated_at
                """,
                (borrower_id, category, item_name, status_detail, data_status, note, status_detail, index, now, now),
            )
        for index, item_name in enumerate(CONFIGURATION_STEPS, start=len(CHECKLIST_ITEMS) + 1):
            connection.execute(
                """
                INSERT INTO borrower_onboarding_items
                    (borrower_id, category, item_name, status_detail, data_status, note,
                     source_status_detail, user_edited, sort_order, created_at, updated_at)
                VALUES (?, 'Configuration Steps', ?, '', '', '', '', 0, ?, ?, ?)
                ON CONFLICT(borrower_id, item_name) DO UPDATE SET
                    category = excluded.category,
                    sort_order = excluded.sort_order,
                    updated_at = excluded.updated_at
                """,
                (borrower_id, item_name, index, now, now),
            )


@contextmanager
def transaction(db_path: str) -> Iterator[sqlite3.Connection]:
    connection = connect(db_path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
