PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_token TEXT NOT NULL UNIQUE,
    csrf_token TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    account_owner_user_id INTEGER NOT NULL REFERENCES users(id),
    lifecycle_stage TEXT NOT NULL,
    health TEXT NOT NULL,
    health_note TEXT,
    success_objectives TEXT,
    risks TEXT,
    next_meeting_at TEXT,
    target_go_live_date TEXT,
    renewal_date TEXT,
    last_meaningful_touch_at TEXT,
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS borrowers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    external_reference_url TEXT,
    onboarding_status TEXT NOT NULL DEFAULT 'Not started',
    onboarding_owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    onboarding_target_date TEXT,
    onboarding_next_step TEXT,
    onboarding_source_url TEXT,
    onboarding_publishing TEXT,
    onboarding_attestation TEXT,
    onboarding_loan_start TEXT,
    onboarding_latest_email_date TEXT,
    onboarding_latest_email_excerpt TEXT,
    onboarding_email_context TEXT,
    onboarding_meeting_status TEXT,
    onboarding_bank_contacts TEXT,
    onboarding_borrower_contacts TEXT,
    customer_success_reporting_mode TEXT,
    customer_success_next_submission TEXT,
    customer_success_next_submission_date TEXT,
    customer_success_accounting_system TEXT,
    customer_success_commentary TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS borrower_onboarding_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    borrower_id INTEGER NOT NULL REFERENCES borrowers(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    item_name TEXT NOT NULL,
    status_detail TEXT,
    data_status TEXT,
    note TEXT,
    source_status_detail TEXT,
    user_edited INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(borrower_id, item_name)
);

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    role_or_title TEXT,
    approved_for_gmail_ingestion INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS borrower_updates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    borrower_id INTEGER REFERENCES borrowers(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    update_type TEXT NOT NULL,
    status TEXT NOT NULL,
    impact TEXT NOT NULL,
    owner_user_id INTEGER NOT NULL REFERENCES users(id),
    requested_by TEXT,
    source_reference TEXT,
    target_date TEXT,
    completed_at TEXT,
    summary TEXT,
    next_step TEXT,
    created_by_user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS monitored_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    source_type TEXT NOT NULL,
    external_source_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    last_successful_sync_at TEXT,
    sync_cursor TEXT,
    initial_lookback_days INTEGER NOT NULL DEFAULT 7,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type TEXT NOT NULL,
    external_message_id TEXT NOT NULL,
    external_thread_id TEXT,
    monitored_source_id INTEGER REFERENCES monitored_sources(id) ON DELETE SET NULL,
    customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    author_name TEXT,
    author_identifier TEXT,
    subject_or_channel TEXT,
    message_timestamp TEXT NOT NULL,
    source_permalink TEXT,
    excerpt TEXT,
    content_hash TEXT,
    processing_status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(source_type, external_message_id)
);

CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    primary_source_message_id INTEGER NOT NULL REFERENCES source_messages(id) ON DELETE CASCADE,
    proposed_customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    proposed_borrower_id INTEGER REFERENCES borrowers(id) ON DELETE SET NULL,
    proposed_title TEXT NOT NULL,
    proposed_description TEXT,
    proposed_category TEXT,
    proposed_owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    proposed_status TEXT,
    proposed_priority TEXT,
    proposed_due_date TEXT,
    proposed_waiting_on_type TEXT DEFAULT 'none',
    proposed_waiting_on_contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    proposed_waiting_on_text TEXT,
    proposed_next_follow_up_date TEXT,
    actionability_reason TEXT NOT NULL,
    confidence TEXT NOT NULL,
    duplicate_ticket_id INTEGER REFERENCES tickets(id) ON DELETE SET NULL,
    review_status TEXT NOT NULL DEFAULT 'Unreviewed',
    reviewed_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TEXT,
    dismissal_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    borrower_id INTEGER REFERENCES borrowers(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    description TEXT,
    category TEXT NOT NULL,
    owner_user_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL,
    priority TEXT NOT NULL,
    due_date TEXT,
    waiting_on_type TEXT NOT NULL DEFAULT 'none',
    waiting_on_contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    waiting_on_text TEXT,
    last_request_at TEXT,
    next_follow_up_date TEXT,
    next_action TEXT,
    resolution_note TEXT,
    completed_at TEXT,
    closed_at TEXT,
    created_by_user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ticket_source_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    source_message_id INTEGER NOT NULL REFERENCES source_messages(id) ON DELETE CASCADE,
    candidate_id INTEGER REFERENCES candidates(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    UNIQUE(ticket_id, source_message_id)
);

CREATE TABLE IF NOT EXISTS ticket_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    author_user_id INTEGER NOT NULL REFERENCES users(id),
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER NOT NULL REFERENCES users(id),
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    before_json TEXT,
    after_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type TEXT NOT NULL,
    monitored_source_id INTEGER REFERENCES monitored_sources(id) ON DELETE SET NULL,
    trigger_type TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    status TEXT NOT NULL,
    messages_examined INTEGER NOT NULL DEFAULT 0,
    messages_created INTEGER NOT NULL DEFAULT 0,
    candidates_created INTEGER NOT NULL DEFAULT 0,
    error_summary TEXT
);

CREATE INDEX IF NOT EXISTS idx_tickets_customer_id ON tickets(customer_id);
CREATE INDEX IF NOT EXISTS idx_tickets_owner_user_id ON tickets(owner_user_id);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status);
CREATE INDEX IF NOT EXISTS idx_candidates_review_status ON candidates(review_status);
CREATE INDEX IF NOT EXISTS idx_source_messages_customer_id ON source_messages(customer_id);
CREATE INDEX IF NOT EXISTS idx_monitored_sources_customer_id ON monitored_sources(customer_id);
CREATE INDEX IF NOT EXISTS idx_contacts_customer_id ON contacts(customer_id);
CREATE INDEX IF NOT EXISTS idx_borrower_updates_customer_id ON borrower_updates(customer_id);
CREATE INDEX IF NOT EXISTS idx_borrower_updates_borrower_id ON borrower_updates(borrower_id);
CREATE INDEX IF NOT EXISTS idx_borrower_updates_status ON borrower_updates(status);
CREATE INDEX IF NOT EXISTS idx_borrower_onboarding_items_borrower_id ON borrower_onboarding_items(borrower_id);
