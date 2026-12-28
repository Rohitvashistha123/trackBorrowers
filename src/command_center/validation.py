"""Typed request validation for form payloads."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re
from typing import Mapping

from . import constants


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ValidationError(Exception):
    """Raised when a form payload is invalid."""

    def __init__(self, errors: dict[str, str]):
        super().__init__("Invalid input")
        self.errors = errors


def _value(payload: Mapping[str, str], key: str) -> str:
    return payload.get(key, "").strip()


def _optional_int(value: str) -> int | None:
    if not value:
        return None
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError("Must be a whole number.") from exc
    if parsed <= 0:
        raise ValueError("Must be a positive identifier.")
    return parsed


def _optional_date(value: str) -> str | None:
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Must be a valid ISO date.") from exc
    return parsed.isoformat()


@dataclass(slots=True)
class TicketInput:
    title: str
    description: str
    customer_id: int
    borrower_id: int | None
    category: str
    owner_user_id: int
    status: str
    priority: str
    due_date: str | None
    waiting_on_type: str
    waiting_on_contact_id: int | None
    waiting_on_text: str
    last_request_at: str | None
    next_follow_up_date: str | None
    next_action: str
    resolution_note: str


@dataclass(slots=True)
class CustomerInput:
    name: str
    account_owner_user_id: int
    lifecycle_stage: str
    health: str
    health_note: str
    success_objectives: str
    risks: str
    next_meeting_at: str | None
    target_go_live_date: str | None
    renewal_date: str | None
    last_meaningful_touch_at: str | None
    archived: bool


@dataclass(slots=True)
class ContactInput:
    name: str
    email: str
    role_or_title: str
    approved_for_gmail_ingestion: bool
    active: bool


@dataclass(slots=True)
class BorrowerInput:
    name: str
    external_reference_url: str
    active: bool


@dataclass(slots=True)
class BorrowerUpdateInput:
    title: str
    customer_id: int
    borrower_id: int | None
    update_type: str
    status: str
    impact: str
    owner_user_id: int
    requested_by: str
    source_reference: str
    target_date: str | None
    completed_at: str | None
    summary: str
    next_step: str


def validate_ticket(payload: Mapping[str, str]) -> TicketInput:
    errors: dict[str, str] = {}
    title = _value(payload, "title")
    description = _value(payload, "description")
    category = _value(payload, "category")
    status = _value(payload, "status")
    priority = _value(payload, "priority")
    waiting_on_type = _value(payload, "waiting_on_type") or "none"
    waiting_on_text = _value(payload, "waiting_on_text")
    next_action = _value(payload, "next_action")
    resolution_note = _value(payload, "resolution_note")

    if not title:
        errors["title"] = "Title is required."
    if category not in constants.CATEGORIES:
        errors["category"] = "Choose a valid category."
    if status not in constants.STATUSES:
        errors["status"] = "Choose a valid status."
    if priority not in constants.PRIORITIES:
        errors["priority"] = "Choose a valid priority."
    if waiting_on_type not in constants.WAITING_ON_TYPES:
        errors["waiting_on_type"] = "Choose a valid dependency."

    try:
        customer_id = _optional_int(_value(payload, "customer_id"))
        if customer_id is None:
            errors["customer_id"] = "Customer is required."
    except ValueError as exc:
        errors["customer_id"] = str(exc)
        customer_id = None

    try:
        owner_user_id = _optional_int(_value(payload, "owner_user_id"))
        if owner_user_id is None:
            errors["owner_user_id"] = "Owner is required."
    except ValueError as exc:
        errors["owner_user_id"] = str(exc)
        owner_user_id = None

    try:
        borrower_id = _optional_int(_value(payload, "borrower_id"))
    except ValueError as exc:
        errors["borrower_id"] = str(exc)
        borrower_id = None

    try:
        waiting_on_contact_id = _optional_int(_value(payload, "waiting_on_contact_id"))
    except ValueError as exc:
        errors["waiting_on_contact_id"] = str(exc)
        waiting_on_contact_id = None

    try:
        due_date = _optional_date(_value(payload, "due_date"))
    except ValueError as exc:
        errors["due_date"] = str(exc)
        due_date = None

    try:
        last_request_at = _optional_date(_value(payload, "last_request_at"))
    except ValueError as exc:
        errors["last_request_at"] = str(exc)
        last_request_at = None

    try:
        next_follow_up_date = _optional_date(_value(payload, "next_follow_up_date"))
    except ValueError as exc:
        errors["next_follow_up_date"] = str(exc)
        next_follow_up_date = None

    if waiting_on_type == "contact" and waiting_on_contact_id is None:
        errors["waiting_on_contact_id"] = "Select a contact when waiting on a specific person."
    if waiting_on_type != "none" and not waiting_on_text and waiting_on_contact_id is None:
        errors["waiting_on_text"] = "Describe the dependency or choose a contact."
    if not next_action and not next_follow_up_date:
        errors["next_action"] = "Provide a next action or a next follow-up date."

    if errors:
        raise ValidationError(errors)

    return TicketInput(
        title=title,
        description=description,
        customer_id=customer_id,
        borrower_id=borrower_id,
        category=category,
        owner_user_id=owner_user_id,
        status=status,
        priority=priority,
        due_date=due_date,
        waiting_on_type=waiting_on_type,
        waiting_on_contact_id=waiting_on_contact_id,
        waiting_on_text=waiting_on_text,
        last_request_at=last_request_at,
        next_follow_up_date=next_follow_up_date,
        next_action=next_action,
        resolution_note=resolution_note,
    )


def validate_customer(payload: Mapping[str, str]) -> CustomerInput:
    errors: dict[str, str] = {}
    name = _value(payload, "name")
    lifecycle_stage = _value(payload, "lifecycle_stage")
    health = _value(payload, "health")
    health_note = _value(payload, "health_note")
    success_objectives = _value(payload, "success_objectives")
    risks = _value(payload, "risks")
    archived = _value(payload, "archived") == "1"

    if not name:
        errors["name"] = "Customer name is required."
    if lifecycle_stage not in constants.LIFECYCLE_STAGES:
        errors["lifecycle_stage"] = "Choose a valid lifecycle stage."
    if health not in constants.HEALTH_OPTIONS:
        errors["health"] = "Choose a valid health value."

    try:
        account_owner_user_id = _optional_int(_value(payload, "account_owner_user_id"))
        if account_owner_user_id is None:
            errors["account_owner_user_id"] = "Choose an account owner."
    except ValueError as exc:
        errors["account_owner_user_id"] = str(exc)
        account_owner_user_id = None

    try:
        next_meeting_at = _optional_date(_value(payload, "next_meeting_at"))
    except ValueError as exc:
        errors["next_meeting_at"] = str(exc)
        next_meeting_at = None

    try:
        target_go_live_date = _optional_date(_value(payload, "target_go_live_date"))
    except ValueError as exc:
        errors["target_go_live_date"] = str(exc)
        target_go_live_date = None

    try:
        renewal_date = _optional_date(_value(payload, "renewal_date"))
    except ValueError as exc:
        errors["renewal_date"] = str(exc)
        renewal_date = None

    try:
        last_meaningful_touch_at = _optional_date(_value(payload, "last_meaningful_touch_at"))
    except ValueError as exc:
        errors["last_meaningful_touch_at"] = str(exc)
        last_meaningful_touch_at = None

    if errors:
        raise ValidationError(errors)

    return CustomerInput(
        name=name,
        account_owner_user_id=account_owner_user_id,
        lifecycle_stage=lifecycle_stage,
        health=health,
        health_note=health_note,
        success_objectives=success_objectives,
        risks=risks,
        next_meeting_at=next_meeting_at,
        target_go_live_date=target_go_live_date,
        renewal_date=renewal_date,
        last_meaningful_touch_at=last_meaningful_touch_at,
        archived=archived,
    )


def validate_contact(payload: Mapping[str, str]) -> ContactInput:
    errors: dict[str, str] = {}
    name = _value(payload, "name")
    email = _value(payload, "email")
    role_or_title = _value(payload, "role_or_title")

    if not name:
        errors["name"] = "Contact name is required."
    if not EMAIL_RE.match(email):
        errors["email"] = "Provide a valid email address."

    if errors:
        raise ValidationError(errors)

    return ContactInput(
        name=name,
        email=email.lower(),
        role_or_title=role_or_title,
        approved_for_gmail_ingestion=_value(payload, "approved_for_gmail_ingestion") == "1",
        active=_value(payload, "active") != "0",
    )


def validate_borrower(payload: Mapping[str, str]) -> BorrowerInput:
    errors: dict[str, str] = {}
    name = _value(payload, "name")
    external_reference_url = _value(payload, "external_reference_url")
    if not name:
        errors["name"] = "Borrower name is required."

    if errors:
        raise ValidationError(errors)

    return BorrowerInput(
        name=name,
        external_reference_url=external_reference_url,
        active=_value(payload, "active") != "0",
    )


def validate_borrower_update(payload: Mapping[str, str]) -> BorrowerUpdateInput:
    errors: dict[str, str] = {}
    title = _value(payload, "title")
    update_type = _value(payload, "update_type")
    status = _value(payload, "status")
    impact = _value(payload, "impact")
    requested_by = _value(payload, "requested_by")
    source_reference = _value(payload, "source_reference")
    summary = _value(payload, "summary")
    next_step = _value(payload, "next_step")

    if not title:
        errors["title"] = "Title is required."
    if update_type not in constants.BORROWER_UPDATE_TYPES:
        errors["update_type"] = "Choose a valid update type."
    if status not in constants.BORROWER_UPDATE_STATUSES:
        errors["status"] = "Choose a valid status."
    if impact not in constants.BORROWER_UPDATE_IMPACTS:
        errors["impact"] = "Choose a valid impact."

    try:
        customer_id = _optional_int(_value(payload, "customer_id"))
        if customer_id is None:
            errors["customer_id"] = "Customer is required."
    except ValueError as exc:
        errors["customer_id"] = str(exc)
        customer_id = None

    try:
        borrower_id = _optional_int(_value(payload, "borrower_id"))
    except ValueError as exc:
        errors["borrower_id"] = str(exc)
        borrower_id = None

    try:
        owner_user_id = _optional_int(_value(payload, "owner_user_id"))
        if owner_user_id is None:
            errors["owner_user_id"] = "Owner is required."
    except ValueError as exc:
        errors["owner_user_id"] = str(exc)
        owner_user_id = None

    try:
        target_date = _optional_date(_value(payload, "target_date"))
    except ValueError as exc:
        errors["target_date"] = str(exc)
        target_date = None

    try:
        completed_at = _optional_date(_value(payload, "completed_at"))
    except ValueError as exc:
        errors["completed_at"] = str(exc)
        completed_at = None

    if status == "Done" and completed_at is None:
        errors["completed_at"] = "Add a completed date when marking done."
    if status not in {"Done", "Archived"} and not next_step:
        errors["next_step"] = "Active updates need a next step."

    if errors:
        raise ValidationError(errors)

    return BorrowerUpdateInput(
        title=title,
        customer_id=customer_id,
        borrower_id=borrower_id,
        update_type=update_type,
        status=status,
        impact=impact,
        owner_user_id=owner_user_id,
        requested_by=requested_by,
        source_reference=source_reference,
        target_date=target_date,
        completed_at=completed_at,
        summary=summary,
        next_step=next_step,
    )
