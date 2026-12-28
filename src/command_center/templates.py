"""HTML rendering helpers for the server-rendered application."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from html import escape
from typing import Any, Iterable
from urllib.parse import urlencode


def _e(value: Any) -> str:
    return escape("" if value is None else str(value), quote=True)


def _labelize(value: str) -> str:
    return value.replace("_", " ").title()


def _format_date(value: str | None) -> str:
    if not value:
        return "None"
    return value[:10]


def _format_datetime(value: str | None) -> str:
    if not value:
        return "None"
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return value


def _selected(value: str, current: str) -> str:
    return " selected" if value == current else ""


def _checked(value: bool) -> str:
    return " checked" if value else ""


def _badge_tone(label: str) -> str:
    mapping = {
        "Critical": "critical",
        "High": "high",
        "Medium": "medium",
        "Low": "low",
        "Blocked": "critical",
        "Waiting on customer": "warning",
        "Waiting on product or engineering": "warning",
        "Internal action required": "info",
        "In progress": "success",
        "Completed": "success",
        "Closed without action": "muted",
        "Green": "success",
        "Yellow": "warning",
        "Red": "critical",
        "Not assessed": "muted",
        "High confidence": "high",
        "Medium confidence": "medium",
        "Low confidence": "muted",
        "Unreviewed": "warning",
        "Approved": "success",
        "Merged": "info",
        "Dismissed": "muted",
        "Informational": "info",
        "Success": "success",
        "Failed": "critical",
        "Paused": "muted",
        "Not started": "muted",
        "Discovery": "info",
        "Data collection": "warning",
        "Configuration": "info",
        "Validation": "warning",
        "Training": "info",
        "Ready for go-live": "high",
        "Live": "success",
        "Proposed": "info",
        "Queued": "medium",
        "Waiting on bank": "warning",
        "Waiting on borrower": "warning",
        "Archived": "muted",
    }
    return mapping.get(label, "default")


def _badge(label: str) -> str:
    return f'<span class="badge badge--{_badge_tone(label)}">{_e(label)}</span>'


def _covenantiq_wordmark() -> str:
    return """
    <svg class="covenantiq-wordmark" viewBox="0 0 430 92" role="img" aria-label="CovenantIQ">
      <g transform="translate(4 12)">
        <circle cx="10" cy="10" r="7" fill="#f1b24d"></circle>
        <circle cx="30" cy="10" r="7" fill="#2aa9d2"></circle>
        <circle cx="10" cy="30" r="7" fill="#f1b24d"></circle>
        <circle cx="10" cy="50" r="7" fill="#f1b24d"></circle>
        <circle cx="30" cy="50" r="7" fill="#f08b4b"></circle>
        <circle cx="10" cy="70" r="7" fill="#d94b82"></circle>
        <circle cx="30" cy="70" r="7" fill="#f08b4b"></circle>
      </g>
      <text
        x="54"
        y="63"
        fill="#1f2024"
        font-family="'Avenir Next', 'Gill Sans', 'Trebuchet MS', sans-serif"
        font-size="58"
        font-weight="700"
        letter-spacing="-1.8"
      >
        CovenantIQ
      </text>
    </svg>
    """


def _page(
    *,
    title: str,
    body: str,
    user: dict[str, Any] | None = None,
    active_nav: str = "",
    nav_counts: dict[str, int] | None = None,
    flash: str = "",
) -> str:
    if user is None:
        return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{_e(title)}</title>
    <link rel="stylesheet" href="/static/styles.css">
  </head>
  <body class="login-shell">
    <div class="aurora aurora--left"></div>
    <div class="aurora aurora--right"></div>
    {body}
  </body>
</html>
"""

    nav_counts = nav_counts or {}
    items = [
        ("/weekly-review", "Weekly Review", active_nav == "weekly-review", None),
        ("/intake", "Issue Intake", active_nav == "candidates", nav_counts.get("unreviewed_candidates", 0)),
        ("/issues", "Customer-Facing Issues", active_nav == "tickets", None),
        ("/customers", "Customers", active_nav == "customers", None),
        ("/borrower-onboarding", "New Customer Onboarding", active_nav == "borrower-onboarding", None),
        ("/borrower-updates", "Ongoing Customer Updates", active_nav == "borrower-updates", nav_counts.get("active_borrower_updates", 0)),
        ("/follow-ups", "Follow-ups", active_nav == "follow-ups", nav_counts.get("overdue_tickets", 0)),
    ]
    if user["role"] == "Admin":
        items.append(("/admin", "Administration", active_nav == "admin", None))

    nav_html = "".join(
        f"""
        <a class="nav-link{' is-active' if active else ''}" href="{href}">
          <span>{label}</span>
          {f'<span class="nav-badge">{count}</span>' if count else ''}
        </a>
        """
        for href, label, active, count in items
    )
    primary_nav = "".join(
        f"""
        <a class="nav-link{' is-active' if active else ''}" href="{href}">
          <span>{label}</span>
          {f'<span class="nav-badge">{count}</span>' if count else ''}
        </a>
        """
        for href, label, active, count in (items[4], items[5], items[2])
    )
    support_nav = "".join(
        f"""
        <a class="nav-link{' is-active' if active else ''}" href="{href}">
          <span>{label}</span>
          {f'<span class="nav-badge">{count}</span>' if count else ''}
        </a>
        """
        for href, label, active, count in [*items[:2], items[3], *items[6:]]
    )
    nav_html = f'<div class="nav-section-label">Customer Success</div>{primary_nav}<div class="nav-section-label nav-section-label--support">Workspace</div>{support_nav}'

    flash_html = f'<div class="flash">{_e(flash)}</div>' if flash else ""

    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{_e(title)}</title>
    <link rel="stylesheet" href="/static/styles.css">
    <script type="module" src="/static/app.js"></script>
  </head>
  <body>
    <div class="aurora aurora--left"></div>
    <div class="aurora aurora--right"></div>
    <div class="shell">
      <aside class="sidebar" data-sidebar>
        <div class="brand">
          <span class="brand-mark">CQ</span>
          <div>
            <div class="brand-title">CovenantIQ</div>
            <div class="brand-subtitle">CS Command Center</div>
          </div>
        </div>
        <nav class="nav">{nav_html}</nav>
        <div class="sidebar-footer">
          <div class="user-chip">
            <div class="user-chip__name">{_e(user["name"])}</div>
            <div class="user-chip__meta">{_e(user["role"])} · {_e(user["email"])}</div>
          </div>
          <form method="post" action="/logout">
            <input type="hidden" name="csrf_token" value="{_e(user['csrf_token'])}">
            <button class="ghost-button" type="submit">Sign out</button>
          </form>
        </div>
      </aside>
      <main class="main-shell">
        <header class="topbar">
          <button class="nav-toggle" type="button" data-nav-toggle>Menu</button>
          <div class="topbar-copy">
            <h1>{_e(title)}</h1>
            <p class="lede">Private internal tracker for customer-success issues, follow-ups, and source-aware implementation triage.</p>
          </div>
          <div class="topbar-brand-panel">
            {_covenantiq_wordmark()}
            <span>Customer Success Command Center</span>
          </div>
        </header>
        {flash_html}
        {body}
      </main>
    </div>
  </body>
</html>
"""


def _text_input(name: str, label: str, value: str, error: str = "", *, placeholder: str = "") -> str:
    return f"""
    <label class="field">
      <span>{_e(label)}</span>
      <input type="text" name="{_e(name)}" value="{_e(value)}" placeholder="{_e(placeholder)}">
      {f'<small class="field-error">{_e(error)}</small>' if error else ''}
    </label>
    """


def _date_input(name: str, label: str, value: str, error: str = "") -> str:
    return f"""
    <label class="field">
      <span>{_e(label)}</span>
      <input type="date" name="{_e(name)}" value="{_e(value)}">
      {f'<small class="field-error">{_e(error)}</small>' if error else ''}
    </label>
    """


def _textarea(name: str, label: str, value: str, error: str = "", *, rows: int = 4, placeholder: str = "") -> str:
    return f"""
    <label class="field field--full">
      <span>{_e(label)}</span>
      <textarea name="{_e(name)}" rows="{rows}" placeholder="{_e(placeholder)}">{_e(value)}</textarea>
      {f'<small class="field-error">{_e(error)}</small>' if error else ''}
    </label>
    """


def _select(name: str, label: str, options: Iterable[dict[str, Any]], value: str, error: str = "", *, placeholder: str = "Select an option") -> str:
    option_html = [f'<option value="">{_e(placeholder)}</option>']
    for option in options:
        attrs = []
        if option.get("customer_id"):
            attrs.append(f'data-customer-id="{_e(option["customer_id"])}"')
        option_html.append(
            f'<option value="{_e(option["value"])}"{_selected(str(option["value"]), value)} {" ".join(attrs)}>{_e(option["label"])}</option>'
        )
    return f"""
    <label class="field">
      <span>{_e(label)}</span>
      <select name="{_e(name)}" data-filter-options="{_e(name)}">
        {''.join(option_html)}
      </select>
      {f'<small class="field-error">{_e(error)}</small>' if error else ''}
    </label>
    """


def _checkbox(name: str, label: str, checked: bool) -> str:
    return f"""
    <label class="checkbox">
      <input type="hidden" name="{_e(name)}" value="0">
      <input type="checkbox" name="{_e(name)}" value="1"{_checked(checked)}>
      <span>{_e(label)}</span>
    </label>
    """


def _customer_options(reference_data: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"value": str(customer["id"]), "label": customer["name"]} for customer in reference_data["customers"]]


def _user_options(reference_data: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"value": str(user["id"]), "label": f'{user["name"]} ({user["role"]})'} for user in reference_data["users"]]


def _borrower_options(reference_data: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "value": str(borrower["id"]),
            "label": f'{borrower["name"]} · {borrower["customer_name"]}',
            "customer_id": str(borrower["customer_id"]),
        }
        for borrower in reference_data["borrowers"]
    ]


def _contact_options(reference_data: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "value": str(contact["id"]),
            "label": f'{contact["name"]} · {contact["customer_name"]}',
            "customer_id": str(contact["customer_id"]),
        }
        for contact in reference_data["contacts"]
    ]


def _enum_options(values: Iterable[str]) -> list[dict[str, Any]]:
    return [{"value": value, "label": value} for value in values]


def _sync_filter_value(filters: dict[str, str], scope: dict[str, Any], source: str, edge: str) -> str:
    date_window = scope.get("date_window", {})
    default_key = "start" if edge == "start" else "end"
    return filters.get(f"{source}_{edge}_date") or date_window.get(default_key, "")


def _source_range_controls(source: str, label: str, filters: dict[str, str], scope: dict[str, Any]) -> str:
    start = _sync_filter_value(filters, scope, source, "start")
    end = _sync_filter_value(filters, scope, source, "end")
    return f"""
    <fieldset class="range-card">
      <legend>{_e(label)}</legend>
      <label class="field">
        <span>Start</span>
        <input type="date" name="{_e(source)}_start_date" value="{_e(start)}">
      </label>
      <label class="field">
        <span>End</span>
        <input type="date" name="{_e(source)}_end_date" value="{_e(end)}">
      </label>
    </fieldset>
    """


def _mainstreet_scope_panel(
    scope: dict[str, Any],
    filters: dict[str, str],
    csrf_token: str,
    action: str,
    *,
    disabled: bool = False,
    include_page_refresh: bool = False,
) -> str:
    refresh_page = '<a class="ghost-button" href="/admin">Refresh page</a>' if include_page_refresh else ""
    slack_import_status = scope.get("slack_import_status") or {}
    if slack_import_status.get("live_enabled"):
        slack_import_line = "Slack live refresh enabled via token."
    elif slack_import_status.get("available"):
        latest_message_date = slack_import_status.get("latest_message_date")
        slack_import_line = (
            f"Slack live token not configured; using local Slack cache: {_e(slack_import_status.get('message_count', 0))} message(s)"
            f"{' · latest message ' + _e(latest_message_date) if latest_message_date else ''}"
            f"{' · updated ' + _e(_format_datetime(slack_import_status.get('updated_at'))) if slack_import_status.get('updated_at') else ''}"
        )
    else:
        slack_import_line = "Slack live token not configured and no local Slack cache was found."
    return f"""
    <section class="panel panel--compact panel--scope">
      <div class="panel-header">
        <div>
          <h2>MainStreet communication filters</h2>
          <p class="muted">{_e(scope.get("summary", "MainStreet borrower emails and the Brian/Rohit Slack DM."))}</p>
          <p class="muted scope-status">{slack_import_line}</p>
        </div>
        <div class="tag-row tag-row--scope">
          <span class="tag">{_e(scope.get("customer_name", "MainStreet Bank"))}</span>
          <span class="tag">Gmail: borrower/MainStreet contacts</span>
          <span class="tag">Slack: Brian/Rohit DM</span>
          <span class="tag">Prefix {_e(scope.get("cs_task_prefix", "CS:"))} for explicit CS tasks</span>
        </div>
      </div>
      <form class="scope-sync-form" method="post" action="{_e(action)}">
        <input type="hidden" name="csrf_token" value="{_e(csrf_token)}">
        <div class="scope-ranges">
          {_source_range_controls("gmail", "Gmail messages", filters, scope)}
          {_source_range_controls("slack", "Slack messages", filters, scope)}
        </div>
        <div class="button-row scope-buttons">
          {refresh_page}
          <button class="primary-button" type="submit"{' disabled' if disabled else ''}>Refresh feed</button>
        </div>
      </form>
    </section>
    """


def login_page(error: str = "", email: str = "") -> str:
    body = f"""
    <main class="login-card">
      <div class="hero-lockup">
        <span class="eyebrow">MainStreet Workspace</span>
        <h1>CovenantIQ Customer Success Command Center</h1>
        <p>
          Review the MainStreet Gmail queue plus the Brian Slack DM, convert
          borrower-impacting threads into issues, and run the weekly
          customer-success rhythm from one private workspace.
        </p>
      </div>
      <section class="panel">
        <h2>Sign in</h2>
        <p class="muted">Only the Brian and Rohit local workspace accounts are seeded.</p>
        {f'<div class="field-error field-error--banner">{_e(error)}</div>' if error else ''}
        <form method="post" action="/login" class="form-grid">
          {_text_input("email", "Email", email, placeholder="rohit.vashistha@covenantiq.test")}
          <label class="field">
            <span>Password</span>
            <input type="password" name="password" placeholder="CovenantIQ!2026">
          </label>
          <button class="primary-button" type="submit">Enter command center</button>
        </form>
        <div class="credentials">
          <div><strong>Admin:</strong> `rohit.vashistha@covenantiq.test` / `CovenantIQ!2026`</div>
          <div><strong>Member:</strong> `brian.camposano@covenantiq.test` / `CovenantIQ!2026`</div>
        </div>
      </section>
    </main>
    """
    return _page(title="Sign in", body=body)


def _metrics_row(metrics: list[dict[str, Any]]) -> str:
    return f"""
    <section class="metrics">
      {''.join(
          f'''
          <article class="metric-card">
            <span class="metric-label">{_e(metric["label"])}</span>
            <strong>{_e(metric["value"])}</strong>
            <small>{_e(metric["description"])}</small>
          </article>
          '''
          for metric in metrics
      )}
    </section>
    """


def _simple_table(headers: list[str], rows: list[list[str]], *, empty: str = "Nothing to show.") -> str:
    if not rows:
        return f'<div class="empty-state">{_e(empty)}</div>'
    head = "".join(f"<th>{_e(header)}</th>" for header in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    return f"""
    <div class="table-wrap">
      <table>
        <thead><tr>{head}</tr></thead>
        <tbody>{body}</tbody>
      </table>
    </div>
    """


def weekly_review_page(
    review: dict[str, Any],
    reference_data: dict[str, Any],
    filters: dict[str, str],
    user: dict[str, Any],
    nav_counts: dict[str, int],
    flash: str = "",
) -> str:
    metrics = [
        {"label": "Overdue issues", "value": review["metrics"]["overdue_tickets"], "description": "Issues with passed due dates."},
        {"label": "Follow-ups due", "value": review["metrics"]["follow_ups_due"], "description": "Dependencies needing outreach now."},
        {"label": "Blockers", "value": review["metrics"]["blockers"], "description": "Issues stalling customer progress."},
        {"label": "At-risk customers", "value": review["metrics"]["at_risk_customers"], "description": "Manual health set to red or yellow."},
        {"label": "Stale touchpoints", "value": review["metrics"]["stale_customers"], "description": "No recent meaningful touchpoint."},
        {"label": "Milestones in 14 days", "value": review["metrics"]["milestones_due"], "description": "Go-live or renewal dates approaching."},
    ]

    filter_html = f"""
    <section class="panel panel--compact panel--filter-toolbar">
      <form method="get" action="/weekly-review" class="filter-grid filter-grid--toolbar">
        {_select("customer", "Customer", _customer_options(reference_data), filters.get("customer", ""), placeholder="All customers")}
        {_select("owner", "Owner", _user_options(reference_data), filters.get("owner", ""), placeholder="All owners")}
        <div class="field field--actions">
          <span>Weekly review scope</span>
          <div class="button-row">
            <button class="secondary-button" type="submit">Apply filters</button>
            <a class="ghost-button" href="/weekly-review">Reset</a>
          </div>
        </div>
      </form>
    </section>
    """

    sections = [
        (
            "Overdue issues",
            review["overdue_tickets"],
            ["Issue", "Customer", "Owner", "Status", "Priority", "Due"],
            [
                [
                    f'<a href="/issues/{item["id"]}">{_e(item["issue_key"])} · {_e(item["title"])}</a>',
                    _e(item["customer_name"]),
                    _e(item["owner_name"]),
                    _badge(item["status"]),
                    _badge(item["priority"]),
                    _e(_format_date(item["due_date"])),
                ]
                for item in review["overdue_tickets"]
            ],
            "No overdue issues right now.",
        ),
        (
            "Follow-ups due",
            review["follow_ups_due"],
            ["Issue", "Customer", "Owner", "Last request", "Next follow-up", "Status"],
            [
                [
                    f'<a href="/issues/{item["id"]}">{_e(item["issue_key"])} · {_e(item["title"])}</a>',
                    _e(item["customer_name"]),
                    _e(item["owner_name"]),
                    _e(_format_date(item["last_request_at"])),
                    _e(_format_date(item["next_follow_up_date"])),
                    _badge(item["status"]),
                ]
                for item in review["follow_ups_due"]
            ],
            "No follow-ups are due today.",
        ),
        (
            "Blockers",
            review["blockers"],
            ["Issue", "Customer", "Owner", "Priority", "Next action"],
            [
                [
                    f'<a href="/issues/{item["id"]}">{_e(item["issue_key"])} · {_e(item["title"])}</a>',
                    _e(item["customer_name"]),
                    _e(item["owner_name"]),
                    _badge(item["priority"]),
                    _e(item["next_action"]),
                ]
                for item in review["blockers"]
            ],
            "No current blockers.",
        ),
        (
            "At-risk customers",
            review["at_risk_customers"],
            ["Customer", "Owner", "Health", "Health note"],
            [
                [
                    f'<a href="/customers/{item["id"]}">{_e(item["name"])}</a>',
                    _e(item["owner_name"]),
                    _badge(item["health"]),
                    _e(item["health_note"]),
                ]
                for item in review["at_risk_customers"]
            ],
            "No at-risk customers are flagged.",
        ),
        (
            "Customers without a recent touchpoint",
            review["stale_customers"],
            ["Customer", "Owner", "Last meaningful touch"],
            [
                [
                    f'<a href="/customers/{item["id"]}">{_e(item["name"])}</a>',
                    _e(item["owner_name"]),
                    _e(_format_date(item["last_meaningful_touch_at"])),
                ]
                for item in review["stale_customers"]
            ],
            "All customers have recent touchpoints.",
        ),
        (
            "Milestones due within 14 days",
            review["milestones"],
            ["Customer", "Go-live", "Renewal"],
            [
                [
                    f'<a href="/customers/{item["id"]}">{_e(item["name"])}</a>',
                    _e(_format_date(item["target_go_live_date"])),
                    _e(_format_date(item["renewal_date"])),
                ]
                for item in review["milestones"]
            ],
            "No milestones land in the next 14 days.",
        ),
    ]

    body = _metrics_row(metrics) + filter_html + "".join(
        f"""
        <section class="panel panel--data">
          <div class="panel-header">
            <h2>{_e(title)}</h2>
            <span class="panel-meta">{len(items)} records</span>
          </div>
          {_simple_table(headers, rows, empty=empty)}
        </section>
        """
        for title, items, headers, rows, empty in sections
    )
    return _page(title="Weekly Review", body=body, user=user, active_nav="weekly-review", nav_counts=nav_counts, flash=flash)


def _ticket_form(values: dict[str, str], reference_data: dict[str, Any], csrf_token: str, action: str, submit_label: str, errors: dict[str, str] | None = None) -> str:
    errors = errors or {}
    return f"""
    <form method="post" action="{_e(action)}" class="form-grid" data-ticket-form>
      <input type="hidden" name="csrf_token" value="{_e(csrf_token)}">
      {_text_input("title", "Title", values.get("title", ""), errors.get("title", ""), placeholder="Use a concise action-oriented title")}
      {_select("customer_id", "Customer", _customer_options(reference_data), values.get("customer_id", ""), errors.get("customer_id", ""))}
      {_select("borrower_id", "Borrower", _borrower_options(reference_data), values.get("borrower_id", ""), errors.get("borrower_id", ""), placeholder="Optional borrower")}
      {_select("owner_user_id", "Owner", _user_options(reference_data), values.get("owner_user_id", ""), errors.get("owner_user_id", ""))}
      {_select("category", "Category", _enum_options(reference_data["categories"]), values.get("category", ""), errors.get("category", ""))}
      {_select("status", "Status", _enum_options(reference_data["statuses"]), values.get("status", ""), errors.get("status", ""))}
      {_select("priority", "Priority", _enum_options(reference_data["priorities"]), values.get("priority", ""), errors.get("priority", ""))}
      {_date_input("due_date", "Due date", values.get("due_date", ""), errors.get("due_date", ""))}
      {_select("waiting_on_type", "Waiting on", _enum_options(reference_data["waiting_on_types"]), values.get("waiting_on_type", "none"), errors.get("waiting_on_type", ""), placeholder="No external dependency")}
      {_select("waiting_on_contact_id", "Waiting on contact", _contact_options(reference_data), values.get("waiting_on_contact_id", ""), errors.get("waiting_on_contact_id", ""), placeholder="Optional contact")}
      {_text_input("waiting_on_text", "Dependency detail", values.get("waiting_on_text", ""), errors.get("waiting_on_text", ""), placeholder="Describe the dependency if needed")}
      {_date_input("last_request_at", "Last request date", values.get("last_request_at", ""), errors.get("last_request_at", ""))}
      {_date_input("next_follow_up_date", "Next follow-up date", values.get("next_follow_up_date", ""), errors.get("next_follow_up_date", ""))}
      {_textarea("description", "Description", values.get("description", ""), errors.get("description", ""), rows=5, placeholder="Add operational context and the exact customer commitment.")}
      {_textarea("next_action", "Next action", values.get("next_action", ""), errors.get("next_action", ""), rows=3, placeholder="Every active issue needs a clear next action or a follow-up date.")}
      {_textarea("resolution_note", "Resolution note", values.get("resolution_note", ""), errors.get("resolution_note", ""), rows=3, placeholder="Use when closing or completing an issue.")}
      <div class="field field--actions field--full">
        <span>Save changes</span>
        <div class="button-row">
          <button class="primary-button" type="submit">{_e(submit_label)}</button>
        </div>
      </div>
    </form>
    """


def candidate_inbox_page(
    payload: dict[str, Any],
    reference_data: dict[str, Any],
    filters: dict[str, str],
    user: dict[str, Any],
    nav_counts: dict[str, int],
    *,
    form_values: dict[str, str] | None = None,
    form_errors: dict[str, str] | None = None,
    flash: str = "",
) -> str:
    candidates = payload["candidates"]
    selected = payload["selected_candidate"]
    open_tickets = payload["open_tickets"]
    mainstreet_scope = payload.get("mainstreet_scope") or reference_data.get("mainstreet_scope") or {}
    role_can_review = user["role"] in {"Admin", "Member"}

    filter_form = f"""
    <section class="panel panel--compact panel--filter-toolbar">
      <form method="get" action="/intake" class="filter-grid filter-grid--intake">
        {_select("customer", "Customer", _customer_options(reference_data), filters.get("customer", ""), placeholder="All customers")}
        {_select("source_type", "Source", _enum_options(["slack_channel", "gmail_label"]), filters.get("source_type", ""), placeholder="All source types")}
        {_select("confidence", "Confidence", _enum_options(reference_data["confidence_levels"]), filters.get("confidence", ""), placeholder="All confidence levels")}
        {_select("category", "Category", _enum_options(reference_data["categories"]), filters.get("category", ""), placeholder="All categories")}
        {_select("review_status", "Review status", _enum_options(["All", "Unreviewed", "Approved", "Merged", "Dismissed", "Informational"]), filters.get("review_status", "Unreviewed"), placeholder="Review status")}
        {_select("age", "Age", _enum_options(["", "3+", "7+"]), filters.get("age", ""), placeholder="Any age")}
        <div class="field field--actions field--filters">
          <span>Filters</span>
          <div class="button-row">
            <button class="secondary-button" type="submit">Apply filters</button>
            <a class="ghost-button" href="/intake">Reset</a>
          </div>
        </div>
      </form>
    </section>
    """

    scope_panel = _mainstreet_scope_panel(
        mainstreet_scope,
        filters,
        user["csrf_token"],
        "/intake/sync",
        disabled=not role_can_review,
    )

    candidate_list = "".join(
        f"""
        <a class="candidate-card{' is-selected' if selected and candidate['id'] == selected['id'] else ''}" href="/intake?{urlencode({**filters, 'selected': candidate['id']})}">
          <div class="candidate-card__meta">
            {_badge(candidate["confidence"])}
            {_badge(candidate["review_status"])}
          </div>
          <strong>{_e(candidate["proposed_title"])}</strong>
          <span>{_e(candidate["customer_name"] or "Unmapped customer")} · {_e(candidate["borrower_name"] or "No borrower mapped")}</span>
          <small>{_e(candidate["author_identifier"] or candidate["author_name"] or "Unknown participants")} · {_e(candidate["subject_or_channel"])} · {_e(_format_datetime(candidate["message_timestamp"]))}</small>
        </a>
        """
        for candidate in candidates
    )

    if selected:
        approval_values = form_values or {
            **payload.get("selected_candidate_defaults", {}),
            **reference_data.get("candidate_defaults", {}),
        }
        if not approval_values:
            approval_values = {}
        body_panel = f"""
        <section class="panel detail-panel">
          <div class="panel-header">
            <div>
              <h2>{_e(selected["proposed_title"])}</h2>
              <p class="muted">{_e(selected["customer_name"] or "Customer still needs mapping")} · {_e(selected["borrower_name"] or "Borrower still needs mapping")} · {_e(selected["author_identifier"] or selected["author_name"] or "Participants unknown")}</p>
            </div>
            <div class="badge-row">
              {_badge(selected["confidence"])}
              {_badge(selected["review_status"])}
            </div>
          </div>
          <div class="detail-grid">
            <article class="callout">
              <span class="eyebrow">Create issue?</span>
              <p>{_e(selected.get("review_prompt", "Should this conversation become an issue?"))}</p>
              <p class="muted">{_e(selected["actionability_reason"])}</p>
            </article>
            <article class="callout">
              <span class="eyebrow">Conversation context</span>
              <p><strong>Source:</strong> {_e(_labelize(selected["source_type"]))}</p>
              <p><strong>Thread:</strong> {_e(selected["subject_or_channel"])}</p>
              <p><strong>Participants:</strong> {_e(selected["author_identifier"] or selected["author_name"] or "Unknown")}</p>
              <p><strong>Borrower:</strong> {_e(selected["borrower_name"] or "None mapped yet")}</p>
            </article>
            <article class="callout">
              <span class="eyebrow">Why it looks actionable</span>
              <p>{_e(selected["actionability_reason"])}</p>
            </article>
            <article class="callout">
              <span class="eyebrow">Source excerpt</span>
              <p>{_e(selected["excerpt"])}</p>
              <p><a href="{_e(selected["source_permalink"])}" target="_blank" rel="noreferrer">Open source link</a></p>
            </article>
          </div>
          {f'<div class="flash flash--subtle">Possible duplicate: <strong>{_e(selected["duplicate_ticket_title"])}</strong></div>' if selected.get("duplicate_ticket_title") else ''}
          {f'<div class="flash flash--subtle">Viewer access is read-only in Issue Intake.</div>' if not role_can_review else ''}
          <section class="panel panel--nested">
            <div class="panel-header">
              <h3>Create issue from conversation</h3>
              <span class="panel-meta">Review status: {_e(selected["review_status"])}</span>
            </div>
            {_ticket_form(approval_values, reference_data, user["csrf_token"], f'/intake/{selected["id"]}/approve', "Create issue", form_errors)}
          </section>
          <section class="action-grid">
            <form method="post" action="/intake/{selected["id"]}/merge" class="panel panel--nested">
              <input type="hidden" name="csrf_token" value="{_e(user["csrf_token"])}">
              <div class="panel-header">
                <h3>Link to an existing issue</h3>
              </div>
              {_select("ticket_id", "Open issue", [{"value": str(ticket["id"]), "label": f'{ticket["issue_key"]} · {ticket["title"]}'} for ticket in open_tickets], "", "", placeholder="Select an issue")}
              <button class="secondary-button" type="submit"{' disabled' if not role_can_review else ''}>Link conversation</button>
            </form>
            <form method="post" action="/intake/{selected["id"]}/dismiss" class="panel panel--nested">
              <input type="hidden" name="csrf_token" value="{_e(user["csrf_token"])}">
              <div class="panel-header">
                <h3>No issue needed</h3>
              </div>
              {_select("reason", "Reason", _enum_options(reference_data["dismissal_reasons"]), "", "", placeholder="Choose a reason")}
              <button class="ghost-button" type="submit"{' disabled' if not role_can_review else ''}>Mark no issue</button>
            </form>
            <form method="post" action="/intake/{selected["id"]}/informational" class="panel panel--nested">
              <input type="hidden" name="csrf_token" value="{_e(user["csrf_token"])}">
              <div class="panel-header">
                <h3>Keep as informational</h3>
              </div>
              <p class="muted">Use this when the conversation matters for context but should not become an active issue.</p>
              <button class="secondary-button" type="submit"{' disabled' if not role_can_review else ''}>Keep informational</button>
            </form>
          </section>
        </section>
        """
    else:
        empty_detail = """
          <div class="empty-state">
            <h3>No unreviewed intake items</h3>
            <p>The current queue is clear. Use <strong>View all intake</strong> to inspect approved, dismissed, or informational conversations.</p>
            <div class="button-row">
              <a class="secondary-button" href="/intake?review_status=All">View all intake</a>
            </div>
          </div>
        """ if filters.get("review_status", "Unreviewed") == "Unreviewed" else '<div class="empty-state">No intake items match the current filters.</div>'
        body_panel = f'<section class="panel detail-panel">{empty_detail}</section>'

    body = (
        filter_form
        + scope_panel
        + f"""
        <section class="split-layout">
          <div class="panel list-panel panel--queue">
            <div class="panel-header">
              <h2>Conversation queue</h2>
              <span class="panel-meta">{len(candidates)} items</span>
            </div>
            <div class="stack">{candidate_list or '<div class="empty-state">No unreviewed intake items. <a href="/intake?review_status=All">View all intake</a>.</div>'}</div>
          </div>
          {body_panel}
        </section>
        """
    )
    return _page(title="Issue Intake", body=body, user=user, active_nav="candidates", nav_counts=nav_counts, flash=flash)


def tickets_page(
    tickets: list[dict[str, Any]],
    reference_data: dict[str, Any],
    filters: dict[str, str],
    view_mode: str,
    user: dict[str, Any],
    nav_counts: dict[str, int],
    flash: str = "",
) -> str:
    filter_form = f"""
    <section class="panel panel--compact panel--filter-toolbar">
      <form id="issues-filter-form" method="get" action="/issues" class="filter-grid filter-grid--toolbar">
        <input type="hidden" name="view" value="{_e(view_mode)}">
        {_select("customer", "Customer", _customer_options(reference_data), filters.get("customer", ""), placeholder="All customers")}
        {_select("owner", "Owner", _user_options(reference_data), filters.get("owner", ""), placeholder="All owners")}
        {_select("status", "Status", _enum_options(reference_data["statuses"]), filters.get("status", ""), placeholder="All statuses")}
        {_select("priority", "Priority", _enum_options(reference_data["priorities"]), filters.get("priority", ""), placeholder="All priorities")}
      </form>
      <div class="toolbar toolbar--dashboard">
        <div class="button-row">
          <button class="secondary-button" type="submit" form="issues-filter-form">Apply filters</button>
          <a class="ghost-button" href="/issues">Reset</a>
        </div>
        <div class="button-row">
          <a class="{ 'primary-button' if view_mode == 'kanban' else 'ghost-button' }" href="/issues?{urlencode({**filters, 'view': 'kanban'})}">Kanban view</a>
          <a class="{ 'primary-button' if view_mode == 'list' else 'ghost-button' }" href="/issues?{urlencode({**filters, 'view': 'list'})}">Table view</a>
        </div>
        <a class="primary-button" href="/issues/new">Create issue</a>
      </div>
    </section>
    """

    if view_mode == "kanban":
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for ticket in tickets:
            grouped[ticket["status"]].append(ticket)
        lanes = "".join(
            f"""
            <article class="kanban-lane">
              <div class="panel-header">
                <h2>{_e(status)}</h2>
                <span class="panel-meta">{len(grouped.get(status, []))}</span>
              </div>
              <div class="stack">
                {''.join(
                    f'''
                    <a class="ticket-card" href="/issues/{ticket["id"]}">
                      <div class="candidate-card__meta">
                        {_badge(ticket["priority"])}
                        {_badge(ticket["status"])}
                      </div>
                      <strong>{_e(ticket["issue_key"])} · {_e(ticket["title"])}</strong>
                      <span>{_e(ticket["customer_name"])}{f' · {_e(ticket["borrower_name"])}' if ticket.get("borrower_name") else ' · No borrower mapped'}</span>
                      <small>{_e(ticket["owner_name"])} · due {_e(_format_date(ticket["due_date"]))}</small>
                    </a>
                    '''
                    for ticket in grouped.get(status, [])
                ) or '<div class="empty-state">No issues in this column.</div>'}
              </div>
            </article>
            """
            for status in reference_data["statuses"]
        )
        ticket_view = f'<div class="kanban-scroll"><section class="kanban-grid">{lanes}</section></div>'
    else:
        ticket_view = _simple_table(
            ["Issue", "Customer", "Borrower", "Owner", "Status", "Priority", "Due", "Follow-up"],
            [
                [
                    f'<a href="/issues/{ticket["id"]}">{_e(ticket["issue_key"])} · {_e(ticket["title"])}</a>',
                    _e(ticket["customer_name"]),
                    _e(ticket["borrower_name"] or ""),
                    _e(ticket["owner_name"]),
                    _badge(ticket["status"]),
                    _badge(ticket["priority"]),
                    _e(_format_date(ticket["due_date"])),
                    _e(_format_date(ticket["next_follow_up_date"])),
                ]
                for ticket in tickets
            ],
            empty="No issues match the current filters.",
        )

    body = filter_form + f'<section class="panel panel--board"><div class="panel-header"><h2>Issue board</h2><span class="panel-meta">{len(tickets)} issues</span></div>{ticket_view}</section>'
    return _page(title="Customer-Facing Issues", body=body, user=user, active_nav="tickets", nav_counts=nav_counts, flash=flash)


def ticket_detail_page(
    ticket_detail: dict[str, Any] | None,
    reference_data: dict[str, Any],
    user: dict[str, Any],
    nav_counts: dict[str, int],
    *,
    form_values: dict[str, str],
    form_errors: dict[str, str] | None = None,
    note_error: str = "",
    is_new: bool = False,
    flash: str = "",
) -> str:
    ticket = ticket_detail["ticket"] if ticket_detail else None
    heading = "Create issue" if is_new else f'{ticket["issue_key"]} · {ticket["title"]}'
    meta = "Manual issue creation" if is_new else f'{ticket["customer_name"]} · {_badge(ticket["status"])} {_badge(ticket["priority"])}'
    notes = ticket_detail["notes"] if ticket_detail else []
    sources = ticket_detail["sources"] if ticket_detail else []

    body = f"""
    <section class="panel panel--record">
      <div class="panel-header">
        <div>
          <h2>{_e(heading)}</h2>
          <p class="muted">{meta}</p>
        </div>
        {'' if is_new else '<a class="ghost-button" href="/issues">Back to issues</a>'}
      </div>
      {_ticket_form(form_values, reference_data, user["csrf_token"], '/issues/create' if is_new else f'/issues/{ticket["id"]}/update', 'Create issue' if is_new else 'Save issue', form_errors)}
    </section>
    """

    if not is_new and ticket:
        source_table = _simple_table(
            ["Source", "Timestamp", "Intake item", "Excerpt"],
            [
                [
                    f'<a href="{_e(source["source_permalink"])}" target="_blank" rel="noreferrer">{_e(source["subject_or_channel"])}</a>',
                    _e(_format_datetime(source["message_timestamp"])),
                    _badge(source["review_status"]) if source["review_status"] else '<span class="muted">Manual link</span>',
                    _e(source["excerpt"]),
                ]
                for source in sources
            ],
            empty="No source messages are linked yet.",
        )
        notes_html = "".join(
            f"""
            <article class="note-card">
              <div class="note-card__meta">{_e(note["author_name"])} · {_e(_format_datetime(note["created_at"]))}</div>
              <p>{_e(note["body"])}</p>
            </article>
            """
            for note in notes
        ) or '<div class="empty-state">No internal notes yet.</div>'
        body += f"""
        <section class="detail-grid detail-grid--ticket">
          <section class="panel panel--data">
            <div class="panel-header"><h2>Linked conversation history</h2></div>
            {source_table}
          </section>
          <section class="panel panel--data">
            <div class="panel-header"><h2>Internal notes</h2></div>
            <div class="stack">{notes_html}</div>
            <form method="post" action="/issues/{ticket["id"]}/notes" class="form-grid">
              <input type="hidden" name="csrf_token" value="{_e(user["csrf_token"])}">
              {_textarea("body", "Add note", "", note_error, rows=3, placeholder="Document the latest context, decision, or blocker.")}
              <div class="field field--actions field--full">
                <span>Issue notes</span>
                <div class="button-row"><button class="secondary-button" type="submit">Add note</button></div>
              </div>
            </form>
          </section>
        </section>
        """

    return _page(title="Issue Detail" if not is_new else "Create Issue", body=body, user=user, active_nav="tickets", nav_counts=nav_counts, flash=flash)


def _borrower_update_form(
    values: dict[str, str],
    reference_data: dict[str, Any],
    csrf_token: str,
    action: str,
    submit_label: str,
    errors: dict[str, str] | None = None,
) -> str:
    errors = errors or {}
    return f"""
    <form method="post" action="{_e(action)}" class="form-grid" data-ticket-form>
      <input type="hidden" name="csrf_token" value="{_e(csrf_token)}">
      {_text_input("title", "Update title", values.get("title", ""), errors.get("title", ""), placeholder="e.g. Update CultureWise compliance certificate package")}
      {_select("customer_id", "Customer", _customer_options(reference_data), values.get("customer_id", ""), errors.get("customer_id", ""))}
      {_select("borrower_id", "Borrower", _borrower_options(reference_data), values.get("borrower_id", ""), errors.get("borrower_id", ""), placeholder="Optional borrower")}
      {_select("owner_user_id", "Owner", _user_options(reference_data), values.get("owner_user_id", ""), errors.get("owner_user_id", ""))}
      {_select("update_type", "Update type", _enum_options(reference_data["borrower_update_types"]), values.get("update_type", ""), errors.get("update_type", ""))}
      {_select("status", "Status", _enum_options(reference_data["borrower_update_statuses"]), values.get("status", ""), errors.get("status", ""))}
      {_select("impact", "Impact", _enum_options(reference_data["borrower_update_impacts"]), values.get("impact", ""), errors.get("impact", ""))}
      {_date_input("target_date", "Target date", values.get("target_date", ""), errors.get("target_date", ""))}
      {_date_input("completed_at", "Completed date", values.get("completed_at", ""), errors.get("completed_at", ""))}
      {_text_input("requested_by", "Requested by", values.get("requested_by", ""), errors.get("requested_by", ""), placeholder="Brian, Stephen, borrower contact, or source")}
      {_text_input("source_reference", "Source reference", values.get("source_reference", ""), errors.get("source_reference", ""), placeholder="Slack permalink, Gmail thread, or document URL")}
      {_textarea("summary", "Borrower update summary", values.get("summary", ""), errors.get("summary", ""), rows=5, placeholder="What changed, why it matters, and what borrower/bank expectation it supports.")}
      {_textarea("next_step", "Next step", values.get("next_step", ""), errors.get("next_step", ""), rows=3, placeholder="What needs to happen next, who owns it, and any dependency.")}
      <div class="field field--actions field--full">
        <span>Borrower update</span>
        <div class="button-row">
          <button class="primary-button" type="submit">{_e(submit_label)}</button>
          <a class="ghost-button" href="/borrower-updates">Back to updates</a>
        </div>
      </div>
    </form>
    """


def borrower_updates_page(
    updates: list[dict[str, Any]],
    reference_data: dict[str, Any],
    filters: dict[str, str],
    user: dict[str, Any],
    nav_counts: dict[str, int],
    flash: str = "",
) -> str:
    active_count = sum(1 for item in updates if item["status"] not in {"Done", "Archived"})
    high_impact_count = sum(1 for item in updates if item["impact"] == "High" and item["status"] not in {"Done", "Archived"})
    waiting_count = sum(1 for item in updates if item["status"] in {"Waiting on bank", "Waiting on borrower"})
    done_count = sum(1 for item in updates if item["status"] == "Done")

    metrics = _metrics_row(
        [
            {"label": "Active updates", "value": active_count, "description": "Borrower changes still needing CS motion."},
            {"label": "High impact", "value": high_impact_count, "description": "Updates with customer or covenant risk."},
            {"label": "Waiting", "value": waiting_count, "description": "Updates blocked on bank or borrower input."},
            {"label": "Done", "value": done_count, "description": "Completed updates in this view."},
        ]
    )
    filter_form = f"""
    <section class="panel panel--compact panel--filter-toolbar">
      <form id="borrower-update-filter-form" method="get" action="/borrower-updates" class="filter-grid filter-grid--intake">
        {_select("customer", "Customer", _customer_options(reference_data), filters.get("customer", ""), placeholder="All customers")}
        {_select("borrower", "Borrower", _borrower_options(reference_data), filters.get("borrower", ""), placeholder="All borrowers")}
        {_select("owner", "Owner", _user_options(reference_data), filters.get("owner", ""), placeholder="All owners")}
        {_select("status", "Status", _enum_options(reference_data["borrower_update_statuses"]), filters.get("status", ""), placeholder="All statuses")}
        {_select("impact", "Impact", _enum_options(reference_data["borrower_update_impacts"]), filters.get("impact", ""), placeholder="All impacts")}
        {_select("update_type", "Type", _enum_options(reference_data["borrower_update_types"]), filters.get("update_type", ""), placeholder="All update types")}
      </form>
      <div class="toolbar toolbar--dashboard">
        <div class="button-row">
          <button class="secondary-button" type="submit" form="borrower-update-filter-form">Apply filters</button>
          <a class="ghost-button" href="/borrower-updates">Reset</a>
        </div>
        <div class="muted">Track borrower-specific configuration, covenant, reporting, and communication changes.</div>
        <a class="primary-button" href="/borrower-updates/new">Create update</a>
      </div>
    </section>
    """
    table = _simple_table(
        ["Update", "Borrower", "Type", "Status", "Impact", "Owner", "Target", "Next step"],
        [
            [
                f'<a href="/borrower-updates/{item["id"]}">{_e(item["title"])}</a>',
                _e(item["borrower_name"] or item["customer_name"]),
                _e(item["update_type"]),
                _badge(item["status"]),
                _badge(item["impact"]),
                _e(item["owner_name"]),
                _e(_format_date(item["target_date"])),
                _e(item["next_step"]),
            ]
            for item in updates
        ],
        empty="No borrower updates match the current filters.",
    )
    body = metrics + filter_form + f"""
    <section class="panel panel--data">
      <div class="panel-header">
        <h2>Borrower update queue</h2>
        <span class="panel-meta">{len(updates)} updates</span>
      </div>
      {table}
    </section>
    """
    return _page(title="Ongoing Customer Updates", body=body, user=user, active_nav="borrower-updates", nav_counts=nav_counts, flash=flash)


def borrower_update_detail_page(
    update: dict[str, Any] | None,
    reference_data: dict[str, Any],
    user: dict[str, Any],
    nav_counts: dict[str, int],
    *,
    form_values: dict[str, str],
    form_errors: dict[str, str] | None = None,
    flash: str = "",
    is_new: bool = False,
) -> str:
    title = "Create Borrower Update" if is_new else "Borrower Update"
    heading = "Create borrower update" if is_new else update["title"]
    subtitle = "Capture a borrower-specific change, owner, dependency, and next step."
    if update:
        subtitle = f'{update["customer_name"]} · {update["borrower_name"] or "No borrower mapped"} · {update["owner_name"]}'
    body = f"""
    <section class="panel panel--record">
      <div class="panel-header">
        <div>
          <h2>{_e(heading)}</h2>
          <p class="muted">{_e(subtitle)}</p>
        </div>
        <div class="badge-row">
          {'' if is_new else _badge(update["status"])}
          {'' if is_new else _badge(update["impact"])}
        </div>
      </div>
      {_borrower_update_form(form_values, reference_data, user["csrf_token"], '/borrower-updates/create' if is_new else f'/borrower-updates/{update["id"]}/update', 'Create update' if is_new else 'Save update', form_errors)}
    </section>
    """
    return _page(title=title, body=body, user=user, active_nav="borrower-updates", nav_counts=nav_counts, flash=flash)


def customers_page(
    customers: list[dict[str, Any]],
    reference_data: dict[str, Any],
    filters: dict[str, str],
    user: dict[str, Any],
    nav_counts: dict[str, int],
    flash: str = "",
) -> str:
    filter_form = f"""
    <section class="panel panel--compact panel--filter-toolbar">
      <form id="customers-filter-form" method="get" action="/customers" class="filter-grid filter-grid--toolbar">
        {_select("owner", "Owner", _user_options(reference_data), filters.get("owner", ""), placeholder="All owners")}
        {_select("health", "Health", _enum_options(reference_data["health_options"]), filters.get("health", ""), placeholder="All health values")}
      </form>
      <div class="toolbar toolbar--dashboard">
        <div class="button-row">
          <button class="secondary-button" type="submit" form="customers-filter-form">Apply filters</button>
          <a class="ghost-button" href="/customers">Reset</a>
        </div>
        <div class="muted">Use customer detail pages to manage contacts, borrowers, milestones, and risks.</div>
        <a class="primary-button" href="/customers/new">Create customer</a>
      </div>
    </section>
    """

    table = _simple_table(
        ["Customer", "Owner", "Stage", "Health", "Open issues", "Overdue", "Blockers", "Next meeting", "Go-live"],
        [
            [
                f'<a href="/customers/{customer["id"]}">{_e(customer["name"])}</a>',
                _e(customer["owner_name"]),
                _e(customer["lifecycle_stage"]),
                _badge(customer["health"]),
                _e(customer["open_tickets"]),
                _e(customer["overdue_tickets"]),
                _e(customer["blockers"]),
                _e(_format_date(customer["next_meeting_at"])),
                _e(_format_date(customer["target_go_live_date"])),
            ]
            for customer in customers
        ],
        empty="No customers match the current filters.",
    )
    body = filter_form + f'<section class="panel panel--data"><div class="panel-header"><h2>Customer portfolio</h2><span class="panel-meta">{len(customers)} customers</span></div>{table}</section>'
    return _page(title="Customers", body=body, user=user, active_nav="customers", nav_counts=nav_counts, flash=flash)


def borrower_onboarding_page(
    dashboard: dict[str, Any],
    reference_data: dict[str, Any],
    filters: dict[str, str],
    user: dict[str, Any],
    nav_counts: dict[str, int],
    flash: str = "",
) -> str:
    borrowers = dashboard["borrowers"]
    metrics = dashboard["metrics"]
    can_edit = user["role"] in {"Admin", "Member"}
    metric_cards = [
        ("Borrowers", metrics["total"], "in the source workbook"),
        ("Status data", metrics["borrowers_with_data"], "borrowers with checklist data"),
        ("Documents received", metrics["received_items"], f'of {metrics["applicable_items"]} applicable items'),
        ("Document progress", f'{metrics["document_progress_percent"]}%', "based on explicit Yes values"),
    ]
    metrics_html = "".join(
        f"""
        <article class="metric-card onboarding-metric">
          <span class="metric-label">{_e(label)}</span>
          <strong>{_e(value)}</strong>
          <small>{_e(description)}</small>
        </article>
        """
        for label, value, description in metric_cards
    )
    filter_panel = f"""
    <section class="panel panel--compact panel--filter-toolbar">
      <form id="onboarding-filter-form" method="get" action="/borrower-onboarding" class="filter-grid filter-grid--toolbar">
        {_select("status", "Status", _enum_options(reference_data["borrower_onboarding_statuses"]), filters.get("status", ""), placeholder="All statuses")}
        {_select("owner", "Owner", _user_options(reference_data), filters.get("owner", ""), placeholder="All owners")}
      </form>
      <div class="toolbar toolbar--dashboard">
        <div class="button-row">
          <button class="secondary-button" type="submit" form="onboarding-filter-form">Apply filters</button>
          <a class="ghost-button" href="/borrower-onboarding">Reset</a>
        </div>
        <div class="muted">Track every borrower from intake through go-live.</div>
      </div>
    </section>
    """

    borrower_rows = []
    for borrower in borrowers:
        percent = borrower["completion_percent"]
        progress_value = percent if percent is not None else 0
        progress_label = f"{percent}%" if percent is not None else "—"
        cadence = " · ".join(
            value for value in (
                borrower["onboarding_attestation"],
                borrower["onboarding_publishing"],
            ) if value
        ) or "—"
        contacts = borrower["onboarding_borrower_contacts"] or "—"
        latest_email = _format_date(borrower["onboarding_latest_email_date"]) if borrower["onboarding_latest_email_date"] else "—"
        borrower_rows.append(
            f"""
            <tr class="onboarding-overview-row">
              <td><a class="borrower-name-link" href="/borrower-onboarding/{borrower['id']}">{_e(borrower["name"])}</a><small>{_e(borrower["customer_name"])}</small></td>
              <td>
                <div class="checklist-progress"><span>{_e(progress_label)}</span><small>{_e(borrower["received_count"])} / {_e(borrower["applicable_count"] or "—")}</small></div>
                <div class="progress-track"><span style="width:{_e(progress_value)}%"></span></div>
              </td>
              <td>{_badge(borrower["onboarding_status"])}</td>
              <td>{_e(cadence)}</td>
              <td class="onboarding-contact">{_e(contacts)}</td>
              <td>{_e(latest_email)}</td>
              <td>{_e(borrower["onboarding_next_step"] or "—")}</td>
            </tr>
            """
        )
    borrower_table = (
        f"""
        <section class="panel panel--data onboarding-portfolio">
          <div class="panel-header"><h2>Borrower status overview</h2><span class="panel-meta">{len(borrowers)} borrowers</span></div>
          <div class="table-wrap"><table class="onboarding-table"><thead><tr><th>Borrower</th><th>Checklist</th><th>Status</th><th>Attestation · Publishing</th><th>Borrower contact</th><th>Latest email</th><th>Next step</th></tr></thead><tbody>{''.join(borrower_rows)}</tbody></table></div>
        </section>
        """
        if borrower_rows else '<div class="empty-state">No borrowers match the selected filters.</div>'
    )

    body = f"""
    <section class="onboarding-hero">
      <div>
        <span class="eyebrow">MainStreet portfolio</span>
        <h2>New customer onboarding</h2>
        <p>Move each borrower from handoff through configuration and go-live.</p>
      </div>
      <div class="onboarding-progress" aria-label="{_e(metrics['document_progress_percent'])}% of applicable documents received">
        <strong>{_e(metrics["document_progress_percent"])}%</strong>
        <span>documents</span>
      </div>
    </section>
    <section class="metrics metrics--onboarding">{metrics_html}</section>
    {filter_panel}
    {borrower_table}
    """
    return _page(
        title="New Customer Onboarding",
        body=body,
        user=user,
        active_nav="borrower-onboarding",
        nav_counts=nav_counts,
        flash=flash,
    )


def borrower_onboarding_detail_page(
    borrower: dict[str, Any],
    reference_data: dict[str, Any],
    user: dict[str, Any],
    nav_counts: dict[str, int],
    flash: str = "",
) -> str:
    can_edit = user["role"] in {"Admin", "Member"}
    percent = borrower["completion_percent"]
    progress_label = f"{percent}%" if percent is not None else "—"
    progress_value = percent if percent is not None else 0
    checklist_rows = []
    configuration_rows = []
    status_options = reference_data["borrower_data_statuses"]
    for item in borrower["checklist_items"]:
        options = ['<option value="">Not set</option>'] + [
            f'<option value="{_e(status)}"{_selected(status, item["data_status"] or "")}>{_e(status)}</option>'
            for status in status_options
        ]
        disabled = " disabled" if not can_edit else ""
        row = (
            f"""
            <tr>
              <td class="checklist-category">{_e(item["category"])}</td>
              <td class="checklist-object">{_e(item["item_name"])}</td>
              <td class="checklist-status-cell"><select name="status_{item['id']}" aria-label="Data received for {_e(item['item_name'])}"{disabled}>{''.join(options)}</select></td>
              <td class="checklist-note-cell"><input type="text" name="note_{item['id']}" value="{_e(item['note'] or '')}" placeholder="Add a note" aria-label="Note for {_e(item['item_name'])}"{disabled}></td>
            </tr>
            """
        )
        if item["category"] == "Configuration Steps":
            configuration_rows.append(
                f"""
                <tr>
                  <td class="checklist-object">{_e(item["item_name"])}</td>
                  <td class="checklist-status-cell"><select name="status_{item['id']}" aria-label="Status for {_e(item['item_name'])}"{disabled}>{''.join(options)}</select></td>
                  <td class="checklist-note-cell"><input type="text" name="note_{item['id']}" value="{_e(item['note'] or '')}" placeholder="Add a note" aria-label="Note for {_e(item['item_name'])}"{disabled}></td>
                </tr>
                """
            )
        else:
            checklist_rows.append(row)
    checklist_html = "".join(checklist_rows) or '<tr><td colspan="4" class="empty-cell">No checklist items are available yet.</td></tr>'
    configuration_html = "".join(configuration_rows) or '<tr><td colspan="4" class="empty-cell">No configuration steps are available yet.</td></tr>'
    facts = "".join(
        f"""
        <article class="borrower-fact">
          <span>{_e(label)}</span>
          <strong>{_e(value or "—")}</strong>
        </article>
        """
        for label, value in (
            ("Attestation", borrower["onboarding_attestation"]),
            ("Publishing", borrower["onboarding_publishing"]),
            ("Loan start", borrower["onboarding_loan_start"]),
            ("Latest email", _format_date(borrower["onboarding_latest_email_date"]) if borrower["onboarding_latest_email_date"] else "—"),
            ("Meeting", borrower["onboarding_meeting_status"]),
            ("Bank contacts", borrower["onboarding_bank_contacts"]),
            ("Borrower contacts", borrower["onboarding_borrower_contacts"]),
        )
    )
    body = f"""
    <div class="detail-breadcrumb"><a href="/borrower-onboarding">Borrower Onboarding</a><span>/</span><strong>{_e(borrower["name"])}</strong></div>
    <section class="borrower-record-hero">
      <div>
        <span class="eyebrow">{_e(borrower["customer_name"])}</span>
        <h2>{_e(borrower["name"])}</h2>
        <div class="borrower-record-hero__status">{_badge(borrower["onboarding_status"])}<span>{_e(borrower["owner_name"] or "Unassigned owner")}</span></div>
      </div>
      <div class="borrower-record-progress">
        <strong>{_e(progress_label)}</strong>
        <span>{_e(borrower["received_count"])} of {_e(borrower["applicable_count"] or "—")} applicable items received</span>
        <div class="progress-track"><span style="width:{_e(progress_value)}%"></span></div>
      </div>
    </section>
    <section class="borrower-facts">{facts}</section>
    <section class="panel panel--compact borrower-management-panel">
      <div class="panel-header"><div><span class="eyebrow">Internal tracking</span><h2>Onboarding management</h2></div></div>
      <form method="post" action="/borrower-onboarding/{borrower['id']}/update" class="form-grid borrower-management-form">
        <input type="hidden" name="csrf_token" value="{_e(user['csrf_token'])}">
        <input type="hidden" name="return_to" value="/borrower-onboarding/{borrower['id']}">
        {_select("status", "Status", _enum_options(reference_data["borrower_onboarding_statuses"]), borrower["onboarding_status"])}
        {_select("owner_user_id", "Owner", _user_options(reference_data), str(borrower["onboarding_owner_user_id"] or ""), placeholder="Unassigned")}
        {_date_input("target_date", "Target go-live", borrower["onboarding_target_date"] or "")}
        {_textarea("next_step", "Next step", borrower["onboarding_next_step"] or "", rows=2, placeholder="Record the next action for this borrower")}
        <div class="field field--full"><span class="field-label">Ongoing borrower reporting</span></div>
        {_select("reporting_mode", "Customer Success by-borrower report", _enum_options(reference_data["borrower_reporting_modes"]), borrower["customer_success_reporting_mode"] or "", placeholder="Select API or upload")}
        {_text_input("accounting_system", "Accounting system", borrower["customer_success_accounting_system"] or "", placeholder="e.g. QuickBooks, NetSuite, Sage")}
        {_text_input("next_submission", "Next submission", borrower["customer_success_next_submission"] or "", placeholder="e.g. Q4 2026 financials")}
        {_date_input("next_submission_date", "Next submission date", borrower["customer_success_next_submission_date"] or "")}
        <div class="field field--full">{_textarea("customer_success_commentary", "Customer Success commentary / issues", borrower["customer_success_commentary"] or "", rows=3, placeholder="Record borrower context, risks, blockers, and recent CS commentary")}</div>
        <button class="primary-button" type="submit"{' disabled' if not can_edit else ''}>Save changes</button>
      </form>
    </section>
    <section class="borrower-record-layout">
      <div class="panel panel--data borrower-record-checklist">
        <form method="post" action="/borrower-onboarding/{borrower['id']}/items" class="borrower-checklist-form">
          <input type="hidden" name="csrf_token" value="{_e(user['csrf_token'])}">
          <div class="panel-header">
            <div><span class="eyebrow">Onboarding data</span><h2>Document checklist</h2><p class="muted">Set a status and keep supporting context in the note field.</p></div>
            <div class="button-row"><a class="ghost-button" href="{_e(borrower['onboarding_source_url'])}" target="_blank" rel="noreferrer">Open workbook</a><button class="primary-button" type="submit"{' disabled' if not can_edit else ''}>Save checklist</button></div>
          </div>
          <div class="table-wrap"><table><thead><tr><th>Category</th><th>Data object</th><th>Status</th><th>Note</th></tr></thead><tbody>{checklist_html}</tbody></table></div>
        </form>
      </div>
      <div class="panel panel--data borrower-record-checklist borrower-config-steps">
        <div class="panel-header"><div><span class="eyebrow">Configuration workflow</span><h2>Configuration steps</h2><p class="muted">Track the implementation work required before the borrower is ready for go-live.</p></div></div>
        <div class="table-wrap"><table><thead><tr><th>Step</th><th>Progress</th><th>Note</th></tr></thead><tbody>{configuration_html}</tbody></table></div>
      </div>
      <aside class="borrower-record-sidebar">
        <section class="panel panel--compact borrower-email-panel">
          <div class="panel-header"><div><span class="eyebrow">Conversation notes</span><h2>Email context</h2></div></div>
          <form method="post" action="/borrower-onboarding/{borrower['id']}/email-context" class="borrower-email-form">
            <input type="hidden" name="csrf_token" value="{_e(user['csrf_token'])}">
            {_textarea("email_context", "Notes", borrower["onboarding_email_context"] or "", rows=10, placeholder="Record relevant email context for this borrower")}
            <button class="primary-button" type="submit"{' disabled' if not can_edit else ''}>Save email context</button>
          </form>
        </section>
      </aside>
    </section>
    """
    return _page(
        title=f'{borrower["name"]} Onboarding',
        body=body,
        user=user,
        active_nav="borrower-onboarding",
        nav_counts=nav_counts,
        flash=flash,
    )


def _customer_form(values: dict[str, str], reference_data: dict[str, Any], csrf_token: str, action: str, submit_label: str, errors: dict[str, str] | None = None) -> str:
    errors = errors or {}
    return f"""
    <form method="post" action="{_e(action)}" class="form-grid">
      <input type="hidden" name="csrf_token" value="{_e(csrf_token)}">
      {_text_input("name", "Customer name", values.get("name", ""), errors.get("name", ""), placeholder="Northstar Commercial Bank")}
      {_select("account_owner_user_id", "Account owner", _user_options(reference_data), values.get("account_owner_user_id", ""), errors.get("account_owner_user_id", ""))}
      {_select("lifecycle_stage", "Lifecycle stage", _enum_options(reference_data["lifecycle_stages"]), values.get("lifecycle_stage", ""), errors.get("lifecycle_stage", ""))}
      {_select("health", "Health", _enum_options(reference_data["health_options"]), values.get("health", ""), errors.get("health", ""))}
      {_date_input("next_meeting_at", "Next meeting", values.get("next_meeting_at", ""), errors.get("next_meeting_at", ""))}
      {_date_input("target_go_live_date", "Target go-live", values.get("target_go_live_date", ""), errors.get("target_go_live_date", ""))}
      {_date_input("renewal_date", "Renewal date", values.get("renewal_date", ""), errors.get("renewal_date", ""))}
      {_date_input("last_meaningful_touch_at", "Last meaningful touch", values.get("last_meaningful_touch_at", ""), errors.get("last_meaningful_touch_at", ""))}
      {_textarea("health_note", "Health note", values.get("health_note", ""), errors.get("health_note", ""), rows=3)}
      {_textarea("success_objectives", "Success objectives", values.get("success_objectives", ""), errors.get("success_objectives", ""), rows=4)}
      {_textarea("risks", "Risks", values.get("risks", ""), errors.get("risks", ""), rows=4)}
      <div class="field field--full">
        {_checkbox("archived", "Archive customer and pause future ingestion", values.get("archived", "0") == "1")}
      </div>
      <div class="field field--actions field--full">
        <span>Customer record</span>
        <div class="button-row"><button class="primary-button" type="submit">{_e(submit_label)}</button></div>
      </div>
    </form>
    """


def customer_detail_page(
    detail: dict[str, Any] | None,
    reference_data: dict[str, Any],
    user: dict[str, Any],
    nav_counts: dict[str, int],
    *,
    form_values: dict[str, str],
    form_errors: dict[str, str] | None = None,
    contact_errors: dict[str, str] | None = None,
    borrower_errors: dict[str, str] | None = None,
    flash: str = "",
    is_new: bool = False,
) -> str:
    customer = detail["customer"] if detail else None
    body = f"""
    <section class="panel panel--record">
      <div class="panel-header">
        <div>
          <h2>{_e('Create customer' if is_new else customer['name'])}</h2>
          <p class="muted">{_e('Set portfolio context, milestones, and ownership.' if is_new else customer['owner_name'] + ' · ' + customer['lifecycle_stage'])}</p>
        </div>
        {'' if is_new else '<a class="ghost-button" href="/customers">Back to customers</a>'}
      </div>
      {_customer_form(form_values, reference_data, user["csrf_token"], '/customers/create' if is_new else f'/customers/{customer["id"]}/update', 'Create customer' if is_new else 'Save customer', form_errors)}
    </section>
    """

    if detail and customer:
        contact_errors = contact_errors or {}
        borrower_errors = borrower_errors or {}
        contacts_table = _simple_table(
            ["Name", "Email", "Role", "Approved source", "Active"],
            [
                [
                    _e(contact["name"]),
                    _e(contact["email"]),
                    _e(contact["role_or_title"]),
                    "Yes" if contact["approved_for_gmail_ingestion"] else "No",
                    "Yes" if contact["active"] else "No",
                ]
                for contact in detail["contacts"]
            ],
            empty="No contacts yet.",
        )
        borrower_cards = "".join(
            f"""
            <article class="borrower-config-card">
              <form method="post" action="/customers/{customer["id"]}/borrowers/{borrower["id"]}/update" class="form-grid form-grid--compact">
                <input type="hidden" name="csrf_token" value="{_e(user["csrf_token"])}">
                {_text_input("name", "Borrower", borrower["name"], borrower_errors.get("name", ""))}
                {_text_input("external_reference_url", "Reference URL", borrower["external_reference_url"] or "", borrower_errors.get("external_reference_url", ""))}
                <div class="field field--actions">
                  <span>Status</span>
                  {_checkbox("active", "Active", bool(borrower["active"]))}
                </div>
                <div class="field field--actions">
                  <span>Configure</span>
                  <div class="button-row">
                    <button class="secondary-button" type="submit">Save</button>
                  </div>
                </div>
              </form>
              <form method="post" action="/customers/{customer["id"]}/borrowers/{borrower["id"]}/delete" class="borrower-delete-form">
                <input type="hidden" name="csrf_token" value="{_e(user["csrf_token"])}">
                <button class="ghost-button ghost-button--danger" type="submit">Delete borrower</button>
              </form>
            </article>
            """
            for borrower in detail["borrowers"]
        ) or '<div class="empty-state">No borrowers yet.</div>'
        open_tickets = _simple_table(
            ["Issue", "Status", "Priority", "Owner", "Due"],
            [
                [
                    f'<a href="/issues/{ticket["id"]}">{_e(ticket["issue_key"])} · {_e(ticket["title"])}</a>',
                    _badge(ticket["status"]),
                    _badge(ticket["priority"]),
                    _e(ticket["owner_name"]),
                    _e(_format_date(ticket["due_date"])),
                ]
                for ticket in detail["tickets"]
            ],
            empty="No issues for this customer yet.",
        )
        follow_ups = _simple_table(
            ["Issue", "Status", "Last request", "Next follow-up"],
            [
                [
                    f'<a href="/issues/{ticket["id"]}">{_e(ticket["issue_key"])} · {_e(ticket["title"])}</a>',
                    _badge(ticket["status"]),
                    _e(_format_date(ticket["last_request_at"])),
                    _e(_format_date(ticket["next_follow_up_date"])),
                ]
                for ticket in detail["follow_ups"]
            ],
            empty="No follow-ups are currently queued.",
        )
        borrower_updates = _simple_table(
            ["Update", "Borrower", "Status", "Impact", "Owner", "Target"],
            [
                [
                    f'<a href="/borrower-updates/{item["id"]}">{_e(item["title"])}</a>',
                    _e(item["borrower_name"] or "No borrower mapped"),
                    _badge(item["status"]),
                    _badge(item["impact"]),
                    _e(item["owner_name"]),
                    _e(_format_date(item["target_date"])),
                ]
                for item in detail["borrower_updates"]
            ],
            empty="No borrower updates are tracked for this customer.",
        )
        activity = _simple_table(
            ["Source", "Timestamp", "Processing", "Excerpt"],
            [
                [
                    f'<a href="{_e(item["source_permalink"])}" target="_blank" rel="noreferrer">{_e(item["subject_or_channel"])}</a>',
                    _e(_format_datetime(item["message_timestamp"])),
                    _badge(item["review_status"] or item["processing_status"]),
                    _e(item["excerpt"]),
                ]
                for item in detail["recent_activity"]
            ],
            empty="No recent source activity is stored.",
        )
        monitored_sources = _simple_table(
            ["Source type", "Display name", "Enabled", "Last successful sync", "Lookback"],
            [
                [
                    _e(_labelize(source["source_type"])),
                    _e(source["display_name"]),
                    "Yes" if source["enabled"] else "No",
                    _e(_format_datetime(source["last_successful_sync_at"])),
                    f'{source["initial_lookback_days"]} days',
                ]
                for source in detail["monitored_sources"]
            ],
            empty="No monitored sources configured.",
        )

        body += f"""
        <section class="detail-grid detail-grid--customer">
          <section class="panel panel--data">
            <div class="panel-header"><h2>Contacts</h2></div>
            {contacts_table}
            <form method="post" action="/customers/{customer["id"]}/contacts" class="form-grid">
              <input type="hidden" name="csrf_token" value="{_e(user["csrf_token"])}">
              {_text_input("name", "Name", "", contact_errors.get("name", ""))}
              {_text_input("email", "Email", "", contact_errors.get("email", ""))}
              {_text_input("role_or_title", "Role or title", "", contact_errors.get("role_or_title", ""))}
              <div class="field field--full">
                {_checkbox("approved_for_gmail_ingestion", "Approved Gmail ingestion source", False)}
                {_checkbox("active", "Active contact", True)}
              </div>
              <div class="field field--actions field--full"><span>New contact</span><div class="button-row"><button class="secondary-button" type="submit">Add contact</button></div></div>
            </form>
          </section>
          <section class="panel panel--data">
            <div class="panel-header"><h2>Borrowers</h2></div>
            <div class="borrower-config-list">{borrower_cards}</div>
            <form method="post" action="/customers/{customer["id"]}/borrowers" class="form-grid">
              <input type="hidden" name="csrf_token" value="{_e(user["csrf_token"])}">
              {_text_input("name", "Name", "", borrower_errors.get("name", ""))}
              {_text_input("external_reference_url", "Reference URL", "", borrower_errors.get("external_reference_url", ""))}
              <div class="field field--full">
                {_checkbox("active", "Active borrower", True)}
              </div>
              <div class="field field--actions field--full"><span>New borrower</span><div class="button-row"><button class="secondary-button" type="submit">Add borrower</button></div></div>
            </form>
          </section>
        </section>
        <section class="detail-grid detail-grid--customer">
          <section class="panel panel--data"><div class="panel-header"><h2>Open issues</h2></div>{open_tickets}</section>
          <section class="panel panel--data"><div class="panel-header"><h2>Follow-ups</h2></div>{follow_ups}</section>
        </section>
        <section class="panel panel--data">
          <div class="panel-header">
            <h2>Borrower updates</h2>
            <a class="ghost-button" href="/borrower-updates/new">Create update</a>
          </div>
          {borrower_updates}
        </section>
        <section class="detail-grid detail-grid--customer">
          <section class="panel panel--data"><div class="panel-header"><h2>Recent source activity</h2></div>{activity}</section>
          <section class="panel panel--data"><div class="panel-header"><h2>Monitored sources</h2></div>{monitored_sources}</section>
        </section>
        """
    return _page(title="Customer Detail" if not is_new else "Create Customer", body=body, user=user, active_nav="customers", nav_counts=nav_counts, flash=flash)


def follow_ups_page(
    follow_ups: list[dict[str, Any]],
    reference_data: dict[str, Any],
    filters: dict[str, str],
    user: dict[str, Any],
    nav_counts: dict[str, int],
    flash: str = "",
) -> str:
    filter_form = f"""
    <section class="panel panel--compact panel--filter-toolbar">
      <form method="get" action="/follow-ups" class="filter-grid filter-grid--toolbar">
        {_select("customer", "Customer", _customer_options(reference_data), filters.get("customer", ""), placeholder="All customers")}
        {_select("owner", "Owner", _user_options(reference_data), filters.get("owner", ""), placeholder="All owners")}
        <div class="field field--actions">
          <span>Follow-up scope</span>
          <div class="button-row">
            <button class="secondary-button" type="submit">Apply filters</button>
            <a class="ghost-button" href="/follow-ups">Reset</a>
          </div>
        </div>
      </form>
    </section>
    """
    table = _simple_table(
        ["Issue", "Customer", "Owner", "Waiting on", "Last request", "Next follow-up", "Status"],
        [
            [
                f'<a href="/issues/{item["id"]}">{_e(item["issue_key"])} · {_e(item["title"])}</a>',
                _e(item["customer_name"]),
                _e(item["owner_name"]),
                _e(item["waiting_on_contact_name"] or item["waiting_on_text"] or _labelize(item["waiting_on_type"])),
                _e(_format_date(item["last_request_at"])),
                _e(_format_date(item["next_follow_up_date"])),
                _badge(item["status"]),
            ]
            for item in follow_ups
        ],
        empty="No follow-up work is queued.",
    )
    body = filter_form + f'<section class="panel panel--data"><div class="panel-header"><h2>Follow-up queue</h2><span class="panel-meta">{len(follow_ups)} issues</span></div>{table}</section>'
    return _page(title="Follow-ups", body=body, user=user, active_nav="follow-ups", nav_counts=nav_counts, flash=flash)


def admin_page(summary: dict[str, Any], user: dict[str, Any], nav_counts: dict[str, int], filters: dict[str, str] | None = None, flash: str = "") -> str:
    scope = summary.get("mainstreet_scope", {})
    users_table = _simple_table(
        ["Name", "Email", "Role", "Active"],
        [[_e(item["name"]), _e(item["email"]), _badge(item["role"]), "Yes" if item["active"] else "No"] for item in summary["users"]],
        empty="No users found.",
    )
    sources_table = _simple_table(
        ["Customer", "Source type", "Display name", "Enabled", "Last sync", "Lookback"],
        [
            [
                _e(item["customer_name"] or "Shared source"),
                _e(_labelize(item["source_type"])),
                _e(item["display_name"]),
                "Yes" if item["enabled"] else "No",
                _e(_format_datetime(item["last_successful_sync_at"])),
                f'{item["initial_lookback_days"]} days',
            ]
            for item in summary["sources"]
        ],
        empty="No sources are configured.",
    )
    sync_table = _simple_table(
        ["Source", "Trigger", "Status", "Started", "Completed", "Messages", "Candidates", "Error"],
        [
            [
                _e(item["display_name"] or item["source_type"]),
                _e(item["trigger_type"]),
                _badge(item["status"]),
                _e(_format_datetime(item["started_at"])),
                _e(_format_datetime(item["completed_at"])),
                _e(item["messages_examined"]),
                _e(item["candidates_created"]),
                _e(item["error_summary"] or ""),
            ]
            for item in summary["sync_runs"]
        ],
        empty="No sync runs recorded yet.",
    )
    categories = "".join(f'<span class="tag">{_e(category)}</span>' for category in summary["categories"])
    body = f"""
    {_mainstreet_scope_panel(scope, filters or {}, user["csrf_token"], "/admin/refresh", include_page_refresh=True)}
    <section class="detail-grid detail-grid--customer">
      <section class="panel panel--data">
        <div class="panel-header"><h2>Users</h2></div>
        {users_table}
      </section>
      <section class="panel panel--data panel--taxonomy">
        <div class="panel-header"><h2>Task taxonomy</h2></div>
        <div class="tag-row">{categories}</div>
        <p class="muted">Phase 1 keeps category management in code for simplicity and auditability.</p>
      </section>
    </section>
    <section class="panel panel--data">
      <div class="panel-header"><h2>Monitored sources</h2></div>
      {sources_table}
    </section>
    <section class="panel panel--data">
      <div class="panel-header"><h2>Synchronization history</h2></div>
        {sync_table}
      </section>
    """
    return _page(title="Administration", body=body, user=user, active_nav="admin", nav_counts=nav_counts, flash=flash)


def error_page(title: str, message: str, user: dict[str, Any] | None = None, nav_counts: dict[str, int] | None = None) -> str:
    body = f'<section class="panel"><div class="empty-state"><h2>{_e(title)}</h2><p>{_e(message)}</p></div></section>'
    return _page(title=title, body=body, user=user, active_nav="", nav_counts=nav_counts)
