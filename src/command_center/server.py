"""WSGI server and routing for the Command Center."""

from __future__ import annotations

from dataclasses import dataclass
from http import cookies
from pathlib import Path
import re
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode
from wsgiref.simple_server import make_server

from .services import CommandCenterService, NotFoundError
from .mainstreet_intake import mainstreet_today_iso
from .templates import (
    admin_page,
    borrower_onboarding_detail_page,
    borrower_onboarding_page,
    borrower_update_detail_page,
    borrower_updates_page,
    candidate_inbox_page,
    customer_detail_page,
    customers_page,
    error_page,
    follow_ups_page,
    login_page,
    ticket_detail_page,
    tickets_page,
    weekly_review_page,
)
from .validation import ValidationError, validate_borrower, validate_borrower_update, validate_contact, validate_customer, validate_ticket


STATIC_DIR = Path(__file__).with_name("static")


@dataclass
class Request:
    method: str
    path: str
    query: dict[str, str]
    form: dict[str, str]
    cookies: dict[str, str]
    user: dict[str, Any] | None = None


def _ticket_defaults() -> dict[str, str]:
    return {
        "title": "",
        "description": "",
        "customer_id": "",
        "borrower_id": "",
        "category": "",
        "owner_user_id": "",
        "status": "New",
        "priority": "Medium",
        "due_date": "",
        "waiting_on_type": "none",
        "waiting_on_contact_id": "",
        "waiting_on_text": "",
        "last_request_at": "",
        "next_follow_up_date": "",
        "next_action": "",
        "resolution_note": "",
    }


def _customer_defaults() -> dict[str, str]:
    return {
        "name": "",
        "account_owner_user_id": "",
        "lifecycle_stage": "Contracted",
        "health": "Not assessed",
        "health_note": "",
        "success_objectives": "",
        "risks": "",
        "next_meeting_at": "",
        "target_go_live_date": "",
        "renewal_date": "",
        "last_meaningful_touch_at": "",
        "archived": "0",
    }


def _borrower_update_defaults(user: dict[str, Any] | None = None) -> dict[str, str]:
    return {
        "title": "",
        "customer_id": "",
        "borrower_id": "",
        "update_type": "Reporting requirement",
        "status": "Proposed",
        "impact": "Medium",
        "owner_user_id": str(user["id"]) if user else "",
        "requested_by": "",
        "source_reference": "",
        "target_date": "",
        "completed_at": "",
        "summary": "",
        "next_step": "",
    }


def _ticket_to_form_values(ticket: dict[str, Any]) -> dict[str, str]:
    return {
        "title": ticket["title"] or "",
        "description": ticket["description"] or "",
        "customer_id": str(ticket["customer_id"] or ""),
        "borrower_id": str(ticket["borrower_id"] or ""),
        "category": ticket["category"] or "",
        "owner_user_id": str(ticket["owner_user_id"] or ""),
        "status": ticket["status"] or "",
        "priority": ticket["priority"] or "",
        "due_date": ticket["due_date"] or "",
        "waiting_on_type": ticket["waiting_on_type"] or "none",
        "waiting_on_contact_id": str(ticket["waiting_on_contact_id"] or ""),
        "waiting_on_text": ticket["waiting_on_text"] or "",
        "last_request_at": ticket["last_request_at"] or "",
        "next_follow_up_date": ticket["next_follow_up_date"] or "",
        "next_action": ticket["next_action"] or "",
        "resolution_note": ticket["resolution_note"] or "",
    }


def _customer_to_form_values(customer: dict[str, Any]) -> dict[str, str]:
    return {
        "name": customer["name"] or "",
        "account_owner_user_id": str(customer["account_owner_user_id"] or ""),
        "lifecycle_stage": customer["lifecycle_stage"] or "Contracted",
        "health": customer["health"] or "Not assessed",
        "health_note": customer["health_note"] or "",
        "success_objectives": customer["success_objectives"] or "",
        "risks": customer["risks"] or "",
        "next_meeting_at": customer["next_meeting_at"] or "",
        "target_go_live_date": customer["target_go_live_date"] or "",
        "renewal_date": customer["renewal_date"] or "",
        "last_meaningful_touch_at": customer["last_meaningful_touch_at"] or "",
        "archived": "1" if customer["archived_at"] else "0",
    }


def _borrower_update_to_form_values(update: dict[str, Any]) -> dict[str, str]:
    return {
        "title": update["title"] or "",
        "customer_id": str(update["customer_id"] or ""),
        "borrower_id": str(update["borrower_id"] or ""),
        "update_type": update["update_type"] or "",
        "status": update["status"] or "",
        "impact": update["impact"] or "",
        "owner_user_id": str(update["owner_user_id"] or ""),
        "requested_by": update["requested_by"] or "",
        "source_reference": update["source_reference"] or "",
        "target_date": update["target_date"] or "",
        "completed_at": update["completed_at"] or "",
        "summary": update["summary"] or "",
        "next_step": update["next_step"] or "",
    }


def _normalize_sync_filters(values: dict[str, str]) -> dict[str, str]:
    today = mainstreet_today_iso()
    defaults = {
        "gmail_start_date": today,
        "gmail_end_date": today,
        "slack_start_date": today,
        "slack_end_date": today,
    }
    normalized: dict[str, str] = {}
    for key, default in defaults.items():
        value = values.get(key, "").strip()
        normalized[key] = value if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else default

    for source in ("gmail", "slack"):
        start_key = f"{source}_start_date"
        end_key = f"{source}_end_date"
        if normalized[start_key] > normalized[end_key]:
            normalized[start_key], normalized[end_key] = normalized[end_key], normalized[start_key]
    return normalized


def _flatten(payload: dict[str, list[str]]) -> dict[str, str]:
    return {key: values[-1] for key, values in payload.items()}


def _request_from_environ(environ: dict[str, Any]) -> Request:
    query = _flatten(parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True))
    raw_cookie = environ.get("HTTP_COOKIE", "")
    jar = cookies.SimpleCookie()
    jar.load(raw_cookie)
    cookie_values = {key: morsel.value for key, morsel in jar.items()}

    form: dict[str, str] = {}
    if environ.get("REQUEST_METHOD", "GET").upper() == "POST":
        try:
            length = int(environ.get("CONTENT_LENGTH") or "0")
        except ValueError:
            length = 0
        body = environ["wsgi.input"].read(length).decode("utf-8")
        form = _flatten(parse_qs(body, keep_blank_values=True))

    return Request(
        method=environ.get("REQUEST_METHOD", "GET").upper(),
        path=environ.get("PATH_INFO", "/"),
        query=query,
        form=form,
        cookies=cookie_values,
    )


def _html(status: str, html: str, headers: list[tuple[str, str]] | None = None):
    payload = html.encode("utf-8")
    actual_headers = [("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(payload)))]
    if headers:
        actual_headers.extend(headers)
    return status, actual_headers, [payload]


def _redirect(location: str, headers: list[tuple[str, str]] | None = None):
    actual_headers = [("Location", location)]
    if headers:
        actual_headers.extend(headers)
    return "303 See Other", actual_headers, [b""]


def _sync_flash(result: dict[str, int]) -> str:
    return (
        "Refresh complete. "
        f"Reviewed {result['messages_examined']} messages, imported {result['messages_created']} new messages, "
        f"skipped {result['messages_existing']} already-seen messages, and created {result['candidates_created']} new intake items. "
        f"{result['unreviewed_candidates']} unreviewed item(s) are in the queue."
    )


def _cookie_header(name: str, value: str, *, max_age: int | None = None) -> tuple[str, str]:
    parts = [f"{name}={value}", "Path=/", "HttpOnly", "SameSite=Lax"]
    if max_age is not None:
        parts.append(f"Max-Age={max_age}")
    return "Set-Cookie", "; ".join(parts)


def _serve_static(path: str):
    target = (STATIC_DIR / path.replace("/static/", "", 1)).resolve()
    if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
        return _html("404 Not Found", error_page("Not Found", "Static file not found."))

    if target.suffix == ".css":
        content_type = "text/css; charset=utf-8"
    elif target.suffix == ".js":
        content_type = "application/javascript; charset=utf-8"
    else:
        content_type = "application/octet-stream"
    payload = target.read_bytes()
    return "200 OK", [("Content-Type", content_type), ("Content-Length", str(len(payload)))], [payload]


def _forbidden(user: dict[str, Any], nav_counts: dict[str, int]):
    return _html("403 Forbidden", error_page("Forbidden", "You do not have permission for that action.", user, nav_counts))


class CommandCenterApp:
    def __init__(self, db_path: str):
        self.service = CommandCenterService(db_path)

    def __call__(self, environ: dict[str, Any], start_response: Callable[..., Any]):
        request = _request_from_environ(environ)
        try:
            status, headers, body = self.dispatch(request)
        except NotFoundError as exc:
            user = self.service.get_user_for_session(request.cookies.get("session"))
            nav_counts = self.service.get_nav_counts() if user else {}
            status, headers, body = _html("404 Not Found", error_page("Not Found", str(exc), user, nav_counts))
        except Exception as exc:  # pragma: no cover - exercised in manual review
            user = self.service.get_user_for_session(request.cookies.get("session"))
            nav_counts = self.service.get_nav_counts() if user else {}
            status, headers, body = _html("500 Internal Server Error", error_page("Unexpected error", str(exc), user, nav_counts))
        start_response(status, headers)
        return body

    def dispatch(self, request: Request):
        if request.path.startswith("/static/"):
            return _serve_static(request.path)

        if request.path == "/login":
            if request.method in {"GET", "HEAD"}:
                return _html("200 OK", login_page())
            return self._handle_login(request)

        request.user = self.service.get_user_for_session(request.cookies.get("session"))
        if request.user is None:
            return _redirect("/login")

        nav_counts = self.service.get_nav_counts()

        if request.method == "POST":
            if request.form.get("csrf_token") != request.user["csrf_token"]:
                return _html("403 Forbidden", error_page("Forbidden", "CSRF validation failed.", request.user, nav_counts))

        if request.path == "/":
            return _redirect("/weekly-review")
        if request.path == "/logout" and request.method == "POST":
            self.service.delete_session(request.cookies.get("session", ""))
            return _redirect("/login", headers=[_cookie_header("session", "expired", max_age=0)])
        if request.path == "/weekly-review" and request.method == "GET":
            return self._weekly_review(request, nav_counts)
        if request.path in {"/candidates", "/intake"} and request.method == "GET":
            return self._candidates(request, nav_counts)
        if request.path == "/intake/sync" and request.method == "POST":
            return self._sync_intake(request, nav_counts)
        if request.path in {"/tickets", "/issues"} and request.method == "GET":
            return self._tickets(request, nav_counts)
        if request.path in {"/tickets/new", "/issues/new"} and request.method == "GET":
            return self._new_ticket(request, nav_counts)
        if request.path in {"/tickets/create", "/issues/create"} and request.method == "POST":
            return self._create_ticket(request, nav_counts)
        if request.path == "/borrower-updates" and request.method == "GET":
            return self._borrower_updates(request, nav_counts)
        if request.path == "/borrower-onboarding" and request.method == "GET":
            return self._borrower_onboarding(request, nav_counts)
        if request.path == "/borrower-updates/new" and request.method == "GET":
            return self._new_borrower_update(request, nav_counts)
        if request.path == "/borrower-updates/create" and request.method == "POST":
            return self._create_borrower_update(request, nav_counts)
        if request.path == "/customers" and request.method == "GET":
            return self._customers(request, nav_counts)
        if request.path == "/customers/new" and request.method == "GET":
            return self._new_customer(request, nav_counts)
        if request.path == "/customers/create" and request.method == "POST":
            return self._create_customer(request, nav_counts)
        if request.path == "/follow-ups" and request.method == "GET":
            return self._follow_ups(request, nav_counts)
        if request.path == "/admin" and request.method == "GET":
            return self._admin(request, nav_counts)
        if request.path == "/admin/refresh" and request.method == "POST":
            return self._admin_refresh(request, nav_counts)
        if request.path == "/export/tickets.csv" and request.method == "GET":
            return self._export_tickets()

        candidate_match = re.fullmatch(r"/(?:candidates|intake)/(\d+)/(approve|merge|dismiss|informational)", request.path)
        if candidate_match and request.method == "POST":
            candidate_id = int(candidate_match.group(1))
            action = candidate_match.group(2)
            if action == "approve":
                return self._approve_candidate(request, candidate_id, nav_counts)
            if action == "merge":
                return self._merge_candidate(request, candidate_id, nav_counts)
            if action == "dismiss":
                return self._dismiss_candidate(request, candidate_id, nav_counts)
            return self._mark_informational(request, candidate_id, nav_counts)

        ticket_match = re.fullmatch(r"/(?:tickets|issues)/(\d+)", request.path)
        if ticket_match and request.method == "GET":
            return self._ticket_detail(request, int(ticket_match.group(1)), nav_counts)

        ticket_update_match = re.fullmatch(r"/(?:tickets|issues)/(\d+)/(update|notes)", request.path)
        if ticket_update_match and request.method == "POST":
            ticket_id = int(ticket_update_match.group(1))
            action = ticket_update_match.group(2)
            if action == "update":
                return self._update_ticket(request, ticket_id, nav_counts)
            return self._add_note(request, ticket_id, nav_counts)

        borrower_update_match = re.fullmatch(r"/borrower-updates/(\d+)", request.path)
        if borrower_update_match and request.method == "GET":
            return self._borrower_update_detail(request, int(borrower_update_match.group(1)), nav_counts)

        borrower_update_action_match = re.fullmatch(r"/borrower-updates/(\d+)/update", request.path)
        if borrower_update_action_match and request.method == "POST":
            return self._update_borrower_update(request, int(borrower_update_action_match.group(1)), nav_counts)

        onboarding_action_match = re.fullmatch(r"/borrower-onboarding/(\d+)/update", request.path)
        if onboarding_action_match and request.method == "POST":
            return self._update_borrower_onboarding(request, int(onboarding_action_match.group(1)), nav_counts)

        onboarding_email_match = re.fullmatch(r"/borrower-onboarding/(\d+)/email-context", request.path)
        if onboarding_email_match and request.method == "POST":
            return self._update_borrower_email_context(request, int(onboarding_email_match.group(1)), nav_counts)

        onboarding_items_match = re.fullmatch(r"/borrower-onboarding/(\d+)/items", request.path)
        if onboarding_items_match and request.method == "POST":
            return self._update_borrower_onboarding_items(request, int(onboarding_items_match.group(1)), nav_counts)

        onboarding_detail_match = re.fullmatch(r"/borrower-onboarding/(\d+)", request.path)
        if onboarding_detail_match and request.method == "GET":
            return self._borrower_onboarding_detail(request, int(onboarding_detail_match.group(1)), nav_counts)

        customer_match = re.fullmatch(r"/customers/(\d+)", request.path)
        if customer_match and request.method == "GET":
            return self._customer_detail(request, int(customer_match.group(1)), nav_counts)

        customer_action_match = re.fullmatch(r"/customers/(\d+)/(update|contacts|borrowers)", request.path)
        if customer_action_match and request.method == "POST":
            customer_id = int(customer_action_match.group(1))
            action = customer_action_match.group(2)
            if action == "update":
                return self._update_customer(request, customer_id, nav_counts)
            if action == "contacts":
                return self._add_contact(request, customer_id, nav_counts)
            return self._add_borrower(request, customer_id, nav_counts)

        borrower_action_match = re.fullmatch(r"/customers/(\d+)/borrowers/(\d+)/(update|delete)", request.path)
        if borrower_action_match and request.method == "POST":
            customer_id = int(borrower_action_match.group(1))
            borrower_id = int(borrower_action_match.group(2))
            action = borrower_action_match.group(3)
            if action == "update":
                return self._update_borrower(request, customer_id, borrower_id, nav_counts)
            return self._delete_borrower(request, customer_id, borrower_id, nav_counts)

        return _html("404 Not Found", error_page("Not Found", "That page does not exist.", request.user, nav_counts))

    def _require_editor(self, user: dict[str, Any], nav_counts: dict[str, int]):
        if user["role"] not in {"Admin", "Member"}:
            return _forbidden(user, nav_counts)
        return None

    def _handle_login(self, request: Request):
        user = self.service.authenticate(request.form.get("email", "").strip(), request.form.get("password", ""))
        if not user:
            return _html("401 Unauthorized", login_page("Email or password did not match a configured workspace account.", request.form.get("email", "")))
        session_token, _csrf = self.service.create_session(user["id"])
        return _redirect("/weekly-review", headers=[_cookie_header("session", session_token)])

    def _weekly_review(self, request: Request, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        review = self.service.get_weekly_review(request.query.get("customer", ""), request.query.get("owner", ""))
        return _html(
            "200 OK",
            weekly_review_page(
                review,
                reference_data,
                request.query,
                request.user,
                nav_counts,
                flash=request.query.get("flash", ""),
            ),
        )

    def _candidates(self, request: Request, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        filters = {**{"review_status": request.query.get("review_status", "Unreviewed")}, **request.query}
        payload = self.service.list_candidates(filters)
        if payload["selected_candidate"]:
            payload["selected_candidate_defaults"] = self.service.get_candidate_defaults(payload["selected_candidate"])
        return _html(
            "200 OK",
            candidate_inbox_page(payload, reference_data, filters, request.user, nav_counts, flash=request.query.get("flash", "")),
        )

    def _sync_intake(self, request: Request, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        sync_filters = _normalize_sync_filters(request.form)
        result = self.service.sync_mainstreet_intake(request.user["id"], sync_filters)
        flash = _sync_flash(result)
        return _redirect(f"/intake?{urlencode({**sync_filters, 'flash': flash, 'review_status': 'Unreviewed'})}")

    def _admin_refresh(self, request: Request, nav_counts: dict[str, int]):
        if request.user["role"] != "Admin":
            return _forbidden(request.user, nav_counts)
        sync_filters = _normalize_sync_filters(request.form)
        result = self.service.sync_mainstreet_intake(request.user["id"], sync_filters)
        flash = _sync_flash(result)
        return _redirect(f"/admin?{urlencode({**sync_filters, 'flash': flash})}")

    def _approve_candidate(self, request: Request, candidate_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        filters = {"selected": str(candidate_id), "review_status": "Unreviewed"}
        try:
            data = validate_ticket(request.form)
        except ValidationError as exc:
            payload = self.service.list_candidates(filters)
            payload["selected_candidate_defaults"] = self.service.get_candidate_defaults(payload["selected_candidate"])
            return _html(
                "422 Unprocessable Entity",
                candidate_inbox_page(payload, reference_data, filters, request.user, nav_counts, form_values=request.form, form_errors=exc.errors),
            )
        ticket_id = self.service.approve_candidate(candidate_id, data, request.user["id"])
        return _redirect(f"/issues/{ticket_id}?{urlencode({'flash': 'Conversation approved and converted into an issue.'})}")

    def _merge_candidate(self, request: Request, candidate_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        ticket_id = request.form.get("ticket_id", "").strip()
        if not ticket_id.isdigit():
            return _redirect(f"/intake?{urlencode({'selected': candidate_id, 'review_status': 'Unreviewed', 'flash': 'Choose an existing issue before linking.'})}")
        self.service.merge_candidate(candidate_id, int(ticket_id), request.user["id"])
        return _redirect(f"/intake?{urlencode({'flash': 'Conversation linked to the selected issue.', 'review_status': 'Unreviewed'})}")

    def _dismiss_candidate(self, request: Request, candidate_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reason = request.form.get("reason", "").strip()
        try:
            self.service.dismiss_candidate(candidate_id, reason, request.user["id"])
        except ValueError:
            return _redirect(f"/intake?{urlencode({'selected': candidate_id, 'review_status': 'Unreviewed', 'flash': 'Choose a valid no-issue reason.'})}")
        return _redirect(f"/intake?{urlencode({'flash': 'Conversation marked as no issue needed.', 'review_status': 'Unreviewed'})}")

    def _mark_informational(self, request: Request, candidate_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        self.service.mark_candidate_informational(candidate_id, request.user["id"])
        return _redirect(f"/intake?{urlencode({'flash': 'Conversation kept as informational context.', 'review_status': 'Unreviewed'})}")

    def _tickets(self, request: Request, nav_counts: dict[str, int]):
        view_mode = request.query.get("view", "kanban")
        if view_mode not in {"list", "kanban"}:
            view_mode = "kanban"
        reference_data = self.service.get_reference_data()
        tickets = self.service.list_tickets(request.query)
        return _html(
            "200 OK",
            tickets_page(tickets, reference_data, request.query, view_mode, request.user, nav_counts, flash=request.query.get("flash", "")),
        )

    def _new_ticket(self, request: Request, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        return _html(
            "200 OK",
            ticket_detail_page(
                None,
                reference_data,
                request.user,
                nav_counts,
                form_values=_ticket_defaults(),
                is_new=True,
                flash=request.query.get("flash", ""),
            ),
        )

    def _create_ticket(self, request: Request, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        try:
            data = validate_ticket(request.form)
        except ValidationError as exc:
            return _html(
                "422 Unprocessable Entity",
                ticket_detail_page(None, reference_data, request.user, nav_counts, form_values=request.form, form_errors=exc.errors, is_new=True),
            )
        ticket_id = self.service.save_ticket(None, data, request.user["id"])
        return _redirect(f"/issues/{ticket_id}?{urlencode({'flash': 'Issue created.'})}")

    def _borrower_updates(self, request: Request, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        updates = self.service.list_borrower_updates(request.query)
        return _html(
            "200 OK",
            borrower_updates_page(updates, reference_data, request.query, request.user, nav_counts, flash=request.query.get("flash", "")),
        )

    def _borrower_onboarding(self, request: Request, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        dashboard = self.service.get_borrower_onboarding_dashboard(request.query)
        return _html(
            "200 OK",
            borrower_onboarding_page(
                dashboard,
                reference_data,
                request.query,
                request.user,
                nav_counts,
                flash=request.query.get("flash", ""),
            ),
        )

    def _borrower_onboarding_detail(self, request: Request, borrower_id: int, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        borrower = self.service.get_borrower_onboarding_detail(borrower_id)
        return _html(
            "200 OK",
            borrower_onboarding_detail_page(
                borrower,
                reference_data,
                request.user,
                nav_counts,
                flash=request.query.get("flash", ""),
            ),
        )

    def _update_borrower_onboarding(self, request: Request, borrower_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        owner_value = request.form.get("owner_user_id", "").strip()
        owner_user_id = int(owner_value) if owner_value.isdigit() else None
        target_date = request.form.get("target_date", "").strip() or None
        if target_date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
            return _redirect(
                f"/borrower-onboarding?{urlencode({'flash': 'Choose a valid target go-live date.'})}"
            )
        try:
            self.service.update_borrower_onboarding(
                borrower_id,
                status=request.form.get("status", "").strip(),
                owner_user_id=owner_user_id,
                target_date=target_date,
                next_step=request.form.get("next_step", "").strip(),
                actor_user_id=request.user["id"],
                reporting_mode=request.form.get("reporting_mode", "").strip(),
                next_submission=request.form.get("next_submission", "").strip(),
                next_submission_date=request.form.get("next_submission_date", "").strip() or None,
                accounting_system=request.form.get("accounting_system", "").strip(),
                commentary=request.form.get("customer_success_commentary", "").strip(),
            )
        except ValueError as exc:
            return _redirect(f"/borrower-onboarding?{urlencode({'flash': str(exc)})}")
        return_to = request.form.get("return_to", "").strip()
        destination = f"/borrower-onboarding/{borrower_id}" if return_to == f"/borrower-onboarding/{borrower_id}" else "/borrower-onboarding"
        return _redirect(f"{destination}?{urlencode({'flash': 'Borrower onboarding status saved.'})}")

    def _update_borrower_email_context(self, request: Request, borrower_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        self.service.update_borrower_email_context(
            borrower_id,
            email_context=request.form.get("email_context", ""),
            actor_user_id=request.user["id"],
        )
        return _redirect(
            f"/borrower-onboarding/{borrower_id}?{urlencode({'flash': 'Email context saved.'})}"
        )

    def _update_borrower_onboarding_items(self, request: Request, borrower_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        updates: dict[int, dict[str, str]] = {}
        for key, value in request.form.items():
            match = re.fullmatch(r"status_(\d+)", key)
            if not match:
                continue
            item_id = int(match.group(1))
            updates[item_id] = {
                "status": value,
                "note": request.form.get(f"note_{item_id}", ""),
            }
        try:
            self.service.update_borrower_onboarding_items(
                borrower_id,
                updates=updates,
                actor_user_id=request.user["id"],
            )
        except ValueError as exc:
            return _redirect(f"/borrower-onboarding/{borrower_id}?{urlencode({'flash': str(exc)})}")
        return _redirect(
            f"/borrower-onboarding/{borrower_id}?{urlencode({'flash': 'Checklist saved.'})}"
        )

    def _new_borrower_update(self, request: Request, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        return _html(
            "200 OK",
            borrower_update_detail_page(
                None,
                reference_data,
                request.user,
                nav_counts,
                form_values=_borrower_update_defaults(request.user),
                is_new=True,
                flash=request.query.get("flash", ""),
            ),
        )

    def _create_borrower_update(self, request: Request, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        try:
            data = validate_borrower_update(request.form)
        except ValidationError as exc:
            return _html(
                "422 Unprocessable Entity",
                borrower_update_detail_page(
                    None,
                    reference_data,
                    request.user,
                    nav_counts,
                    form_values=request.form,
                    form_errors=exc.errors,
                    is_new=True,
                ),
            )
        update_id = self.service.save_borrower_update(None, data, request.user["id"])
        return _redirect(f"/borrower-updates/{update_id}?{urlencode({'flash': 'Borrower update created.'})}")

    def _borrower_update_detail(self, request: Request, update_id: int, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        update = self.service.get_borrower_update_detail(update_id)
        return _html(
            "200 OK",
            borrower_update_detail_page(
                update,
                reference_data,
                request.user,
                nav_counts,
                form_values=_borrower_update_to_form_values(update),
                flash=request.query.get("flash", ""),
            ),
        )

    def _update_borrower_update(self, request: Request, update_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        update = self.service.get_borrower_update_detail(update_id)
        try:
            data = validate_borrower_update(request.form)
        except ValidationError as exc:
            return _html(
                "422 Unprocessable Entity",
                borrower_update_detail_page(
                    update,
                    reference_data,
                    request.user,
                    nav_counts,
                    form_values=request.form,
                    form_errors=exc.errors,
                ),
            )
        self.service.save_borrower_update(update_id, data, request.user["id"])
        return _redirect(f"/borrower-updates/{update_id}?{urlencode({'flash': 'Borrower update saved.'})}")

    def _ticket_detail(self, request: Request, ticket_id: int, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        detail = self.service.get_ticket_detail(ticket_id)
        return _html(
            "200 OK",
            ticket_detail_page(
                detail,
                reference_data,
                request.user,
                nav_counts,
                form_values=_ticket_to_form_values(detail["ticket"]),
                flash=request.query.get("flash", ""),
            ),
        )

    def _update_ticket(self, request: Request, ticket_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        try:
            data = validate_ticket(request.form)
        except ValidationError as exc:
            detail = self.service.get_ticket_detail(ticket_id)
            return _html(
                "422 Unprocessable Entity",
                ticket_detail_page(detail, reference_data, request.user, nav_counts, form_values=request.form, form_errors=exc.errors),
            )
        self.service.save_ticket(ticket_id, data, request.user["id"])
        return _redirect(f"/issues/{ticket_id}?{urlencode({'flash': 'Issue updated.'})}")

    def _add_note(self, request: Request, ticket_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        detail = self.service.get_ticket_detail(ticket_id)
        body = request.form.get("body", "").strip()
        if not body:
            return _html(
                "422 Unprocessable Entity",
                ticket_detail_page(detail, reference_data, request.user, nav_counts, form_values=_ticket_to_form_values(detail["ticket"]), note_error="Note body is required."),
            )
        self.service.add_ticket_note(ticket_id, body, request.user["id"])
        return _redirect(f"/issues/{ticket_id}?{urlencode({'flash': 'Note added.'})}")

    def _customers(self, request: Request, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        customers = self.service.list_customers(request.query.get("owner", ""), request.query.get("health", ""))
        return _html(
            "200 OK",
            customers_page(customers, reference_data, request.query, request.user, nav_counts, flash=request.query.get("flash", "")),
        )

    def _new_customer(self, request: Request, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        return _html(
            "200 OK",
            customer_detail_page(
                None,
                reference_data,
                request.user,
                nav_counts,
                form_values=_customer_defaults(),
                is_new=True,
                flash=request.query.get("flash", ""),
            ),
        )

    def _create_customer(self, request: Request, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        try:
            data = validate_customer(request.form)
        except ValidationError as exc:
            return _html(
                "422 Unprocessable Entity",
                customer_detail_page(None, reference_data, request.user, nav_counts, form_values=request.form, form_errors=exc.errors, is_new=True),
            )
        customer_id = self.service.save_customer(None, data, request.user["id"])
        return _redirect(f"/customers/{customer_id}?{urlencode({'flash': 'Customer created.'})}")

    def _customer_detail(self, request: Request, customer_id: int, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        detail = self.service.get_customer_detail(customer_id)
        return _html(
            "200 OK",
            customer_detail_page(
                detail,
                reference_data,
                request.user,
                nav_counts,
                form_values=_customer_to_form_values(detail["customer"]),
                flash=request.query.get("flash", ""),
            ),
        )

    def _update_customer(self, request: Request, customer_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        detail = self.service.get_customer_detail(customer_id)
        try:
            data = validate_customer(request.form)
        except ValidationError as exc:
            return _html(
                "422 Unprocessable Entity",
                customer_detail_page(detail, reference_data, request.user, nav_counts, form_values=request.form, form_errors=exc.errors),
            )
        self.service.save_customer(customer_id, data, request.user["id"])
        return _redirect(f"/customers/{customer_id}?{urlencode({'flash': 'Customer updated.'})}")

    def _add_contact(self, request: Request, customer_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        detail = self.service.get_customer_detail(customer_id)
        try:
            data = validate_contact(request.form)
        except ValidationError as exc:
            return _html(
                "422 Unprocessable Entity",
                customer_detail_page(detail, reference_data, request.user, nav_counts, form_values=_customer_to_form_values(detail["customer"]), contact_errors=exc.errors),
            )
        self.service.add_contact(customer_id, data, request.user["id"])
        return _redirect(f"/customers/{customer_id}?{urlencode({'flash': 'Contact added.'})}")

    def _add_borrower(self, request: Request, customer_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        detail = self.service.get_customer_detail(customer_id)
        try:
            data = validate_borrower(request.form)
        except ValidationError as exc:
            return _html(
                "422 Unprocessable Entity",
                customer_detail_page(detail, reference_data, request.user, nav_counts, form_values=_customer_to_form_values(detail["customer"]), borrower_errors=exc.errors),
            )
        self.service.add_borrower(customer_id, data, request.user["id"])
        return _redirect(f"/customers/{customer_id}?{urlencode({'flash': 'Borrower added.'})}")

    def _update_borrower(self, request: Request, customer_id: int, borrower_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        reference_data = self.service.get_reference_data()
        detail = self.service.get_customer_detail(customer_id)
        try:
            data = validate_borrower(request.form)
        except ValidationError as exc:
            return _html(
                "400 Bad Request",
                customer_detail_page(
                    detail,
                    reference_data,
                    request.user,
                    nav_counts,
                    form_values=_customer_to_form_values(detail["customer"]),
                    borrower_errors=exc.errors,
                ),
            )
        self.service.update_borrower(customer_id, borrower_id, data, request.user["id"])
        return _redirect(f"/customers/{customer_id}?{urlencode({'flash': 'Borrower updated.'})}")

    def _delete_borrower(self, request: Request, customer_id: int, borrower_id: int, nav_counts: dict[str, int]):
        permission = self._require_editor(request.user, nav_counts)
        if permission:
            return permission
        self.service.delete_borrower(customer_id, borrower_id, request.user["id"])
        return _redirect(f"/customers/{customer_id}?{urlencode({'flash': 'Borrower deleted.'})}")

    def _follow_ups(self, request: Request, nav_counts: dict[str, int]):
        reference_data = self.service.get_reference_data()
        follow_ups = self.service.list_follow_ups(request.query.get("customer", ""), request.query.get("owner", ""))
        return _html(
            "200 OK",
            follow_ups_page(follow_ups, reference_data, request.query, request.user, nav_counts, flash=request.query.get("flash", "")),
        )

    def _admin(self, request: Request, nav_counts: dict[str, int]):
        if request.user["role"] != "Admin":
            return _forbidden(request.user, nav_counts)
        summary = self.service.get_admin_summary()
        return _html("200 OK", admin_page(summary, request.user, nav_counts, filters=request.query, flash=request.query.get("flash", "")))

    def _export_tickets(self):
        payload = self.service.export_tickets_csv().encode("utf-8")
        return "200 OK", [
            ("Content-Type", "text/csv; charset=utf-8"),
            ("Content-Disposition", 'attachment; filename="tickets.csv"'),
            ("Content-Length", str(len(payload))),
        ], [payload]


def serve(app: CommandCenterApp, host: str, port: int) -> None:
    with make_server(host, port, app) as httpd:
        print(f"Serving CovenantIQ Customer Success Command Center at http://{host}:{port}")
        httpd.serve_forever()
