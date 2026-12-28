"""Application service layer and business rules."""

from __future__ import annotations

import csv
from datetime import UTC, date, datetime, timedelta
import io
import json
import os
import sqlite3
from typing import Any

from . import constants
from .auth import iso_now, new_session_values, verify_password
from .db import connect, transaction
from .mainstreet_intake import (
    MAINSTREET_CUSTOMER_NAME,
    MAINSTREET_SCOPE,
    conversation_fixtures,
    default_slack_import_path,
    has_live_slack_token,
    mainstreet_today_iso,
    slack_import_fixtures,
)
from .validation import BorrowerInput, BorrowerUpdateInput, ContactInput, CustomerInput, TicketInput


OPEN_TICKET_STATUSES = ("New", "Internal action required", "In progress", "Waiting on customer", "Waiting on product or engineering", "Blocked")


class NotFoundError(Exception):
    """Raised when a requested record is missing."""


def _today() -> date:
    return datetime.now(UTC).date()


def _today_iso() -> str:
    return _today().isoformat()


def _dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row else None


def _dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def _filter_id(value: str | None) -> tuple[bool, int | None]:
    stripped = (value or "").strip()
    if not stripped:
        return False, None
    if not stripped.isdigit():
        return True, None
    parsed = int(stripped)
    return True, parsed if parsed > 0 else None


def _issue_prefix(customer_name: str | None) -> str:
    if not customer_name:
        return "ISS"
    words = [word for word in customer_name.replace("&", " ").replace("/", " ").split() if word]
    initials = "".join(word[0] for word in words[:3]).upper()
    if len(initials) >= 2:
        return initials
    letters = "".join(character for character in customer_name.upper() if character.isalpha())
    return letters[:3] or "ISS"


def _issue_key(customer_name: str | None, issue_id: int) -> str:
    return f"{_issue_prefix(customer_name)}-{issue_id:03d}"


def _attach_issue_keys(rows: list[dict[str, Any]], *, customer_field: str = "customer_name", id_field: str = "id") -> list[dict[str, Any]]:
    for row in rows:
        row["issue_key"] = _issue_key(row.get(customer_field), int(row[id_field]))
    return rows


def _fixture_in_sync_range(fixture: dict[str, Any], sync_filters: dict[str, str]) -> bool:
    source = fixture["source_key"]
    start = sync_filters.get(f"{source}_start_date")
    end = sync_filters.get(f"{source}_end_date")
    message_date = datetime.fromisoformat(fixture["message_timestamp"]).date().isoformat()
    if start and message_date < start:
        return False
    if end and message_date > end:
        return False
    return True


def _audit(
    connection: sqlite3.Connection,
    actor_user_id: int,
    entity_type: str,
    entity_id: int,
    action: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    connection.execute(
        """
        INSERT INTO audit_events (actor_user_id, entity_type, entity_id, action, before_json, after_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor_user_id,
            entity_type,
            entity_id,
            action,
            json.dumps(before, default=str) if before is not None else None,
            json.dumps(after, default=str) if after is not None else None,
            iso_now(),
        ),
    )


class CommandCenterService:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def authenticate(self, email: str, password: str) -> dict[str, Any] | None:
        with connect(self.db_path) as connection:
            user = connection.execute(
                """
                SELECT id, name, email, password_hash, role, active
                FROM users
                WHERE lower(email) = lower(?)
                """,
                (email,),
            ).fetchone()
            if not user or not user["active"]:
                return None
            if not verify_password(password, user["password_hash"]):
                return None
            return {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"],
            }

    def create_session(self, user_id: int) -> tuple[str, str]:
        session_token, csrf_token, expires_at = new_session_values()
        with transaction(self.db_path) as connection:
            connection.execute(
                """
                INSERT INTO sessions (user_id, session_token, csrf_token, expires_at, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, session_token, csrf_token, expires_at, iso_now()),
            )
        return session_token, csrf_token

    def delete_session(self, session_token: str) -> None:
        with transaction(self.db_path) as connection:
            connection.execute("DELETE FROM sessions WHERE session_token = ?", (session_token,))

    def get_user_for_session(self, session_token: str | None) -> dict[str, Any] | None:
        if not session_token:
            return None
        with transaction(self.db_path) as connection:
            connection.execute("DELETE FROM sessions WHERE expires_at < ?", (iso_now(),))
            row = connection.execute(
                """
                SELECT users.id, users.name, users.email, users.role, sessions.csrf_token
                FROM sessions
                JOIN users ON users.id = sessions.user_id
                WHERE sessions.session_token = ? AND users.active = 1
                """,
                (session_token,),
            ).fetchone()
            return _dict(row)

    def get_nav_counts(self) -> dict[str, int]:
        with connect(self.db_path) as connection:
            today = _today_iso()
            unreviewed = connection.execute(
                "SELECT COUNT(*) AS count FROM candidates WHERE review_status = 'Unreviewed'"
            ).fetchone()["count"]
            overdue = connection.execute(
                """
                SELECT COUNT(*) AS count
                FROM tickets
                WHERE status IN (?, ?, ?, ?, ?, ?)
                  AND due_date IS NOT NULL
                  AND due_date < ?
                """,
                (*OPEN_TICKET_STATUSES, today),
            ).fetchone()["count"]
            active_borrower_updates = connection.execute(
                """
                SELECT COUNT(*) AS count
                FROM borrower_updates
                WHERE status NOT IN ('Done', 'Archived')
                """
            ).fetchone()["count"]
        return {
            "unreviewed_candidates": unreviewed,
            "overdue_tickets": overdue,
            "active_borrower_updates": active_borrower_updates,
        }

    def get_reference_data(self) -> dict[str, Any]:
        with connect(self.db_path) as connection:
            users = _dicts(
                connection.execute(
                    "SELECT id, name, role FROM users WHERE active = 1 ORDER BY name"
                ).fetchall()
            )
            customers = _dicts(
                connection.execute(
                    "SELECT id, name FROM customers WHERE archived_at IS NULL ORDER BY name"
                ).fetchall()
            )
            borrowers = _dicts(
                connection.execute(
                    """
                    SELECT borrowers.id, borrowers.name, borrowers.customer_id, customers.name AS customer_name
                    FROM borrowers
                    JOIN customers ON customers.id = borrowers.customer_id
                    WHERE borrowers.active = 1
                    ORDER BY customers.name, borrowers.name
                    """
                ).fetchall()
            )
            contacts = _dicts(
                connection.execute(
                    """
                    SELECT contacts.id, contacts.name, contacts.customer_id, customers.name AS customer_name
                    FROM contacts
                    JOIN customers ON customers.id = contacts.customer_id
                    WHERE contacts.active = 1
                    ORDER BY customers.name, contacts.name
                    """
                ).fetchall()
            )
        return {
            "users": users,
            "customers": customers,
            "borrowers": borrowers,
            "contacts": contacts,
            "categories": constants.CATEGORIES,
            "statuses": constants.STATUSES,
            "priorities": constants.PRIORITIES,
            "lifecycle_stages": constants.LIFECYCLE_STAGES,
            "health_options": constants.HEALTH_OPTIONS,
            "waiting_on_types": constants.WAITING_ON_TYPES,
            "borrower_update_statuses": constants.BORROWER_UPDATE_STATUSES,
            "borrower_update_types": constants.BORROWER_UPDATE_TYPES,
            "borrower_update_impacts": constants.BORROWER_UPDATE_IMPACTS,
            "borrower_onboarding_statuses": constants.BORROWER_ONBOARDING_STATUSES,
            "borrower_data_statuses": constants.BORROWER_DATA_STATUSES,
            "borrower_reporting_modes": constants.BORROWER_REPORTING_MODES,
            "dismissal_reasons": constants.DISMISSAL_REASONS,
            "confidence_levels": constants.CONFIDENCE_LEVELS,
            "mainstreet_scope": self.get_mainstreet_scope(),
        }

    def get_borrower_onboarding_dashboard(self, filters: dict[str, str]) -> dict[str, Any]:
        with connect(self.db_path) as connection:
            clauses = [
                "borrowers.active = 1",
                "customers.archived_at IS NULL",
                "borrowers.onboarding_source_url IS NOT NULL",
            ]
            params: list[Any] = []
            status = filters.get("status", "").strip()
            owner = filters.get("owner", "").strip()

            if status:
                clauses.append("borrowers.onboarding_status = ?")
                params.append(status)
            has_owner_filter, owner_filter_id = _filter_id(owner)
            if has_owner_filter and owner_filter_id is None:
                clauses.append("1 = 0")
            elif owner_filter_id is not None:
                clauses.append("borrowers.onboarding_owner_user_id = ?")
                params.append(owner_filter_id)

            borrowers = _dicts(
                connection.execute(
                    f"""
                    SELECT
                        borrowers.id,
                        borrowers.customer_id,
                        borrowers.name,
                        borrowers.external_reference_url,
                        borrowers.onboarding_status,
                        borrowers.onboarding_owner_user_id,
                        borrowers.onboarding_target_date,
                        borrowers.onboarding_next_step,
                        borrowers.onboarding_source_url,
                        borrowers.onboarding_publishing,
                        borrowers.onboarding_attestation,
                        borrowers.onboarding_loan_start,
                        borrowers.onboarding_latest_email_date,
                        borrowers.onboarding_latest_email_excerpt,
                        borrowers.onboarding_email_context,
                        borrowers.onboarding_meeting_status,
                        borrowers.onboarding_bank_contacts,
                        borrowers.onboarding_borrower_contacts,
                        borrowers.customer_success_reporting_mode,
                        borrowers.customer_success_next_submission,
                        borrowers.customer_success_next_submission_date,
                        borrowers.customer_success_accounting_system,
                        borrowers.customer_success_commentary,
                        customers.name AS customer_name,
                        users.name AS owner_name,
                        COUNT(DISTINCT CASE
                            WHEN tickets.status IN ('New', 'Internal action required', 'In progress',
                                'Waiting on customer', 'Waiting on product or engineering', 'Blocked')
                            THEN tickets.id END) AS open_issue_count,
                        COUNT(DISTINCT CASE
                            WHEN borrower_updates.status NOT IN ('Done', 'Archived')
                            THEN borrower_updates.id END) AS active_update_count
                    FROM borrowers
                    JOIN customers ON customers.id = borrowers.customer_id
                    LEFT JOIN users ON users.id = borrowers.onboarding_owner_user_id
                    LEFT JOIN tickets ON tickets.borrower_id = borrowers.id
                    LEFT JOIN borrower_updates ON borrower_updates.borrower_id = borrowers.id
                    WHERE {' AND '.join(clauses)}
                    GROUP BY borrowers.id
                    ORDER BY
                        CASE borrowers.onboarding_status
                            WHEN 'Blocked' THEN 0
                            WHEN 'In progress' THEN 1
                            WHEN 'Data collection' THEN 2
                            WHEN 'Configuration' THEN 3
                            WHEN 'Validation' THEN 4
                            WHEN 'Training' THEN 5
                            WHEN 'Ready for go-live' THEN 6
                            WHEN 'Not started' THEN 7
                            WHEN 'Discovery' THEN 8
                            WHEN 'Paused' THEN 9
                            WHEN 'Live' THEN 10
                            ELSE 11
                        END,
                        COALESCE(borrowers.onboarding_target_date, '9999-12-31'),
                        borrowers.name
                    """,
                    params,
                ).fetchall()
            )
            all_rows = connection.execute(
                """
                SELECT onboarding_status, COUNT(*) AS count
                FROM borrowers
                JOIN customers ON customers.id = borrowers.customer_id
                WHERE borrowers.active = 1 AND customers.archived_at IS NULL
                    AND borrowers.onboarding_source_url IS NOT NULL
                GROUP BY onboarding_status
                """
            ).fetchall()

            item_rows = connection.execute(
                """
                SELECT id, borrower_id, category, item_name, status_detail, data_status, note,
                       source_status_detail, user_edited, sort_order
                FROM borrower_onboarding_items
                ORDER BY borrower_id, sort_order
                """
            ).fetchall()

        items_by_borrower: dict[int, list[dict[str, Any]]] = {}
        for item in item_rows:
            items_by_borrower.setdefault(item["borrower_id"], []).append(_dict(item))
        for borrower in borrowers:
            items = items_by_borrower.get(borrower["id"], [])
            borrower["checklist_items"] = items
            document_items = [item for item in items if item["category"] != "Configuration Steps"]
            config_items = [item for item in items if item["category"] == "Configuration Steps"]
            borrower["configuration_items"] = config_items
            borrower["configuration_complete_count"] = sum(item["data_status"] == "Yes" for item in config_items)
            borrower["configuration_total"] = len(config_items)
            borrower["received_count"] = sum(item["data_status"] == "Yes" for item in document_items)
            borrower["not_applicable_count"] = sum(item["data_status"] == "Not needed" for item in document_items)
            borrower["applicable_count"] = len(document_items) - borrower["not_applicable_count"]
            borrower["completion_percent"] = (
                round((borrower["received_count"] / borrower["applicable_count"]) * 100)
                if borrower["applicable_count"] else None
            )

        counts = {row["onboarding_status"]: row["count"] for row in all_rows}
        total = sum(counts.values())
        completed = counts.get("Live", 0)
        blocked = counts.get("Blocked", 0)
        in_motion = sum(
            counts.get(item, 0)
            for item in ("In progress", "Discovery", "Data collection", "Configuration", "Validation", "Training", "Ready for go-live")
        )
        received_items = sum(borrower["received_count"] for borrower in borrowers)
        applicable_items = sum(borrower["applicable_count"] for borrower in borrowers)
        borrowers_with_data = sum(
            any(
                item["category"] != "Configuration Steps" and item["source_status_detail"]
                for item in borrower["checklist_items"]
            )
            for borrower in borrowers
        )
        return {
            "borrowers": borrowers,
            "metrics": {
                "total": total,
                "in_motion": in_motion,
                "ready": counts.get("Ready for go-live", 0),
                "live": completed,
                "blocked": blocked,
                "progress_percent": round((completed / total) * 100) if total else 0,
                "borrowers_with_data": borrowers_with_data,
                "received_items": received_items,
                "applicable_items": applicable_items,
                "document_progress_percent": round((received_items / applicable_items) * 100) if applicable_items else 0,
            },
            "status_counts": counts,
        }

    def get_borrower_onboarding_detail(self, borrower_id: int) -> dict[str, Any]:
        dashboard = self.get_borrower_onboarding_dashboard({})
        for borrower in dashboard["borrowers"]:
            if borrower["id"] == borrower_id:
                return borrower
        raise NotFoundError("Borrower onboarding record not found.")

    def update_borrower_onboarding(
        self,
        borrower_id: int,
        *,
        status: str,
        owner_user_id: int | None,
        target_date: str | None,
        next_step: str,
        actor_user_id: int,
        reporting_mode: str = "",
        next_submission: str = "",
        next_submission_date: str | None = None,
        accounting_system: str = "",
        commentary: str = "",
    ) -> None:
        if status not in constants.BORROWER_ONBOARDING_STATUSES:
            raise ValueError("Choose a valid onboarding status.")
        if reporting_mode and reporting_mode not in constants.BORROWER_REPORTING_MODES:
            raise ValueError("Choose a valid reporting mode.")
        with transaction(self.db_path) as connection:
            before_row = connection.execute("SELECT * FROM borrowers WHERE id = ?", (borrower_id,)).fetchone()
            if before_row is None:
                raise NotFoundError("Borrower not found.")
            if owner_user_id is not None:
                owner = connection.execute(
                    "SELECT id FROM users WHERE id = ? AND active = 1", (owner_user_id,)
                ).fetchone()
                if owner is None:
                    raise ValueError("Choose a valid onboarding owner.")
            now = iso_now()
            connection.execute(
                """
                UPDATE borrowers
                SET onboarding_status = ?, onboarding_owner_user_id = ?,
                    onboarding_target_date = ?, onboarding_next_step = ?,
                    customer_success_reporting_mode = ?, customer_success_next_submission = ?,
                    customer_success_next_submission_date = ?, customer_success_accounting_system = ?,
                    customer_success_commentary = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, owner_user_id, target_date, next_step, reporting_mode, next_submission,
                 next_submission_date, accounting_system, commentary, now, borrower_id),
            )
            after = _dict(connection.execute("SELECT * FROM borrowers WHERE id = ?", (borrower_id,)).fetchone())
            _audit(connection, actor_user_id, "borrower", borrower_id, "onboarding-update", _dict(before_row), after)

    def update_borrower_email_context(
        self,
        borrower_id: int,
        *,
        email_context: str,
        actor_user_id: int,
    ) -> None:
        with transaction(self.db_path) as connection:
            before_row = connection.execute("SELECT * FROM borrowers WHERE id = ?", (borrower_id,)).fetchone()
            if before_row is None:
                raise NotFoundError("Borrower not found.")
            connection.execute(
                "UPDATE borrowers SET onboarding_email_context = ?, updated_at = ? WHERE id = ?",
                (email_context.strip(), iso_now(), borrower_id),
            )
            after = _dict(connection.execute("SELECT * FROM borrowers WHERE id = ?", (borrower_id,)).fetchone())
            _audit(connection, actor_user_id, "borrower", borrower_id, "onboarding-email-context-update", _dict(before_row), after)

    def update_borrower_onboarding_items(
        self,
        borrower_id: int,
        *,
        updates: dict[int, dict[str, str]],
        actor_user_id: int,
    ) -> None:
        allowed_statuses = {"", *constants.BORROWER_DATA_STATUSES}
        with transaction(self.db_path) as connection:
            borrower = connection.execute("SELECT id FROM borrowers WHERE id = ?", (borrower_id,)).fetchone()
            if borrower is None:
                raise NotFoundError("Borrower not found.")
            rows = connection.execute(
                "SELECT * FROM borrower_onboarding_items WHERE borrower_id = ?",
                (borrower_id,),
            ).fetchall()
            rows_by_id = {row["id"]: row for row in rows}
            if set(updates) - set(rows_by_id):
                raise ValueError("One or more checklist items are invalid.")
            now = iso_now()
            for item_id, values in updates.items():
                status = values.get("status", "").strip()
                note = values.get("note", "").strip()
                if status not in allowed_statuses:
                    raise ValueError("Choose a valid data-received status.")
                before = rows_by_id[item_id]
                connection.execute(
                    """
                    UPDATE borrower_onboarding_items
                    SET data_status = ?, note = ?, user_edited = 1, updated_at = ?
                    WHERE id = ? AND borrower_id = ?
                    """,
                    (status, note, now, item_id, borrower_id),
                )
                after = _dict(connection.execute(
                    "SELECT * FROM borrower_onboarding_items WHERE id = ?", (item_id,)
                ).fetchone())
                _audit(
                    connection,
                    actor_user_id,
                    "borrower_onboarding_item",
                    item_id,
                    "checklist-update",
                    _dict(before),
                    after,
                )

    def list_customers(self, owner_id: str = "", health: str = "") -> list[dict[str, Any]]:
        with connect(self.db_path) as connection:
            clauses = ["1 = 1"]
            params: list[Any] = [_today_iso()]
            has_owner_filter, owner_filter_id = _filter_id(owner_id)
            if has_owner_filter and owner_filter_id is None:
                clauses.append("1 = 0")
            elif owner_filter_id is not None:
                clauses.append("customers.account_owner_user_id = ?")
                params.append(owner_filter_id)
            if health:
                clauses.append("customers.health = ?")
                params.append(health)
            query = f"""
                SELECT
                    customers.*,
                    users.name AS owner_name,
                    COALESCE(ticket_summary.open_tickets, 0) AS open_tickets,
                    COALESCE(ticket_summary.overdue_tickets, 0) AS overdue_tickets,
                    COALESCE(ticket_summary.blockers, 0) AS blockers
                FROM customers
                JOIN users ON users.id = customers.account_owner_user_id
                LEFT JOIN (
                    SELECT
                        customer_id,
                        SUM(CASE WHEN status IN ('New', 'Internal action required', 'In progress', 'Waiting on customer', 'Waiting on product or engineering', 'Blocked') THEN 1 ELSE 0 END) AS open_tickets,
                        SUM(CASE WHEN status IN ('New', 'Internal action required', 'In progress', 'Waiting on customer', 'Waiting on product or engineering', 'Blocked') AND due_date IS NOT NULL AND due_date < ? THEN 1 ELSE 0 END) AS overdue_tickets,
                        SUM(CASE WHEN status IN ('Blocked', 'Waiting on product or engineering') THEN 1 ELSE 0 END) AS blockers
                    FROM tickets
                    GROUP BY customer_id
                ) AS ticket_summary ON ticket_summary.customer_id = customers.id
                WHERE {' AND '.join(clauses)}
                ORDER BY
                    CASE customers.health WHEN 'Red' THEN 0 WHEN 'Yellow' THEN 1 WHEN 'Green' THEN 2 ELSE 3 END,
                    customers.name
            """
            return _dicts(connection.execute(query, params).fetchall())

    def get_customer_detail(self, customer_id: int) -> dict[str, Any]:
        with connect(self.db_path) as connection:
            customer = connection.execute(
                """
                SELECT customers.*, users.name AS owner_name
                FROM customers
                JOIN users ON users.id = customers.account_owner_user_id
                WHERE customers.id = ?
                """,
                (customer_id,),
            ).fetchone()
            if not customer:
                raise NotFoundError("Customer not found.")

            borrowers = _dicts(
                connection.execute(
                    """
                    SELECT id, name, external_reference_url, active
                    FROM borrowers
                    WHERE customer_id = ?
                    ORDER BY active DESC, name
                    """,
                    (customer_id,),
                ).fetchall()
            )
            contacts = _dicts(
                connection.execute(
                    """
                    SELECT id, name, email, role_or_title, approved_for_gmail_ingestion, active
                    FROM contacts
                    WHERE customer_id = ?
                    ORDER BY active DESC, name
                    """,
                    (customer_id,),
                ).fetchall()
            )
            tickets = _dicts(
                connection.execute(
                    """
                    SELECT tickets.*, users.name AS owner_name, borrowers.name AS borrower_name
                    FROM tickets
                    JOIN users ON users.id = tickets.owner_user_id
                    LEFT JOIN borrowers ON borrowers.id = tickets.borrower_id
                    WHERE tickets.customer_id = ?
                    ORDER BY
                        CASE tickets.status
                            WHEN 'Blocked' THEN 0
                            WHEN 'Waiting on customer' THEN 1
                            WHEN 'Internal action required' THEN 2
                            WHEN 'In progress' THEN 3
                            ELSE 4
                        END,
                        COALESCE(tickets.due_date, '9999-12-31'),
                        tickets.updated_at DESC
                    """,
                    (customer_id,),
                ).fetchall()
            )
            _attach_issue_keys(tickets)
            follow_ups = _dicts(
                connection.execute(
                    """
                    SELECT
                        tickets.id,
                        tickets.title,
                        tickets.status,
                        tickets.next_follow_up_date,
                        tickets.last_request_at,
                        customers.name AS customer_name
                    FROM tickets
                    JOIN customers ON customers.id = tickets.customer_id
                    WHERE tickets.customer_id = ?
                      AND tickets.status IN ('Waiting on customer', 'Blocked', 'Waiting on product or engineering', 'New', 'Internal action required', 'In progress')
                      AND tickets.waiting_on_type != 'none'
                    ORDER BY COALESCE(tickets.next_follow_up_date, '9999-12-31'), tickets.title
                    """,
                    (customer_id,),
                ).fetchall()
            )
            _attach_issue_keys(follow_ups)
            borrower_updates = _dicts(
                connection.execute(
                    """
                    SELECT
                        borrower_updates.*,
                        borrowers.name AS borrower_name,
                        users.name AS owner_name
                    FROM borrower_updates
                    JOIN users ON users.id = borrower_updates.owner_user_id
                    LEFT JOIN borrowers ON borrowers.id = borrower_updates.borrower_id
                    WHERE borrower_updates.customer_id = ?
                    ORDER BY
                        CASE borrower_updates.status
                            WHEN 'In progress' THEN 0
                            WHEN 'Waiting on bank' THEN 1
                            WHEN 'Waiting on borrower' THEN 2
                            WHEN 'Queued' THEN 3
                            WHEN 'Proposed' THEN 4
                            WHEN 'Done' THEN 5
                            ELSE 6
                        END,
                        COALESCE(borrower_updates.target_date, '9999-12-31'),
                        borrower_updates.updated_at DESC
                    LIMIT 8
                    """,
                    (customer_id,),
                ).fetchall()
            )
            recent_activity = _dicts(
                connection.execute(
                    """
                    SELECT
                        source_messages.id,
                        source_messages.subject_or_channel,
                        source_messages.message_timestamp,
                        source_messages.excerpt,
                        source_messages.source_permalink,
                        source_messages.processing_status,
                        candidates.id AS candidate_id,
                        candidates.review_status
                    FROM source_messages
                    LEFT JOIN candidates ON candidates.primary_source_message_id = source_messages.id
                    WHERE source_messages.customer_id = ?
                    ORDER BY source_messages.message_timestamp DESC
                    LIMIT 6
                    """,
                    (customer_id,),
                ).fetchall()
            )
            monitored_sources = _dicts(
                connection.execute(
                    """
                    SELECT source_type, display_name, enabled, last_successful_sync_at, initial_lookback_days
                    FROM monitored_sources
                    WHERE customer_id = ?
                    ORDER BY display_name
                    """,
                    (customer_id,),
                ).fetchall()
            )
            return {
                "customer": _dict(customer),
                "borrowers": borrowers,
                "contacts": contacts,
                "tickets": tickets,
                "follow_ups": follow_ups,
                "borrower_updates": borrower_updates,
                "recent_activity": recent_activity,
                "monitored_sources": monitored_sources,
            }

    def save_customer(self, customer_id: int | None, data: CustomerInput, actor_user_id: int) -> int:
        with transaction(self.db_path) as connection:
            now = iso_now()
            if customer_id is None:
                cursor = connection.execute(
                    """
                    INSERT INTO customers (
                        name, account_owner_user_id, lifecycle_stage, health, health_note,
                        success_objectives, risks, next_meeting_at, target_go_live_date,
                        renewal_date, last_meaningful_touch_at, archived_at, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        data.name,
                        data.account_owner_user_id,
                        data.lifecycle_stage,
                        data.health,
                        data.health_note,
                        data.success_objectives,
                        data.risks,
                        data.next_meeting_at,
                        data.target_go_live_date,
                        data.renewal_date,
                        data.last_meaningful_touch_at,
                        now if data.archived else None,
                        now,
                        now,
                    ),
                )
                new_id = int(cursor.lastrowid)
                after = _dict(
                    connection.execute("SELECT * FROM customers WHERE id = ?", (new_id,)).fetchone()
                )
                _audit(connection, actor_user_id, "customer", new_id, "create", None, after)
                return new_id

            before = _dict(
                connection.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
            )
            if before is None:
                raise NotFoundError("Customer not found.")

            archived_at = before["archived_at"]
            if data.archived and not archived_at:
                archived_at = now
            if not data.archived:
                archived_at = None

            connection.execute(
                """
                UPDATE customers
                SET
                    name = ?,
                    account_owner_user_id = ?,
                    lifecycle_stage = ?,
                    health = ?,
                    health_note = ?,
                    success_objectives = ?,
                    risks = ?,
                    next_meeting_at = ?,
                    target_go_live_date = ?,
                    renewal_date = ?,
                    last_meaningful_touch_at = ?,
                    archived_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    data.name,
                    data.account_owner_user_id,
                    data.lifecycle_stage,
                    data.health,
                    data.health_note,
                    data.success_objectives,
                    data.risks,
                    data.next_meeting_at,
                    data.target_go_live_date,
                    data.renewal_date,
                    data.last_meaningful_touch_at,
                    archived_at,
                    now,
                    customer_id,
                ),
            )
            after = _dict(connection.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone())
            _audit(connection, actor_user_id, "customer", customer_id, "update", before, after)
            return customer_id

    def add_contact(self, customer_id: int, data: ContactInput, actor_user_id: int) -> int:
        with transaction(self.db_path) as connection:
            now = iso_now()
            cursor = connection.execute(
                """
                INSERT INTO contacts (
                    customer_id, name, email, role_or_title, approved_for_gmail_ingestion,
                    active, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    customer_id,
                    data.name,
                    data.email,
                    data.role_or_title,
                    int(data.approved_for_gmail_ingestion),
                    int(data.active),
                    now,
                    now,
                ),
            )
            contact_id = int(cursor.lastrowid)
            after = _dict(connection.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone())
            _audit(connection, actor_user_id, "contact", contact_id, "create", None, after)
            return contact_id

    def add_borrower(self, customer_id: int, data: BorrowerInput, actor_user_id: int) -> int:
        with transaction(self.db_path) as connection:
            now = iso_now()
            cursor = connection.execute(
                """
                INSERT INTO borrowers (customer_id, name, external_reference_url, active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (customer_id, data.name, data.external_reference_url, int(data.active), now, now),
            )
            borrower_id = int(cursor.lastrowid)
            after = _dict(connection.execute("SELECT * FROM borrowers WHERE id = ?", (borrower_id,)).fetchone())
            _audit(connection, actor_user_id, "borrower", borrower_id, "create", None, after)
            return borrower_id

    def update_borrower(self, customer_id: int, borrower_id: int, data: BorrowerInput, actor_user_id: int) -> None:
        with transaction(self.db_path) as connection:
            row = connection.execute(
                "SELECT * FROM borrowers WHERE id = ? AND customer_id = ?",
                (borrower_id, customer_id),
            ).fetchone()
            if row is None:
                raise NotFoundError("Borrower not found.")
            before = _dict(row)
            now = iso_now()
            connection.execute(
                """
                UPDATE borrowers
                SET name = ?, external_reference_url = ?, active = ?, updated_at = ?
                WHERE id = ? AND customer_id = ?
                """,
                (data.name, data.external_reference_url, int(data.active), now, borrower_id, customer_id),
            )
            after = _dict(connection.execute("SELECT * FROM borrowers WHERE id = ?", (borrower_id,)).fetchone())
            _audit(connection, actor_user_id, "borrower", borrower_id, "update", before, after)

    def delete_borrower(self, customer_id: int, borrower_id: int, actor_user_id: int) -> None:
        with transaction(self.db_path) as connection:
            row = connection.execute(
                "SELECT * FROM borrowers WHERE id = ? AND customer_id = ?",
                (borrower_id, customer_id),
            ).fetchone()
            if row is None:
                raise NotFoundError("Borrower not found.")
            before = _dict(row)
            now = iso_now()
            connection.execute("UPDATE tickets SET borrower_id = NULL, updated_at = ? WHERE borrower_id = ?", (now, borrower_id))
            connection.execute(
                "UPDATE candidates SET proposed_borrower_id = NULL, updated_at = ? WHERE proposed_borrower_id = ?",
                (now, borrower_id),
            )
            connection.execute("DELETE FROM borrowers WHERE id = ? AND customer_id = ?", (borrower_id, customer_id))
            _audit(connection, actor_user_id, "borrower", borrower_id, "delete", before, None)

    def list_borrower_updates(self, filters: dict[str, str]) -> list[dict[str, Any]]:
        with connect(self.db_path) as connection:
            clauses = ["1 = 1"]
            params: list[Any] = []
            has_customer_filter, customer_filter_id = _filter_id(filters.get("customer"))
            if has_customer_filter and customer_filter_id is None:
                clauses.append("1 = 0")
            elif customer_filter_id is not None:
                clauses.append("borrower_updates.customer_id = ?")
                params.append(customer_filter_id)

            has_borrower_filter, borrower_filter_id = _filter_id(filters.get("borrower"))
            if has_borrower_filter and borrower_filter_id is None:
                clauses.append("1 = 0")
            elif borrower_filter_id is not None:
                clauses.append("borrower_updates.borrower_id = ?")
                params.append(borrower_filter_id)

            has_owner_filter, owner_filter_id = _filter_id(filters.get("owner"))
            if has_owner_filter and owner_filter_id is None:
                clauses.append("1 = 0")
            elif owner_filter_id is not None:
                clauses.append("borrower_updates.owner_user_id = ?")
                params.append(owner_filter_id)

            if filters.get("status"):
                clauses.append("borrower_updates.status = ?")
                params.append(filters["status"])
            if filters.get("impact"):
                clauses.append("borrower_updates.impact = ?")
                params.append(filters["impact"])
            if filters.get("update_type"):
                clauses.append("borrower_updates.update_type = ?")
                params.append(filters["update_type"])

            query = f"""
                SELECT
                    borrower_updates.*,
                    customers.name AS customer_name,
                    borrowers.name AS borrower_name,
                    users.name AS owner_name
                FROM borrower_updates
                JOIN customers ON customers.id = borrower_updates.customer_id
                JOIN users ON users.id = borrower_updates.owner_user_id
                LEFT JOIN borrowers ON borrowers.id = borrower_updates.borrower_id
                WHERE {' AND '.join(clauses)}
                ORDER BY
                    CASE borrower_updates.status
                        WHEN 'In progress' THEN 0
                        WHEN 'Waiting on bank' THEN 1
                        WHEN 'Waiting on borrower' THEN 2
                        WHEN 'Queued' THEN 3
                        WHEN 'Proposed' THEN 4
                        WHEN 'Done' THEN 5
                        ELSE 6
                    END,
                    CASE borrower_updates.impact WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END,
                    COALESCE(borrower_updates.target_date, '9999-12-31'),
                    borrower_updates.updated_at DESC
            """
            return _dicts(connection.execute(query, params).fetchall())

    def get_borrower_update_detail(self, update_id: int) -> dict[str, Any]:
        with connect(self.db_path) as connection:
            row = connection.execute(
                """
                SELECT
                    borrower_updates.*,
                    customers.name AS customer_name,
                    borrowers.name AS borrower_name,
                    users.name AS owner_name
                FROM borrower_updates
                JOIN customers ON customers.id = borrower_updates.customer_id
                JOIN users ON users.id = borrower_updates.owner_user_id
                LEFT JOIN borrowers ON borrowers.id = borrower_updates.borrower_id
                WHERE borrower_updates.id = ?
                """,
                (update_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError("Borrower update not found.")
            return _dict(row)

    def save_borrower_update(self, update_id: int | None, data: BorrowerUpdateInput, actor_user_id: int) -> int:
        with transaction(self.db_path) as connection:
            now = iso_now()
            before = None
            created_by_user_id = actor_user_id
            if update_id is not None:
                before_row = connection.execute("SELECT * FROM borrower_updates WHERE id = ?", (update_id,)).fetchone()
                if before_row is None:
                    raise NotFoundError("Borrower update not found.")
                before = _dict(before_row)
                created_by_user_id = before["created_by_user_id"]

            completed_at = data.completed_at
            if data.status == "Done" and completed_at is None:
                completed_at = _today_iso()
            if data.status not in {"Done", "Archived"}:
                completed_at = None

            values = (
                data.customer_id,
                data.borrower_id,
                data.title,
                data.update_type,
                data.status,
                data.impact,
                data.owner_user_id,
                data.requested_by,
                data.source_reference,
                data.target_date,
                completed_at,
                data.summary,
                data.next_step,
                created_by_user_id,
                now,
            )

            if update_id is None:
                cursor = connection.execute(
                    """
                    INSERT INTO borrower_updates (
                        customer_id, borrower_id, title, update_type, status, impact,
                        owner_user_id, requested_by, source_reference, target_date,
                        completed_at, summary, next_step, created_by_user_id, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*values, now),
                )
                update_id = int(cursor.lastrowid)
                after = _dict(connection.execute("SELECT * FROM borrower_updates WHERE id = ?", (update_id,)).fetchone())
                _audit(connection, actor_user_id, "borrower_update", update_id, "create", None, after)
                return update_id

            connection.execute(
                """
                UPDATE borrower_updates
                SET
                    customer_id = ?,
                    borrower_id = ?,
                    title = ?,
                    update_type = ?,
                    status = ?,
                    impact = ?,
                    owner_user_id = ?,
                    requested_by = ?,
                    source_reference = ?,
                    target_date = ?,
                    completed_at = ?,
                    summary = ?,
                    next_step = ?,
                    created_by_user_id = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (*values, update_id),
            )
            after = _dict(connection.execute("SELECT * FROM borrower_updates WHERE id = ?", (update_id,)).fetchone())
            _audit(connection, actor_user_id, "borrower_update", update_id, "update", before, after)
            return update_id

    def list_candidates(self, filters: dict[str, str]) -> dict[str, Any]:
        with connect(self.db_path) as connection:
            clauses = ["1 = 1"]
            params: list[Any] = []
            selected_id = int(filters["selected"]) if filters.get("selected", "").isdigit() else None
            customer = filters.get("customer", "").strip()
            source_type = filters.get("source_type", "").strip()
            confidence = filters.get("confidence", "").strip()
            category = filters.get("category", "").strip()
            review_status = filters.get("review_status", "Unreviewed").strip()
            age = filters.get("age", "").strip()

            has_customer_filter, customer_filter_id = _filter_id(customer)
            if has_customer_filter and customer_filter_id is None:
                clauses.append("1 = 0")
            elif customer_filter_id is not None:
                clauses.append("COALESCE(candidates.proposed_customer_id, source_messages.customer_id) = ?")
                params.append(customer_filter_id)
            if source_type:
                clauses.append("source_messages.source_type = ?")
                params.append(source_type)
            if confidence:
                clauses.append("candidates.confidence = ?")
                params.append(confidence)
            if category:
                clauses.append("candidates.proposed_category = ?")
                params.append(category)
            if review_status and review_status != "All":
                clauses.append("candidates.review_status = ?")
                params.append(review_status)
            if age == "3+":
                clauses.append("substr(candidates.created_at, 1, 10) <= ?")
                params.append((_today() - timedelta(days=3)).isoformat())
            if age == "7+":
                clauses.append("substr(candidates.created_at, 1, 10) <= ?")
                params.append((_today() - timedelta(days=7)).isoformat())

            query = f"""
                SELECT
                    candidates.*,
                    source_messages.source_type,
                    source_messages.subject_or_channel,
                    source_messages.message_timestamp,
                    source_messages.source_permalink,
                    source_messages.excerpt,
                    source_messages.author_name,
                    source_messages.author_identifier,
                    customers.name AS customer_name,
                    borrowers.name AS borrower_name,
                    users.name AS owner_name,
                    duplicate_tickets.title AS duplicate_ticket_title
                FROM candidates
                JOIN source_messages ON source_messages.id = candidates.primary_source_message_id
                LEFT JOIN customers ON customers.id = COALESCE(candidates.proposed_customer_id, source_messages.customer_id)
                LEFT JOIN borrowers ON borrowers.id = candidates.proposed_borrower_id
                LEFT JOIN users ON users.id = candidates.proposed_owner_user_id
                LEFT JOIN tickets AS duplicate_tickets ON duplicate_tickets.id = candidates.duplicate_ticket_id
                WHERE {' AND '.join(clauses)}
                ORDER BY
                    CASE candidates.review_status WHEN 'Unreviewed' THEN 0 ELSE 1 END,
                    CASE candidates.confidence WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END,
                    source_messages.message_timestamp DESC,
                    candidates.id DESC
            """
            candidates = _dicts(connection.execute(query, params).fetchall())

            if not candidates:
                return {"candidates": [], "selected_candidate": None, "open_tickets": [], "mainstreet_scope": self.get_mainstreet_scope()}

            if selected_id is None or selected_id not in {candidate["id"] for candidate in candidates}:
                selected_id = candidates[0]["id"]

            for candidate in candidates:
                candidate["review_prompt"] = "Should this conversation become a Jira-style CS issue?"

            selected_candidate = next(candidate for candidate in candidates if candidate["id"] == selected_id)
            open_tickets = _dicts(
                connection.execute(
                    """
                    SELECT tickets.id, tickets.title, customers.name AS customer_name
                    FROM tickets
                    JOIN customers ON customers.id = tickets.customer_id
                    WHERE tickets.status IN ('New', 'Internal action required', 'In progress', 'Waiting on customer', 'Waiting on product or engineering', 'Blocked')
                    ORDER BY customers.name, tickets.title
                    """
                ).fetchall()
            )
            _attach_issue_keys(open_tickets)
            return {
                "candidates": candidates,
                "selected_candidate": selected_candidate,
                "open_tickets": open_tickets,
                "mainstreet_scope": self.get_mainstreet_scope(),
            }

    def get_ticket_detail(self, ticket_id: int) -> dict[str, Any]:
        with connect(self.db_path) as connection:
            ticket = connection.execute(
                """
                SELECT
                    tickets.*,
                    customers.name AS customer_name,
                    borrowers.name AS borrower_name,
                    owner.name AS owner_name,
                    contacts.name AS waiting_on_contact_name
                FROM tickets
                JOIN customers ON customers.id = tickets.customer_id
                JOIN users AS owner ON owner.id = tickets.owner_user_id
                LEFT JOIN borrowers ON borrowers.id = tickets.borrower_id
                LEFT JOIN contacts ON contacts.id = tickets.waiting_on_contact_id
                WHERE tickets.id = ?
                """,
                (ticket_id,),
            ).fetchone()
            if not ticket:
                raise NotFoundError("Ticket not found.")

            notes = _dicts(
                connection.execute(
                    """
                    SELECT ticket_notes.*, users.name AS author_name
                    FROM ticket_notes
                    JOIN users ON users.id = ticket_notes.author_user_id
                    WHERE ticket_id = ?
                    ORDER BY ticket_notes.created_at DESC
                    """,
                    (ticket_id,),
                ).fetchall()
            )
            sources = _dicts(
                connection.execute(
                    """
                    SELECT
                        ticket_source_links.id,
                        ticket_source_links.created_at,
                        source_messages.subject_or_channel,
                        source_messages.source_type,
                        source_messages.message_timestamp,
                        source_messages.source_permalink,
                        source_messages.excerpt,
                        candidates.id AS candidate_id,
                        candidates.review_status
                    FROM ticket_source_links
                    JOIN source_messages ON source_messages.id = ticket_source_links.source_message_id
                    LEFT JOIN candidates ON candidates.id = ticket_source_links.candidate_id
                    WHERE ticket_source_links.ticket_id = ?
                    ORDER BY source_messages.message_timestamp DESC
                    """,
                    (ticket_id,),
                ).fetchall()
            )
            ticket_dict = _dict(ticket)
            ticket_dict["issue_key"] = _issue_key(ticket_dict["customer_name"], int(ticket_dict["id"]))
            return {"ticket": ticket_dict, "notes": notes, "sources": sources}

    def list_tickets(self, filters: dict[str, str]) -> list[dict[str, Any]]:
        with connect(self.db_path) as connection:
            clauses = ["1 = 1"]
            params: list[Any] = []
            has_customer_filter, customer_filter_id = _filter_id(filters.get("customer"))
            if has_customer_filter and customer_filter_id is None:
                clauses.append("1 = 0")
            elif customer_filter_id is not None:
                clauses.append("tickets.customer_id = ?")
                params.append(customer_filter_id)
            has_owner_filter, owner_filter_id = _filter_id(filters.get("owner"))
            if has_owner_filter and owner_filter_id is None:
                clauses.append("1 = 0")
            elif owner_filter_id is not None:
                clauses.append("tickets.owner_user_id = ?")
                params.append(owner_filter_id)
            if filters.get("status"):
                clauses.append("tickets.status = ?")
                params.append(filters["status"])
            if filters.get("priority"):
                clauses.append("tickets.priority = ?")
                params.append(filters["priority"])

            query = f"""
                SELECT
                    tickets.*,
                    customers.name AS customer_name,
                    borrowers.name AS borrower_name,
                    users.name AS owner_name
                FROM tickets
                JOIN customers ON customers.id = tickets.customer_id
                JOIN users ON users.id = tickets.owner_user_id
                LEFT JOIN borrowers ON borrowers.id = tickets.borrower_id
                WHERE {' AND '.join(clauses)}
                ORDER BY
                    CASE tickets.status
                        WHEN 'Blocked' THEN 0
                        WHEN 'Waiting on customer' THEN 1
                        WHEN 'Waiting on product or engineering' THEN 2
                        WHEN 'Internal action required' THEN 3
                        WHEN 'In progress' THEN 4
                        WHEN 'New' THEN 5
                        ELSE 6
                    END,
                    CASE tickets.priority
                        WHEN 'Critical' THEN 0
                        WHEN 'High' THEN 1
                        WHEN 'Medium' THEN 2
                        ELSE 3
                    END,
                    COALESCE(tickets.due_date, '9999-12-31'),
                    tickets.updated_at DESC
            """
            tickets = _dicts(connection.execute(query, params).fetchall())
            return _attach_issue_keys(tickets)

    def _save_ticket_with_connection(
        self,
        connection: sqlite3.Connection,
        ticket_id: int | None,
        data: TicketInput,
        actor_user_id: int,
    ) -> int:
        now = iso_now()
        before = None
        created_by_user_id = actor_user_id
        completed_at = None
        closed_at = None
        if ticket_id is not None:
            before_row = connection.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            if before_row is None:
                raise NotFoundError("Ticket not found.")
            before = _dict(before_row)
            created_by_user_id = before["created_by_user_id"]
            completed_at = before["completed_at"]
            closed_at = before["closed_at"]

        if data.status == "Completed":
            completed_at = completed_at or now
            closed_at = None
        elif data.status == "Closed without action":
            closed_at = closed_at or now
            completed_at = None
        else:
            completed_at = None
            closed_at = None

        values = (
            data.customer_id,
            data.borrower_id,
            data.title,
            data.description,
            data.category,
            data.owner_user_id,
            data.status,
            data.priority,
            data.due_date,
            data.waiting_on_type,
            data.waiting_on_contact_id,
            data.waiting_on_text,
            data.last_request_at,
            data.next_follow_up_date,
            data.next_action,
            data.resolution_note,
            completed_at,
            closed_at,
            created_by_user_id,
            now,
        )

        if ticket_id is None:
            cursor = connection.execute(
                """
                INSERT INTO tickets (
                    customer_id, borrower_id, title, description, category, owner_user_id,
                    status, priority, due_date, waiting_on_type, waiting_on_contact_id,
                    waiting_on_text, last_request_at, next_follow_up_date, next_action,
                    resolution_note, completed_at, closed_at, created_by_user_id, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*values, now),
            )
            ticket_id = int(cursor.lastrowid)
            after = _dict(connection.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone())
            _audit(connection, actor_user_id, "ticket", ticket_id, "create", None, after)
            return ticket_id

        connection.execute(
            """
            UPDATE tickets
            SET
                customer_id = ?,
                borrower_id = ?,
                title = ?,
                description = ?,
                category = ?,
                owner_user_id = ?,
                status = ?,
                priority = ?,
                due_date = ?,
                waiting_on_type = ?,
                waiting_on_contact_id = ?,
                waiting_on_text = ?,
                last_request_at = ?,
                next_follow_up_date = ?,
                next_action = ?,
                resolution_note = ?,
                completed_at = ?,
                closed_at = ?,
                created_by_user_id = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (*values, ticket_id),
        )
        after = _dict(connection.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone())
        _audit(connection, actor_user_id, "ticket", ticket_id, "update", before, after)
        return ticket_id

    def save_ticket(self, ticket_id: int | None, data: TicketInput, actor_user_id: int) -> int:
        with transaction(self.db_path) as connection:
            return self._save_ticket_with_connection(connection, ticket_id, data, actor_user_id)

    def add_ticket_note(self, ticket_id: int, body: str, actor_user_id: int) -> int:
        note_body = body.strip()
        if not note_body:
            raise ValueError("Note body is required.")
        with transaction(self.db_path) as connection:
            now = iso_now()
            cursor = connection.execute(
                """
                INSERT INTO ticket_notes (ticket_id, author_user_id, body, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (ticket_id, actor_user_id, note_body, now, now),
            )
            note_id = int(cursor.lastrowid)
            after = _dict(connection.execute("SELECT * FROM ticket_notes WHERE id = ?", (note_id,)).fetchone())
            _audit(connection, actor_user_id, "ticket_note", note_id, "create", None, after)
            return note_id

    def approve_candidate(self, candidate_id: int, data: TicketInput, actor_user_id: int) -> int:
        with transaction(self.db_path) as connection:
            candidate_row = connection.execute(
                "SELECT * FROM candidates WHERE id = ?",
                (candidate_id,),
            ).fetchone()
            if candidate_row is None:
                raise NotFoundError("Candidate not found.")
            before = _dict(candidate_row)

            ticket_id = self._save_ticket_with_connection(connection, None, data, actor_user_id)
            now = iso_now()
            connection.execute(
                """
                INSERT OR IGNORE INTO ticket_source_links (ticket_id, source_message_id, candidate_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (ticket_id, candidate_row["primary_source_message_id"], candidate_id, now),
            )
            connection.execute(
                """
                UPDATE candidates
                SET review_status = 'Approved', reviewed_by_user_id = ?, reviewed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (actor_user_id, now, now, candidate_id),
            )
            after = _dict(connection.execute("SELECT * FROM candidates WHERE id = ?", (candidate_id,)).fetchone())
            _audit(connection, actor_user_id, "candidate", candidate_id, "approve", before, after)
            _audit(connection, actor_user_id, "ticket_source_link", ticket_id, "link-source", None, {"candidateId": candidate_id})
            return ticket_id

    def merge_candidate(self, candidate_id: int, ticket_id: int, actor_user_id: int) -> None:
        with transaction(self.db_path) as connection:
            candidate_row = connection.execute(
                "SELECT * FROM candidates WHERE id = ?",
                (candidate_id,),
            ).fetchone()
            ticket_row = connection.execute(
                "SELECT id FROM tickets WHERE id = ?",
                (ticket_id,),
            ).fetchone()
            if candidate_row is None:
                raise NotFoundError("Candidate not found.")
            if ticket_row is None:
                raise NotFoundError("Ticket not found.")
            before = _dict(candidate_row)
            now = iso_now()
            connection.execute(
                """
                INSERT OR IGNORE INTO ticket_source_links (ticket_id, source_message_id, candidate_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (ticket_id, candidate_row["primary_source_message_id"], candidate_id, now),
            )
            connection.execute(
                """
                UPDATE candidates
                SET
                    review_status = 'Merged',
                    duplicate_ticket_id = ?,
                    reviewed_by_user_id = ?,
                    reviewed_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (ticket_id, actor_user_id, now, now, candidate_id),
            )
            after = _dict(connection.execute("SELECT * FROM candidates WHERE id = ?", (candidate_id,)).fetchone())
            _audit(connection, actor_user_id, "candidate", candidate_id, "merge", before, after)

    def dismiss_candidate(self, candidate_id: int, reason: str, actor_user_id: int) -> None:
        if reason not in constants.DISMISSAL_REASONS:
            raise ValueError("Choose a valid dismissal reason.")
        with transaction(self.db_path) as connection:
            candidate_row = connection.execute(
                "SELECT * FROM candidates WHERE id = ?",
                (candidate_id,),
            ).fetchone()
            if candidate_row is None:
                raise NotFoundError("Candidate not found.")
            before = _dict(candidate_row)
            now = iso_now()
            connection.execute(
                """
                UPDATE candidates
                SET
                    review_status = 'Dismissed',
                    reviewed_by_user_id = ?,
                    reviewed_at = ?,
                    dismissal_reason = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (actor_user_id, now, reason, now, candidate_id),
            )
            after = _dict(connection.execute("SELECT * FROM candidates WHERE id = ?", (candidate_id,)).fetchone())
            _audit(connection, actor_user_id, "candidate", candidate_id, "dismiss", before, after)

    def mark_candidate_informational(self, candidate_id: int, actor_user_id: int) -> None:
        with transaction(self.db_path) as connection:
            candidate_row = connection.execute(
                "SELECT * FROM candidates WHERE id = ?",
                (candidate_id,),
            ).fetchone()
            if candidate_row is None:
                raise NotFoundError("Candidate not found.")
            before = _dict(candidate_row)
            now = iso_now()
            connection.execute(
                """
                UPDATE candidates
                SET
                    review_status = 'Informational',
                    reviewed_by_user_id = ?,
                    reviewed_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (actor_user_id, now, now, candidate_id),
            )
            after = _dict(connection.execute("SELECT * FROM candidates WHERE id = ?", (candidate_id,)).fetchone())
            _audit(connection, actor_user_id, "candidate", candidate_id, "mark-informational", before, after)

    def get_weekly_review(self, customer_filter: str = "", owner_filter: str = "") -> dict[str, Any]:
        with connect(self.db_path) as connection:
            clauses = ["1 = 1"]
            params: list[Any] = []
            has_customer_filter, customer_filter_id = _filter_id(customer_filter)
            if has_customer_filter and customer_filter_id is None:
                clauses.append("1 = 0")
            elif customer_filter_id is not None:
                clauses.append("tickets.customer_id = ?")
                params.append(customer_filter_id)
            has_owner_filter, owner_filter_id = _filter_id(owner_filter)
            if has_owner_filter and owner_filter_id is None:
                clauses.append("1 = 0")
            elif owner_filter_id is not None:
                clauses.append("tickets.owner_user_id = ?")
                params.append(owner_filter_id)

            today = _today()
            soon = (today + timedelta(days=14)).isoformat()
            today_iso = today.isoformat()

            overdue_tickets = _dicts(
                connection.execute(
                    f"""
                    SELECT tickets.id, tickets.title, tickets.due_date, tickets.priority, tickets.status,
                           customers.name AS customer_name, users.name AS owner_name
                    FROM tickets
                    JOIN customers ON customers.id = tickets.customer_id
                    JOIN users ON users.id = tickets.owner_user_id
                    WHERE {' AND '.join(clauses)}
                      AND tickets.status IN ('New', 'Internal action required', 'In progress', 'Waiting on customer', 'Waiting on product or engineering', 'Blocked')
                      AND tickets.due_date IS NOT NULL
                      AND tickets.due_date < ?
                    ORDER BY tickets.due_date, tickets.priority
                    """,
                    [*params, today_iso],
                ).fetchall()
            )

            follow_ups_due = _dicts(
                connection.execute(
                    f"""
                    SELECT tickets.id, tickets.title, tickets.next_follow_up_date, tickets.last_request_at, tickets.status,
                           customers.name AS customer_name, users.name AS owner_name
                    FROM tickets
                    JOIN customers ON customers.id = tickets.customer_id
                    JOIN users ON users.id = tickets.owner_user_id
                    WHERE {' AND '.join(clauses)}
                      AND tickets.status IN ('New', 'Internal action required', 'In progress', 'Waiting on customer', 'Waiting on product or engineering', 'Blocked')
                      AND tickets.next_follow_up_date IS NOT NULL
                      AND tickets.next_follow_up_date <= ?
                    ORDER BY tickets.next_follow_up_date, customers.name
                    """,
                    [*params, today_iso],
                ).fetchall()
            )

            blockers = _dicts(
                connection.execute(
                    f"""
                    SELECT tickets.id, tickets.title, tickets.status, tickets.priority, tickets.next_action,
                           customers.name AS customer_name, users.name AS owner_name
                    FROM tickets
                    JOIN customers ON customers.id = tickets.customer_id
                    JOIN users ON users.id = tickets.owner_user_id
                    WHERE {' AND '.join(clauses)}
                      AND tickets.status IN ('Blocked', 'Waiting on product or engineering')
                    ORDER BY CASE tickets.priority WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 ELSE 2 END, customers.name
                    """,
                    params,
                ).fetchall()
            )

            at_risk_customers = _dicts(
                connection.execute(
                    """
                    SELECT customers.id, customers.name, customers.health, customers.health_note, users.name AS owner_name
                    FROM customers
                    JOIN users ON users.id = customers.account_owner_user_id
                    WHERE customers.health IN ('Red', 'Yellow')
                    ORDER BY CASE customers.health WHEN 'Red' THEN 0 ELSE 1 END, customers.name
                    """
                ).fetchall()
            )

            stale_customers = _dicts(
                connection.execute(
                    """
                    SELECT customers.id, customers.name, customers.last_meaningful_touch_at, users.name AS owner_name
                    FROM customers
                    JOIN users ON users.id = customers.account_owner_user_id
                    WHERE customers.archived_at IS NULL
                      AND (customers.last_meaningful_touch_at IS NULL OR customers.last_meaningful_touch_at < ?)
                    ORDER BY COALESCE(customers.last_meaningful_touch_at, '1900-01-01'), customers.name
                    """,
                    ((today - timedelta(days=14)).isoformat(),),
                ).fetchall()
            )

            milestones = _dicts(
                connection.execute(
                    """
                    SELECT id, name, account_owner_user_id, target_go_live_date, renewal_date
                    FROM customers
                    WHERE archived_at IS NULL
                      AND (
                        (target_go_live_date IS NOT NULL AND target_go_live_date BETWEEN ? AND ?)
                        OR (renewal_date IS NOT NULL AND renewal_date BETWEEN ? AND ?)
                      )
                    ORDER BY COALESCE(target_go_live_date, renewal_date), name
                    """,
                    (today_iso, soon, today_iso, soon),
                ).fetchall()
            )
            _attach_issue_keys(overdue_tickets)
            _attach_issue_keys(follow_ups_due)
            _attach_issue_keys(blockers)

        return {
            "metrics": {
                "overdue_tickets": len(overdue_tickets),
                "follow_ups_due": len(follow_ups_due),
                "blockers": len(blockers),
                "at_risk_customers": len(at_risk_customers),
                "stale_customers": len(stale_customers),
                "milestones_due": len(milestones),
            },
            "overdue_tickets": overdue_tickets,
            "follow_ups_due": follow_ups_due,
            "blockers": blockers,
            "at_risk_customers": at_risk_customers,
            "stale_customers": stale_customers,
            "milestones": milestones,
        }

    def list_follow_ups(self, customer_filter: str = "", owner_filter: str = "") -> list[dict[str, Any]]:
        with connect(self.db_path) as connection:
            clauses = ["tickets.waiting_on_type != 'none'"]
            params: list[Any] = []
            has_customer_filter, customer_filter_id = _filter_id(customer_filter)
            if has_customer_filter and customer_filter_id is None:
                clauses.append("1 = 0")
            elif customer_filter_id is not None:
                clauses.append("tickets.customer_id = ?")
                params.append(customer_filter_id)
            has_owner_filter, owner_filter_id = _filter_id(owner_filter)
            if has_owner_filter and owner_filter_id is None:
                clauses.append("1 = 0")
            elif owner_filter_id is not None:
                clauses.append("tickets.owner_user_id = ?")
                params.append(owner_filter_id)
            query = f"""
                SELECT
                    tickets.id,
                    tickets.title,
                    tickets.status,
                    tickets.waiting_on_type,
                    tickets.waiting_on_text,
                    tickets.last_request_at,
                    tickets.next_follow_up_date,
                    customers.name AS customer_name,
                    contacts.name AS waiting_on_contact_name,
                    users.name AS owner_name
                FROM tickets
                JOIN customers ON customers.id = tickets.customer_id
                JOIN users ON users.id = tickets.owner_user_id
                LEFT JOIN contacts ON contacts.id = tickets.waiting_on_contact_id
                WHERE {' AND '.join(clauses)}
                  AND tickets.status IN ('New', 'Internal action required', 'In progress', 'Waiting on customer', 'Waiting on product or engineering', 'Blocked')
                ORDER BY
                    COALESCE(tickets.next_follow_up_date, '9999-12-31'),
                    customers.name,
                    tickets.title
            """
            follow_ups = _dicts(connection.execute(query, params).fetchall())
            return _attach_issue_keys(follow_ups)

    def get_admin_summary(self) -> dict[str, Any]:
        with connect(self.db_path) as connection:
            users = _dicts(
                connection.execute(
                    "SELECT id, name, email, role, active FROM users ORDER BY name"
                ).fetchall()
            )
            sources = _dicts(
                connection.execute(
                    """
                    SELECT
                        monitored_sources.id,
                        monitored_sources.source_type,
                        monitored_sources.display_name,
                        monitored_sources.enabled,
                        monitored_sources.last_successful_sync_at,
                        monitored_sources.initial_lookback_days,
                        customers.name AS customer_name
                    FROM monitored_sources
                    LEFT JOIN customers ON customers.id = monitored_sources.customer_id
                    ORDER BY customers.name, monitored_sources.display_name
                    """
                ).fetchall()
            )
            sync_runs = _dicts(
                connection.execute(
                    """
                    SELECT
                        sync_runs.*,
                        monitored_sources.display_name
                    FROM sync_runs
                    LEFT JOIN monitored_sources ON monitored_sources.id = sync_runs.monitored_source_id
                    ORDER BY sync_runs.started_at DESC
                    LIMIT 10
                    """
                ).fetchall()
            )
        return {
            "users": users,
            "sources": sources,
            "sync_runs": sync_runs,
            "categories": constants.CATEGORIES,
            "mainstreet_scope": self.get_mainstreet_scope(),
        }

    def export_tickets_csv(self) -> str:
        tickets = self.list_tickets({})
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "Issue Key",
                "Ticket ID",
                "Customer",
                "Borrower",
                "Title",
                "Category",
                "Owner",
                "Status",
                "Priority",
                "Due Date",
                "Next Follow-up",
                "Next Action",
            ]
        )
        for ticket in tickets:
            writer.writerow(
                [
                    ticket["issue_key"],
                    ticket["id"],
                    ticket["customer_name"],
                    ticket["borrower_name"] or "",
                    ticket["title"],
                    ticket["category"],
                    ticket["owner_name"],
                    ticket["status"],
                    ticket["priority"],
                    ticket["due_date"] or "",
                    ticket["next_follow_up_date"] or "",
                    ticket["next_action"] or "",
                ]
            )
        return buffer.getvalue()

    def get_candidate_defaults(self, candidate: dict[str, Any]) -> dict[str, Any]:
        return {
            "title": candidate["proposed_title"] or "",
            "description": candidate["proposed_description"] or "",
            "customer_id": str(candidate["proposed_customer_id"] or ""),
            "borrower_id": str(candidate["proposed_borrower_id"] or ""),
            "category": candidate["proposed_category"] or "",
            "owner_user_id": str(candidate["proposed_owner_user_id"] or ""),
            "status": candidate["proposed_status"] or "",
            "priority": candidate["proposed_priority"] or "",
            "due_date": candidate["proposed_due_date"] or "",
            "waiting_on_type": candidate["proposed_waiting_on_type"] or "none",
            "waiting_on_contact_id": str(candidate["proposed_waiting_on_contact_id"] or ""),
            "waiting_on_text": candidate["proposed_waiting_on_text"] or "",
            "last_request_at": "",
            "next_follow_up_date": candidate["proposed_next_follow_up_date"] or "",
            "next_action": "",
            "resolution_note": "",
        }

    def get_mainstreet_scope(self) -> dict[str, Any]:
        with connect(self.db_path) as connection:
            customer = connection.execute(
                "SELECT id, name FROM customers WHERE name = ?",
                (MAINSTREET_CUSTOMER_NAME,),
            ).fetchone()
            borrowers = []
            sources = []
            approved_contacts = []
            if customer:
                borrowers = _dicts(
                    connection.execute(
                        """
                        SELECT id, name
                        FROM borrowers
                        WHERE customer_id = ?
                        ORDER BY name
                        """,
                        (customer["id"],),
                    ).fetchall()
                )
                approved_contacts = _dicts(
                    connection.execute(
                        """
                        SELECT name, email, role_or_title
                        FROM contacts
                        WHERE customer_id = ?
                          AND active = 1
                          AND approved_for_gmail_ingestion = 1
                        ORDER BY name
                        """,
                        (customer["id"],),
                    ).fetchall()
                )
                sources = _dicts(
                    connection.execute(
                        """
                        SELECT id, source_type, display_name, enabled, last_successful_sync_at
                        FROM monitored_sources
                        WHERE customer_id = ?
                        ORDER BY display_name
                        """,
                        (customer["id"],),
                    ).fetchall()
                )
        slack_import_path = default_slack_import_path(self.db_path)
        slack_imports = slack_import_fixtures(self.db_path)
        live_slack_enabled = has_live_slack_token()
        slack_message_dates = [
            datetime.fromisoformat(fixture["message_timestamp"]).date().isoformat()
            for fixture in slack_imports
            if fixture.get("message_timestamp")
        ]
        latest_slack_message_date = max(slack_message_dates) if slack_message_dates else ""
        slack_import_status = {
            "path": str(slack_import_path),
            "message_count": len(slack_imports),
            "available": slack_import_path.exists(),
            "live_enabled": live_slack_enabled,
            "latest_message_date": latest_slack_message_date,
            "updated_at": datetime.fromtimestamp(slack_import_path.stat().st_mtime, UTC).isoformat()
            if slack_import_path.exists()
            else "",
        }
        today = mainstreet_today_iso()
        default_window_start = today if live_slack_enabled or not latest_slack_message_date else latest_slack_message_date
        default_window_end = today if live_slack_enabled or not latest_slack_message_date else latest_slack_message_date
        return {
            **MAINSTREET_SCOPE,
            "date_window": {"start": default_window_start, "end": default_window_end},
            "customer_id": customer["id"] if customer else None,
            "borrowers": [borrower["name"] for borrower in borrowers] or MAINSTREET_SCOPE["borrowers"],
            "approved_contacts": approved_contacts,
            "sources": sources,
            "slack_import_status": slack_import_status,
        }

    def sync_mainstreet_intake(self, actor_user_id: int, sync_filters: dict[str, str] | None = None) -> dict[str, int]:
        sync_filters = sync_filters or {}
        all_fixtures = conversation_fixtures()
        live_slack_enabled = has_live_slack_token()
        imported_slack = slack_import_fixtures(self.db_path, sync_filters, allow_live=True)
        if live_slack_enabled or imported_slack:
            all_fixtures = [fixture for fixture in all_fixtures if fixture["source_key"] != "slack"] + imported_slack
        fixtures = [fixture for fixture in all_fixtures if _fixture_in_sync_range(fixture, sync_filters)]
        with transaction(self.db_path) as connection:
            customer = connection.execute(
                "SELECT id, name FROM customers WHERE name = ?",
                (MAINSTREET_CUSTOMER_NAME,),
            ).fetchone()
            if customer is None:
                raise NotFoundError("MainStreet Bank is not configured yet.")

            borrowers = {
                row["name"]: row["id"]
                for row in connection.execute(
                    "SELECT id, name FROM borrowers WHERE customer_id = ?",
                    (customer["id"],),
                ).fetchall()
            }
            owner_ids = {
                row["email"]: row["id"]
                for row in connection.execute("SELECT id, email FROM users").fetchall()
            }
            source_map: dict[str, int] = {}
            for row in connection.execute(
                """
                SELECT id, source_type
                FROM monitored_sources
                WHERE customer_id = ?
                """,
                (customer["id"],),
            ).fetchall():
                if row["source_type"] == "slack_channel":
                    source_map["slack"] = row["id"]
                if row["source_type"] == "gmail_label":
                    source_map["gmail"] = row["id"]

            required_sources = {fixture["source_key"] for fixture in all_fixtures}
            missing_sources = required_sources.difference(source_map)
            if missing_sources:
                raise NotFoundError("MainStreet monitored Slack and Gmail sources are not configured.")

            grouped_counts = {
                source_key: {
                    "messages_examined": 0,
                    "messages_created": 0,
                    "messages_existing": 0,
                    "candidates_created": 0,
                    "candidates_existing": 0,
                }
                for source_key in required_sources.union(source_map)
            }
            now = iso_now()

            for fixture in fixtures:
                source_key = fixture["source_key"]
                grouped_counts[source_key]["messages_examined"] += 1
                source_message = connection.execute(
                    """
                    SELECT id
                    FROM source_messages
                    WHERE source_type = ? AND external_message_id = ?
                    """,
                    (fixture["source_type"], fixture["external_message_id"]),
                ).fetchone()
                if source_message:
                    source_message_id = int(source_message["id"])
                    grouped_counts[source_key]["messages_existing"] += 1
                else:
                    created_at = fixture["message_timestamp"]
                    cursor = connection.execute(
                        """
                        INSERT INTO source_messages (
                            source_type, external_message_id, external_thread_id, monitored_source_id,
                            customer_id, author_name, author_identifier, subject_or_channel,
                            message_timestamp, source_permalink, excerpt, content_hash,
                            processing_status, created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            fixture["source_type"],
                            fixture["external_message_id"],
                            fixture["external_thread_id"],
                            source_map[source_key],
                            customer["id"],
                            fixture["author_name"],
                            fixture["author_identifier"],
                            fixture["subject_or_channel"],
                            fixture["message_timestamp"],
                            fixture["source_permalink"],
                            fixture["excerpt"],
                            "",
                            "candidate_created" if fixture["actionable"] else "processed_without_candidate",
                            created_at,
                            now,
                        ),
                    )
                    source_message_id = int(cursor.lastrowid)
                    grouped_counts[source_key]["messages_created"] += 1
                    after = _dict(connection.execute("SELECT * FROM source_messages WHERE id = ?", (source_message_id,)).fetchone())
                    _audit(connection, actor_user_id, "source_message", source_message_id, "sync-create", None, after)

                if not fixture["actionable"]:
                    continue

                existing_candidate = connection.execute(
                    "SELECT id FROM candidates WHERE primary_source_message_id = ?",
                    (source_message_id,),
                ).fetchone()
                if existing_candidate:
                    grouped_counts[source_key]["candidates_existing"] += 1
                    continue

                borrower_id = borrowers.get(fixture["borrower_name"])
                owner_id = owner_ids.get(fixture["proposed_owner_email"], actor_user_id)
                created_at = fixture["message_timestamp"]
                cursor = connection.execute(
                    """
                    INSERT INTO candidates (
                        primary_source_message_id, proposed_customer_id, proposed_borrower_id,
                        proposed_title, proposed_description, proposed_category, proposed_owner_user_id,
                        proposed_status, proposed_priority, proposed_due_date, proposed_waiting_on_type,
                        proposed_waiting_on_contact_id, proposed_waiting_on_text, proposed_next_follow_up_date,
                        actionability_reason, confidence, duplicate_ticket_id, review_status,
                        reviewed_by_user_id, reviewed_at, dismissal_reason, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, 'Unreviewed', NULL, NULL, NULL, ?, ?)
                    """,
                    (
                        source_message_id,
                        customer["id"],
                        borrower_id,
                        fixture["proposed_title"],
                        fixture["proposed_description"],
                        fixture["proposed_category"],
                        owner_id,
                        fixture["proposed_status"],
                        fixture["proposed_priority"],
                        fixture["proposed_due_date"],
                        fixture["proposed_waiting_on_type"],
                        fixture["proposed_waiting_on_text"],
                        fixture["proposed_next_follow_up_date"],
                        fixture["actionability_reason"],
                        fixture["confidence"],
                        fixture.get("possible_duplicate_seed_ticket_id"),
                        created_at,
                        now,
                    ),
                )
                candidate_id = int(cursor.lastrowid)
                grouped_counts[source_key]["candidates_created"] += 1
                after = _dict(connection.execute("SELECT * FROM candidates WHERE id = ?", (candidate_id,)).fetchone())
                _audit(connection, actor_user_id, "candidate", candidate_id, "sync-create", None, after)

            source_type_by_key = {
                "slack": "slack_channel",
                "gmail": "gmail_label",
            }
            for source_key, source_id in source_map.items():
                counts = grouped_counts[source_key]
                connection.execute(
                    """
                    UPDATE monitored_sources
                    SET last_successful_sync_at = ?, sync_cursor = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (now, now, now, source_id),
                )
                connection.execute(
                    """
                    INSERT INTO sync_runs (
                        source_type, monitored_source_id, trigger_type, started_at, completed_at,
                        status, messages_examined, messages_created, candidates_created, error_summary
                    )
                    VALUES (?, ?, 'manual', ?, ?, 'Success', ?, ?, ?, NULL)
                    """,
                    (
                        source_type_by_key[source_key],
                        source_id,
                        now,
                        now,
                        counts["messages_examined"],
                        counts["messages_created"],
                        counts["candidates_created"],
                    ),
                )

        return {
            "messages_examined": sum(count["messages_examined"] for count in grouped_counts.values()),
            "messages_created": sum(count["messages_created"] for count in grouped_counts.values()),
            "messages_existing": sum(count["messages_existing"] for count in grouped_counts.values()),
            "candidates_created": sum(count["candidates_created"] for count in grouped_counts.values()),
            "candidates_existing": sum(count["candidates_existing"] for count in grouped_counts.values()),
            "unreviewed_candidates": self.get_nav_counts()["unreviewed_candidates"],
        }
