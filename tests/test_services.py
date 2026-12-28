from __future__ import annotations

import os
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from command_center.db import connect, initialize
from command_center.mainstreet_intake import mainstreet_today_iso
from command_center.seed import seed_demo_data
from command_center.services import CommandCenterService
from command_center.server import _normalize_sync_filters
from command_center.validation import ValidationError, validate_borrower, validate_borrower_update, validate_ticket


class CommandCenterServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "test.db")
        initialize(self.db_path)
        seed_demo_data(self.db_path)
        self.service = CommandCenterService(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _sync_mainstreet(self) -> None:
        self.service.sync_mainstreet_intake(actor_user_id=1)

    def _ticket_input(
        self,
        *,
        title: str,
        borrower_id: str = "1",
        owner_user_id: str = "1",
        waiting_on_type: str = "contact",
        waiting_on_contact_id: str = "1",
        next_follow_up_date: str = "2026-08-07",
        status: str = "Waiting on customer",
        category: str = "Implementation",
        priority: str = "High",
    ):
        payload = {
            "title": title,
            "description": "Follow up with the MainStreet workspace.",
            "customer_id": "1",
            "borrower_id": borrower_id,
            "category": category,
            "owner_user_id": owner_user_id,
            "status": status,
            "priority": priority,
            "waiting_on_type": waiting_on_type,
            "waiting_on_contact_id": waiting_on_contact_id if waiting_on_type == "contact" else "",
            "waiting_on_text": "" if waiting_on_type == "contact" else "Internal review",
            "next_follow_up_date": next_follow_up_date,
            "next_action": "Send the scoped follow-up and document the response.",
        }
        return validate_ticket(payload)

    def _borrower_update_input(self, **overrides):
        payload = {
            "title": "Update CultureWise covenant reporting package",
            "customer_id": "1",
            "borrower_id": "2",
            "update_type": "Compliance certificate",
            "status": "Queued",
            "impact": "High",
            "owner_user_id": "1",
            "requested_by": "Brian Camposano",
            "source_reference": "https://covenantiq-group.slack.com/archives/D08E9PMMSDR/p1786548314376299",
            "target_date": "2026-08-21",
            "summary": "Build and coordinate the CultureWise borrower update requested by MainStreet.",
            "next_step": "Confirm Stephen's review time and document the required output.",
        }
        payload.update(overrides)
        return validate_borrower_update(payload)

    def test_seed_workspace_contains_only_brian_and_rohit(self) -> None:
        with connect(self.db_path) as connection:
            users = connection.execute("SELECT name, email, role FROM users ORDER BY id").fetchall()
            customers = connection.execute("SELECT name FROM customers ORDER BY id").fetchall()

        self.assertEqual(
            [(row["name"], row["email"], row["role"]) for row in users],
            [
                ("Rohit Vashistha", "rohit.vashistha@covenantiq.test", "Admin"),
                ("Brian Camposano", "brian.camposano@covenantiq.test", "Member"),
            ],
        )
        self.assertEqual([row["name"] for row in customers], ["MainStreet Bank"])

    def test_ticket_validation_requires_next_action_or_follow_up(self) -> None:
        with self.assertRaises(ValidationError) as context:
            validate_ticket(
                {
                    "title": "Test ticket",
                    "customer_id": "1",
                    "category": "Implementation",
                    "owner_user_id": "1",
                    "status": "New",
                    "priority": "Medium",
                    "waiting_on_type": "none",
                }
            )
        self.assertIn("next_action", context.exception.errors)

    def test_borrower_update_validation_requires_next_step_for_active_items(self) -> None:
        with self.assertRaises(ValidationError) as context:
            validate_borrower_update(
                {
                    "title": "CultureWise compliance certificate",
                    "customer_id": "1",
                    "borrower_id": "2",
                    "update_type": "Compliance certificate",
                    "status": "Queued",
                    "impact": "High",
                    "owner_user_id": "1",
                }
            )
        self.assertIn("next_step", context.exception.errors)

    def test_borrower_update_create_list_and_complete(self) -> None:
        update_id = self.service.save_borrower_update(None, self._borrower_update_input(), actor_user_id=1)
        updates = self.service.list_borrower_updates({"borrower": "2"})
        nav_counts = self.service.get_nav_counts()

        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0]["id"], update_id)
        self.assertEqual(updates[0]["borrower_name"], "CultureWise")
        self.assertEqual(nav_counts["active_borrower_updates"], 1)

        self.service.save_borrower_update(
            update_id,
            self._borrower_update_input(status="Done", completed_at="2026-08-22", next_step=""),
            actor_user_id=1,
        )
        completed = self.service.get_borrower_update_detail(update_id)
        nav_counts = self.service.get_nav_counts()

        self.assertEqual(completed["status"], "Done")
        self.assertEqual(completed["completed_at"], "2026-08-22")
        self.assertEqual(nav_counts["active_borrower_updates"], 0)

    def test_borrower_onboarding_dashboard_lists_and_updates_borrowers(self) -> None:
        dashboard = self.service.get_borrower_onboarding_dashboard({})

        self.assertEqual(dashboard["metrics"]["total"], 7)
        self.assertEqual(dashboard["metrics"]["borrowers_with_data"], 4)
        self.assertEqual(dashboard["metrics"]["received_items"], 23)
        self.assertEqual(dashboard["metrics"]["applicable_items"], 47)
        select_oils = next(item for item in dashboard["borrowers"] if item["name"] == "Select Oils")
        self.assertEqual(select_oils["completion_percent"], 50)
        self.assertEqual(select_oils["onboarding_publishing"], "Monthly")
        self.assertIn("Need historical payments from Leo", [item["status_detail"] for item in select_oils["checklist_items"]])

        feast = next(item for item in dashboard["borrowers"] if item["name"] == "Feast & Fettle")
        self.assertEqual(feast["onboarding_status"], "In progress")
        self.assertEqual(feast["onboarding_meeting_status"], "TBD; the team has not replied yet")
        self.assertEqual(
            feast["onboarding_borrower_contacts"],
            "Carlos Ventura — Feast & Fettle; David Homonoff — Feast & Fettle; Max Breslau — Feast & Fettle",
        )
        self.assertEqual(feast["received_count"], 5)
        feast_balance_sheet = next(
            item for item in feast["checklist_items"] if item["item_name"] == "Borrower Historical Balance Sheet"
        )
        self.assertEqual(feast_balance_sheet["data_status"], "Partial")
        self.assertEqual(feast_balance_sheet["note"], "BS Data is not available")

        acquiremed = next(item for item in dashboard["borrowers"] if item["name"] == "AcquireMed")
        self.assertEqual(acquiremed["onboarding_status"], "In progress")
        self.assertEqual(acquiremed["onboarding_borrower_contacts"], "Daniel Reichman — AcquireMed")
        self.assertEqual(acquiremed["received_count"], 5)
        self.assertEqual(acquiremed["applicable_count"], 10)

        detail = self.service.get_borrower_onboarding_detail(select_oils["id"])
        self.assertEqual(detail["name"], "Select Oils")
        self.assertEqual(len(detail["checklist_items"]), 29)
        self.assertEqual(len(detail["configuration_items"]), 16)

        self.service.update_borrower_email_context(
            select_oils["id"],
            email_context="Jeremy asked to continue onboarding in December.",
            actor_user_id=1,
        )
        updated_detail = self.service.get_borrower_onboarding_detail(select_oils["id"])
        self.assertEqual(
            updated_detail["onboarding_email_context"],
            "Jeremy asked to continue onboarding in December.",
        )

        first_item = select_oils["checklist_items"][0]
        self.service.update_borrower_onboarding_items(
            select_oils["id"],
            updates={first_item["id"]: {"status": "Partial", "note": "Missing one signature page."}},
            actor_user_id=1,
        )
        initialize(self.db_path)
        persisted = self.service.get_borrower_onboarding_detail(select_oils["id"])
        persisted_item = next(item for item in persisted["checklist_items"] if item["id"] == first_item["id"])
        self.assertEqual(persisted_item["data_status"], "Partial")
        self.assertEqual(persisted_item["note"], "Missing one signature page.")
        self.assertEqual(persisted_item["user_edited"], 1)

        self.service.update_borrower_onboarding(
            select_oils["id"],
            status="Configuration",
            owner_user_id=1,
            target_date="2026-09-30",
            next_step="Complete the Select Oils onboarding review.",
            actor_user_id=1,
            reporting_mode="Upload",
            next_submission="Q4 2026 financials",
            next_submission_date="2027-02-15",
            accounting_system="QuickBooks",
            commentary="Waiting on borrower confirmation of the reporting package.",
        )
        updated_onboarding = self.service.get_borrower_onboarding_detail(select_oils["id"])
        self.assertEqual(updated_onboarding["customer_success_reporting_mode"], "Upload")
        self.assertEqual(updated_onboarding["customer_success_next_submission_date"], "2027-02-15")
        filtered = self.service.get_borrower_onboarding_dashboard({"status": "Configuration"})

        self.assertEqual(len(filtered["borrowers"]), 1)
        self.assertEqual(filtered["borrowers"][0]["name"], "Select Oils")
        self.assertEqual(filtered["borrowers"][0]["owner_name"], "Rohit Vashistha")
        self.assertEqual(filtered["borrowers"][0]["onboarding_target_date"], "2026-09-30")
        self.assertEqual(filtered["borrowers"][0]["onboarding_next_step"], "Complete the Select Oils onboarding review.")
        self.assertEqual(filtered["metrics"]["in_motion"], 4)

    def test_approve_candidate_creates_ticket_and_links_source(self) -> None:
        self._sync_mainstreet()
        ticket_input = self._ticket_input(title="Request Kitchen Concepts notification confirmation")

        new_ticket_id = self.service.approve_candidate(1, ticket_input, actor_user_id=1)

        with connect(self.db_path) as connection:
            candidate = connection.execute("SELECT review_status, reviewed_by_user_id FROM candidates WHERE id = 1").fetchone()
            ticket = connection.execute("SELECT title FROM tickets WHERE id = ?", (new_ticket_id,)).fetchone()
            link = connection.execute(
                "SELECT ticket_id, source_message_id, candidate_id FROM ticket_source_links WHERE candidate_id = 1"
            ).fetchone()

        self.assertEqual(candidate["review_status"], "Approved")
        self.assertEqual(candidate["reviewed_by_user_id"], 1)
        self.assertEqual(ticket["title"], "Request Kitchen Concepts notification confirmation")
        self.assertEqual(link["ticket_id"], new_ticket_id)
        self.assertEqual(link["source_message_id"], 1)
        self.assertEqual(link["candidate_id"], 1)

    def test_merge_candidate_attaches_source_without_creating_new_ticket(self) -> None:
        self._sync_mainstreet()
        existing_ticket_id = self.service.save_ticket(
            None,
            self._ticket_input(
                title="Track CultureWise covenant timing decision",
                borrower_id="2",
                waiting_on_type="internal",
                waiting_on_contact_id="",
                status="Internal action required",
                category="Covenant configuration",
            ),
            actor_user_id=1,
        )

        with connect(self.db_path) as connection:
            before_count = connection.execute("SELECT COUNT(*) AS count FROM tickets").fetchone()["count"]

        self.service.merge_candidate(2, existing_ticket_id, actor_user_id=2)

        with connect(self.db_path) as connection:
            after_count = connection.execute("SELECT COUNT(*) AS count FROM tickets").fetchone()["count"]
            candidate = connection.execute(
                "SELECT review_status, duplicate_ticket_id FROM candidates WHERE id = 2"
            ).fetchone()
            link = connection.execute(
                "SELECT ticket_id, source_message_id FROM ticket_source_links WHERE candidate_id = 2"
            ).fetchone()

        self.assertEqual(before_count, after_count)
        self.assertEqual(candidate["review_status"], "Merged")
        self.assertEqual(candidate["duplicate_ticket_id"], existing_ticket_id)
        self.assertEqual(link["ticket_id"], existing_ticket_id)
        self.assertEqual(link["source_message_id"], 2)

    def test_dismiss_candidate_records_reason(self) -> None:
        self._sync_mainstreet()
        self.service.dismiss_candidate(2, "Noise", actor_user_id=2)

        with connect(self.db_path) as connection:
            candidate = connection.execute(
                "SELECT review_status, dismissal_reason, reviewed_by_user_id FROM candidates WHERE id = 2"
            ).fetchone()

        self.assertEqual(candidate["review_status"], "Dismissed")
        self.assertEqual(candidate["dismissal_reason"], "Noise")
        self.assertEqual(candidate["reviewed_by_user_id"], 2)

    def test_csv_export_contains_ticket_data(self) -> None:
        self.service.save_ticket(
            None,
            self._ticket_input(title="Document MainStreet follow-up owner"),
            actor_user_id=1,
        )

        csv_payload = self.service.export_tickets_csv()
        self.assertIn("Issue Key,Ticket ID,Customer,Borrower,Title,Category,Owner,Status,Priority,Due Date,Next Follow-up,Next Action", csv_payload)
        self.assertIn("MB-001", csv_payload)
        self.assertIn("Document MainStreet follow-up owner", csv_payload)

    def test_mainstreet_sync_creates_scoped_intake_items_and_is_idempotent(self) -> None:
        first_sync = self.service.sync_mainstreet_intake(actor_user_id=1)
        second_sync = self.service.sync_mainstreet_intake(actor_user_id=1)

        with connect(self.db_path) as connection:
            candidates = connection.execute(
                """
                SELECT proposed_title
                FROM candidates
                WHERE proposed_customer_id = 1
                ORDER BY proposed_title
                """
            ).fetchall()
            sync_runs = connection.execute(
                """
                SELECT COUNT(*) AS count
                FROM sync_runs
                WHERE monitored_source_id IN (1, 2)
                """
            ).fetchone()

        self.assertEqual(first_sync["messages_examined"], 9)
        self.assertEqual(first_sync["candidates_created"], 7)
        self.assertEqual(second_sync["candidates_created"], 0)
        self.assertIn(
            "Review CultureWise financial statement due-date change",
            [row["proposed_title"] for row in candidates],
        )
        self.assertEqual(sync_runs["count"], 4)

    def test_mainstreet_sync_respects_source_date_ranges(self) -> None:
        result = self.service.sync_mainstreet_intake(
            actor_user_id=1,
            sync_filters={
                "gmail_start_date": "2026-08-06",
                "gmail_end_date": "2026-08-06",
                "slack_start_date": "2026-08-06",
                "slack_end_date": "2026-08-06",
            },
        )

        with connect(self.db_path) as connection:
            source_count = connection.execute("SELECT COUNT(*) AS count FROM source_messages").fetchone()
            candidate_count = connection.execute("SELECT COUNT(*) AS count FROM candidates").fetchone()

        self.assertEqual(result["messages_examined"], 5)
        self.assertEqual(result["candidates_created"], 4)
        self.assertEqual(source_count["count"], 5)
        self.assertEqual(candidate_count["count"], 4)

    def test_sync_filter_defaults_use_current_mainstreet_date(self) -> None:
        today = mainstreet_today_iso()

        self.assertEqual(
            _normalize_sync_filters({}),
            {
                "gmail_start_date": today,
                "gmail_end_date": today,
                "slack_start_date": today,
                "slack_end_date": today,
            },
        )

    def test_live_slack_token_does_not_fall_back_to_stale_cache(self) -> None:
        import_path = Path(self.db_path).with_name("slack_mainstreet_messages.json")
        import_path.write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "channel_id": "D08E9PMMSDR",
                            "ts": "1785950051.059909",
                            "thread_ts": "1785950051.059909",
                            "author_name": "Brian Camposano",
                            "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                            "text": "CS: CultureWise stale cached task that should not import during live refresh",
                        }
                    ]
                }
            )
        )

        with patch.dict(os.environ, {"SLACK_BOT_TOKEN": "test-token"}), patch(
            "command_center.mainstreet_intake.urlopen",
            side_effect=OSError("network unavailable"),
        ):
            result = self.service.sync_mainstreet_intake(
                actor_user_id=1,
                sync_filters={
                    "gmail_start_date": "2026-08-03",
                    "gmail_end_date": "2026-08-03",
                    "slack_start_date": "2026-08-05",
                    "slack_end_date": "2026-08-05",
                },
            )

        with connect(self.db_path) as connection:
            slack_messages = connection.execute(
                "SELECT COUNT(*) AS count FROM source_messages WHERE source_type = 'slack_channel'"
            ).fetchone()

        self.assertEqual(result["candidates_created"], 0)
        self.assertEqual(slack_messages["count"], 0)

    def test_slack_import_uses_message_ts_as_idempotency_key(self) -> None:
        import_path = Path(self.db_path).with_name("slack_mainstreet_messages.json")
        import_path.write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "channel_id": "D08E9PMMSDR",
                            "ts": "1785950051.059909",
                            "thread_ts": "1785950051.059909",
                            "author_name": "Brian Camposano",
                            "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                            "permalink": "https://covenantiq-group.slack.com/archives/D08E9PMMSDR/p1785950051059909",
                            "text": (
                                "CS: CultureWise updates / to-do's:\n"
                                "- Update the name of the new EBITDA adjustment\n"
                                "- Create Operating Metrics 1 for monthly revenue and monthly bookings\n"
                                "- Update the forward loan amortization schedule"
                            ),
                        }
                    ]
                }
            )
        )

        first_sync = self.service.sync_mainstreet_intake(
            actor_user_id=1,
            sync_filters={
                "gmail_start_date": "2026-08-03",
                "gmail_end_date": "2026-08-03",
                "slack_start_date": "2026-08-05",
                "slack_end_date": "2026-08-05",
            },
        )
        second_sync = self.service.sync_mainstreet_intake(
            actor_user_id=1,
            sync_filters={
                "gmail_start_date": "2026-08-03",
                "gmail_end_date": "2026-08-03",
                "slack_start_date": "2026-08-05",
                "slack_end_date": "2026-08-05",
            },
        )

        with connect(self.db_path) as connection:
            message = connection.execute(
                """
                SELECT external_message_id
                FROM source_messages
                WHERE source_type = 'slack_channel'
                """
            ).fetchone()
            candidate = connection.execute(
                """
                SELECT proposed_title, confidence, actionability_reason
                FROM candidates
                WHERE proposed_title = 'Work CultureWise operating metrics and amortization updates'
                """
            ).fetchone()

        self.assertEqual(first_sync["messages_examined"], 1)
        self.assertEqual(first_sync["candidates_created"], 1)
        self.assertEqual(second_sync["candidates_created"], 0)
        self.assertEqual(message["external_message_id"], "1785950051.059909")
        self.assertEqual(candidate["confidence"], "High")
        self.assertIn("CS:", candidate["actionability_reason"])

    def test_slack_import_detects_cw_custom_report_task(self) -> None:
        import_path = Path(self.db_path).with_name("slack_mainstreet_messages.json")
        import_path.write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "channel_id": "D08E9PMMSDR",
                            "ts": "1786548314.376299",
                            "thread_ts": "1786548314.376299",
                            "author_id": "U08CCHX0WTC",
                            "author_name": "Brian Camposano",
                            "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                            "permalink": "https://covenantiq-group.slack.com/archives/D08E9PMMSDR/p1786548314376299",
                            "text": (
                                "Thinking thru the covenant compliance certificate for CW, think it makes most sense "
                                "for you to build this as a custom report in Main Street's lender instance. "
                                "If you work with Stephen to build it, then he can figure out how best to print it to PDF "
                                "and send to Erik to sign. I think it's worth you discussing this approach with Stephen."
                            ),
                        }
                    ]
                }
            )
        )

        result = self.service.sync_mainstreet_intake(
            actor_user_id=1,
            sync_filters={
                "gmail_start_date": "2026-08-03",
                "gmail_end_date": "2026-08-03",
                "slack_start_date": "2026-08-12",
                "slack_end_date": "2026-08-12",
            },
        )

        with connect(self.db_path) as connection:
            candidate = connection.execute(
                """
                SELECT proposed_title, proposed_borrower_id, proposed_category, confidence
                FROM candidates
                WHERE proposed_title = 'Build CultureWise covenant compliance certificate report'
                """
            ).fetchone()

        self.assertEqual(result["candidates_created"], 1)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["proposed_borrower_id"], 2)
        self.assertEqual(candidate["proposed_category"], "Covenant configuration")
        self.assertEqual(candidate["confidence"], "High")

    def test_slack_import_detects_mixed_ahvac_cw_and_anthony_follow_up(self) -> None:
        import_path = Path(self.db_path).with_name("slack_mainstreet_messages.json")
        import_path.write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "channel_id": "D08E9PMMSDR",
                            "ts": "1786632603.844809",
                            "thread_ts": "1786632603.844809",
                            "author_id": "U08CCHX0WTC",
                            "author_name": "Brian Camposano",
                            "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                            "permalink": "https://covenantiq-group.slack.com/archives/D08E9PMMSDR/p1786632603844809",
                            "text": (
                                "Good morning, <@U08BPJJB7CP|Rohit Vashistha>. "
                                "Currently on I-80 in Wyoming, with an estimated arrival time in Boulder of 2pm. "
                                "Couple quick things from my side: "
                                "1) any luck scheduling time with Stephen to review everything provided by AHVAC and CW ? "
                                "2) I'll let you reply to Anthony's email re: accessing CIQ. I'd just send him a link "
                                "to either our login screen or to the homepage, and let him know there is a link to log in from there. "
                                "Also worth providing him instructions on what he needs to do to attest & publish."
                            ),
                        }
                    ]
                }
            )
        )

        result = self.service.sync_mainstreet_intake(
            actor_user_id=1,
            sync_filters={
                "gmail_start_date": "2026-08-03",
                "gmail_end_date": "2026-08-03",
                "slack_start_date": "2026-08-13",
                "slack_end_date": "2026-08-13",
            },
        )

        with connect(self.db_path) as connection:
            candidate = connection.execute(
                """
                SELECT proposed_title, proposed_borrower_id, proposed_category, confidence
                FROM candidates
                WHERE proposed_title = 'Schedule AHVAC and CultureWise review with Stephen'
                """
            ).fetchone()

        self.assertEqual(result["candidates_created"], 1)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["proposed_borrower_id"], 2)
        self.assertEqual(candidate["proposed_category"], "Implementation")
        self.assertEqual(candidate["confidence"], "High")

    def test_slack_import_detects_kcp_reconciliation_action_item(self) -> None:
        import_path = Path(self.db_path).with_name("slack_mainstreet_messages.json")
        import_path.write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "channel_id": "D08E9PMMSDR",
                            "ts": "1787153704.107549",
                            "thread_ts": "1787153704.107549",
                            "author_id": "U08CCHX0WTC",
                            "author_name": "Brian Camposano",
                            "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                            "permalink": "https://covenantiq-group.slack.com/archives/D08E9PMMSDR/p1787153704107549",
                            "text": (
                                "Good morning, <@U08BPJJB7CP|Rohit Vashistha>. "
                                "I was just taking a quick look at the Covenant Compliance Calculations for KCP "
                                "that Stephen uploaded yesterday. There are some discrepancies we should discuss. "
                                "Jackson's spreadsheet has internally funded capex in Q2 2026. "
                                "Some other EBITDA Adjustment discrepancies as well. "
                                "Would you please try to reconcile, and then we can determine if we need to make any changes?"
                            ),
                        }
                    ]
                }
            )
        )

        result = self.service.sync_mainstreet_intake(
            actor_user_id=1,
            sync_filters={
                "gmail_start_date": "2026-08-19",
                "gmail_end_date": "2026-08-19",
                "slack_start_date": "2026-08-19",
                "slack_end_date": "2026-08-19",
            },
        )

        with connect(self.db_path) as connection:
            candidate = connection.execute(
                """
                SELECT proposed_title, proposed_borrower_id, proposed_category, confidence
                FROM candidates
                WHERE proposed_title = 'Reconcile KCP covenant compliance calculation discrepancies'
                """
            ).fetchone()

        self.assertEqual(result["candidates_created"], 1)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["proposed_borrower_id"], 1)
        self.assertEqual(candidate["proposed_category"], "Covenant configuration")
        self.assertEqual(candidate["confidence"], "High")

    def test_slack_import_detects_roundhouse_certificate_request(self) -> None:
        import_path = Path(self.db_path).with_name("slack_mainstreet_messages.json")
        import_path.write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "channel_id": "D08E9PMMSDR",
                            "ts": "1787777720.545549",
                            "thread_ts": "1787777720.545549",
                            "author_id": "U08CCHX0WTC",
                            "author_name": "Brian Camposano",
                            "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                            "borrower_name": "Roundhouse",
                            "permalink": "https://covenantiq-group.slack.com/archives/D08E9PMMSDR/p1787777720545549",
                            "text": "Can you request Stephen to upload the Q2 Covenant Compliance Certificate for Roundhouse?",
                        }
                    ]
                }
            )
        )

        result = self.service.sync_mainstreet_intake(
            actor_user_id=1,
            sync_filters={
                "gmail_start_date": "2026-08-03",
                "gmail_end_date": "2026-08-03",
                "slack_start_date": "2026-08-26",
                "slack_end_date": "2026-08-26",
            },
        )

        with connect(self.db_path) as connection:
            candidate = connection.execute(
                """
                SELECT proposed_title, proposed_borrower_id, proposed_category, confidence
                FROM candidates
                WHERE proposed_title = 'Request Roundhouse Q2 Covenant Compliance Certificate from Stephen'
                """
            ).fetchone()

        self.assertEqual(result["candidates_created"], 1)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["proposed_borrower_id"], 4)
        self.assertEqual(candidate["proposed_category"], "Covenant configuration")
        self.assertEqual(candidate["confidence"], "High")

    def test_slack_import_detects_roundhouse_contextual_invite_with_borrower_hint(self) -> None:
        import_path = Path(self.db_path).with_name("slack_mainstreet_messages.json")
        import_path.write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "channel_id": "D08E9PMMSDR",
                            "ts": "1787687743.300509",
                            "thread_ts": "1787687743.300509",
                            "author_id": "U08CCHX0WTC",
                            "author_name": "Brian Camposano",
                            "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                            "borrower_name": "Roundhouse",
                            "permalink": "https://covenantiq-group.slack.com/archives/D08E9PMMSDR/p1787687743300509",
                            "text": "Please send Miles the invite to CIQ.",
                        }
                    ]
                }
            )
        )

        result = self.service.sync_mainstreet_intake(
            actor_user_id=1,
            sync_filters={
                "gmail_start_date": "2026-08-03",
                "gmail_end_date": "2026-08-03",
                "slack_start_date": "2026-08-25",
                "slack_end_date": "2026-08-25",
            },
        )

        with connect(self.db_path) as connection:
            candidate = connection.execute(
                """
                SELECT proposed_title, proposed_borrower_id, proposed_category, confidence
                FROM candidates
                WHERE proposed_title = 'Send Miles Roundhouse CIQ invite'
                """
            ).fetchone()

        self.assertEqual(result["candidates_created"], 1)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["proposed_borrower_id"], 4)
        self.assertEqual(candidate["proposed_category"], "Implementation")
        self.assertEqual(candidate["confidence"], "High")

    def test_slack_import_detects_roundhouse_borrower_lender_config_review(self) -> None:
        import_path = Path(self.db_path).with_name("slack_mainstreet_messages.json")
        import_path.write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "channel_id": "D08E9PMMSDR",
                            "ts": "1787845552.946549",
                            "thread_ts": "1787845552.946549",
                            "author_id": "U08CCHX0WTC",
                            "author_name": "Brian Camposano",
                            "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                            "borrower_name": "Roundhouse",
                            "permalink": "https://covenantiq-group.slack.com/archives/D08E9PMMSDR/p1787845552946549",
                            "text": (
                                "Probably worth watching the demo when you have time. "
                                "There are some configurations that may need updating "
                                "(assigning borrowers to lenders). I'm around today if helpful."
                            ),
                        }
                    ]
                }
            )
        )

        result = self.service.sync_mainstreet_intake(
            actor_user_id=1,
            sync_filters={
                "gmail_start_date": "2026-08-03",
                "gmail_end_date": "2026-08-03",
                "slack_start_date": "2026-08-27",
                "slack_end_date": "2026-08-27",
            },
        )

        with connect(self.db_path) as connection:
            candidate = connection.execute(
                """
                SELECT proposed_title, proposed_borrower_id, proposed_category, confidence
                FROM candidates
                WHERE proposed_title = 'Review Roundhouse borrower-to-lender configuration'
                """
            ).fetchone()

        self.assertEqual(result["candidates_created"], 1)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["proposed_borrower_id"], 4)
        self.assertEqual(candidate["proposed_category"], "Implementation")
        self.assertEqual(candidate["confidence"], "High")

    def test_slack_import_detects_new_mainstreet_borrower_action_items(self) -> None:
        import_path = Path(self.db_path).with_name("slack_mainstreet_messages.json")
        import_path.write_text(
            json.dumps(
                {
                    "messages": [
                        {
                            "channel_id": "D08E9PMMSDR",
                            "ts": "1787936343.678289",
                            "thread_ts": "1787936343.678289",
                            "author_id": "U08CCHX0WTC",
                            "author_name": "Brian Camposano",
                            "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                            "borrower_name": "All States Medical",
                            "permalink": "https://covenantiq-group.slack.com/archives/D08E9PMMSDR/p1787936343678289",
                            "text": "Assuming you have time, please focus on configuring the American States M.E.D. instance.",
                        },
                        {
                            "channel_id": "D08E9PMMSDR",
                            "ts": "1787950750.895699",
                            "thread_ts": "1787950750.895699",
                            "author_id": "U08CCHX0WTC",
                            "author_name": "Brian Camposano",
                            "author_identifier": "Brian Camposano \u2194 Rohit Vashistha",
                            "borrower_name": "American Wires",
                            "permalink": "https://covenantiq-group.slack.com/archives/D08E9PMMSDR/p1787950750895699",
                            "text": "Hi Rohit - I have downloaded and organized all of the American Wires files here.",
                        },
                    ]
                }
            )
        )

        result = self.service.sync_mainstreet_intake(
            actor_user_id=1,
            sync_filters={
                "gmail_start_date": "2026-08-03",
                "gmail_end_date": "2026-08-03",
                "slack_start_date": "2026-08-28",
                "slack_end_date": "2026-08-28",
            },
        )

        with connect(self.db_path) as connection:
            candidates = connection.execute(
                """
                SELECT candidates.proposed_title, borrowers.name AS borrower_name
                FROM candidates
                LEFT JOIN borrowers ON borrowers.id = candidates.proposed_borrower_id
                WHERE candidates.proposed_title IN (
                    'Configure All States Medical borrower instance',
                    'Review American Wires organized diligence files'
                )
                ORDER BY candidates.proposed_title
                """
            ).fetchall()

        self.assertEqual(result["candidates_created"], 2)
        self.assertEqual(
            [(row["proposed_title"], row["borrower_name"]) for row in candidates],
            [
                ("Configure All States Medical borrower instance", "All States Medical"),
                ("Review American Wires organized diligence files", "American Wires"),
            ],
        )

    def test_mainstreet_issues_include_issue_keys(self) -> None:
        self.service.save_ticket(
            None,
            self._ticket_input(title="Create MainStreet issue key sample"),
            actor_user_id=1,
        )
        issues = self.service.list_tickets({"customer": "1"})
        self.assertTrue(any(issue["issue_key"].startswith("MB-") for issue in issues))

    def test_borrower_update_and_delete_clear_references(self) -> None:
        self._sync_mainstreet()
        ticket_id = self.service.save_ticket(
            None,
            self._ticket_input(title="Track CultureWise borrower cleanup", borrower_id="2"),
            actor_user_id=1,
        )

        self.service.update_borrower(
            1,
            2,
            validate_borrower(
                {
                    "name": "CultureWise Holdings",
                    "external_reference_url": "https://example.test/culturewise",
                    "active": "1",
                }
            ),
            actor_user_id=1,
        )
        self.service.delete_borrower(1, 2, actor_user_id=1)

        with connect(self.db_path) as connection:
            borrower = connection.execute("SELECT id FROM borrowers WHERE id = 2").fetchone()
            ticket = connection.execute("SELECT borrower_id FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            candidate = connection.execute(
                "SELECT proposed_borrower_id FROM candidates WHERE proposed_title = 'Review CultureWise financial statement due-date change'"
            ).fetchone()

        self.assertIsNone(borrower)
        self.assertIsNone(ticket["borrower_id"])
        self.assertIsNone(candidate["proposed_borrower_id"])

    def test_malformed_filter_ids_do_not_crash_lists(self) -> None:
        self._sync_mainstreet()
        self.service.save_ticket(
            None,
            self._ticket_input(title="Create filter hardening sample"),
            actor_user_id=1,
        )

        self.assertEqual(self.service.list_customers(owner_id="not-a-user"), [])
        self.assertEqual(self.service.list_tickets({"customer": "not-a-customer"}), [])
        self.assertEqual(self.service.list_tickets({"owner": "not-an-owner"}), [])
        self.assertEqual(self.service.list_candidates({"customer": "not-a-customer"})["candidates"], [])
        self.assertEqual(self.service.list_follow_ups(customer_filter="not-a-customer"), [])
        self.assertEqual(self.service.list_follow_ups(owner_filter="not-an-owner"), [])
        self.assertEqual(self.service.get_weekly_review(customer_filter="not-a-customer")["metrics"]["overdue_tickets"], 0)
        self.assertEqual(self.service.get_weekly_review(owner_filter="not-an-owner")["metrics"]["follow_ups_due"], 0)


if __name__ == "__main__":
    unittest.main()
