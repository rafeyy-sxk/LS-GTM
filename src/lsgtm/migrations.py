from __future__ import annotations

from typing import Any

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    domain TEXT UNIQUE,
    owner_id TEXT,
    next_eligible_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    contact_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    service_interest TEXT NOT NULL,
    email TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT 'new',
    qualification TEXT NOT NULL DEFAULT 'pending',
    qualification_reason TEXT NOT NULL DEFAULT '',
    do_not_contact INTEGER NOT NULL DEFAULT 0,
    sequence_status TEXT NOT NULL DEFAULT 'idle',
    last_reply_class TEXT,
    last_replied_at TEXT,
    next_eligible_at TEXT,
    owner_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    claim TEXT NOT NULL,
    source_url TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0,
    owner_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    activity_type TEXT NOT NULL,
    note TEXT NOT NULL,
    owner_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    channel TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_review',
    review_note TEXT NOT NULL DEFAULT '',
    owner_id TEXT,
    created_at TEXT NOT NULL,
    reviewed_at TEXT
);
CREATE TABLE IF NOT EXISTS system_controls (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    discovery_enabled INTEGER NOT NULL DEFAULT 1,
    discovery_daily_target INTEGER NOT NULL DEFAULT 1000,
    outreach_mode TEXT NOT NULL DEFAULT 'DRAFT_ONLY'
        CHECK (outreach_mode IN ('DRAFT_ONLY', 'AUTO_SEND', 'PAUSED')),
    sends_per_inbox_min INTEGER NOT NULL DEFAULT 25,
    sends_per_inbox_max INTEGER NOT NULL DEFAULT 30,
    reaudit_cooldown_days INTEGER NOT NULL DEFAULT 75,
    daily_api_budget_usd NUMERIC NOT NULL DEFAULT 5.00,
    max_bounce_rate NUMERIC NOT NULL DEFAULT 0.03,
    pause_reason TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS suppression_list (
    id INTEGER PRIMARY KEY,
    email TEXT UNIQUE,
    domain TEXT,
    reason TEXT NOT NULL CHECK (reason IN ('UNSUBSCRIBE', 'BOUNCE', 'MANUAL')),
    source_lead_id INTEGER REFERENCES leads(id) ON DELETE SET NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sequence_steps (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    step_number INTEGER NOT NULL,
    channel TEXT NOT NULL DEFAULT 'email',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'sent', 'paused', 'cancelled', 'completed')),
    scheduled_at TEXT,
    completed_at TEXT,
    pause_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reply_events (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER REFERENCES leads(id) ON DELETE SET NULL,
    sender_email TEXT NOT NULL DEFAULT '',
    sender_domain TEXT NOT NULL DEFAULT '',
    classification TEXT NOT NULL
        CHECK (classification IN (
            'INTERESTED', 'OBJECTION', 'OUT_OF_OFFICE',
            'NOT_INTERESTED', 'UNSUBSCRIBE', 'BOUNCE'
        )),
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    event_type TEXT NOT NULL DEFAULT 'reply',
    is_hard_bounce INTEGER NOT NULL DEFAULT 0,
    action_taken TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sending_domains (
    id INTEGER PRIMARY KEY,
    domain TEXT NOT NULL UNIQUE,
    dkim_selector TEXT NOT NULL DEFAULT 'default',
    spf_valid INTEGER,
    dkim_valid INTEGER,
    dmarc_valid INTEGER,
    blacklist_status TEXT NOT NULL DEFAULT 'unchecked',
    sent_count INTEGER NOT NULL DEFAULT 0,
    bounce_count INTEGER NOT NULL DEFAULT 0,
    bounce_rate NUMERIC NOT NULL DEFAULT 0,
    last_checked_at TEXT,
    last_failure_reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'unknown'
        CHECK (status IN ('healthy', 'failing', 'unknown')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS domain_health_checks (
    id INTEGER PRIMARY KEY,
    domain TEXT NOT NULL,
    spf_valid INTEGER NOT NULL DEFAULT 0,
    dkim_valid INTEGER NOT NULL DEFAULT 0,
    dmarc_valid INTEGER NOT NULL DEFAULT 0,
    blacklist_status TEXT NOT NULL DEFAULT 'unchecked',
    bounce_rate NUMERIC NOT NULL DEFAULT 0,
    passed INTEGER NOT NULL DEFAULT 0,
    failure_reason TEXT NOT NULL DEFAULT '',
    checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS system_alerts (
    id INTEGER PRIMARY KEY,
    severity TEXT NOT NULL DEFAULT 'warning'
        CHECK (severity IN ('info', 'warning', 'critical')),
    source TEXT NOT NULL,
    message TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    acknowledged INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS upwork_profiles (
    id INTEGER PRIMARY KEY,
    owner_id TEXT NOT NULL,
    upwork_user_id TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL DEFAULT '',
    profile_url TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    skills_json TEXT NOT NULL DEFAULT '[]',
    oauth_state TEXT NOT NULL DEFAULT '',
    access_token_ref TEXT NOT NULL DEFAULT '',
    refresh_token_ref TEXT NOT NULL DEFAULT '',
    token_expires_at TEXT,
    status TEXT NOT NULL DEFAULT 'disconnected'
        CHECK (status IN ('disconnected', 'pending_oauth', 'connected', 'error')),
    last_error TEXT NOT NULL DEFAULT '',
    last_synced_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(owner_id)
);
CREATE TABLE IF NOT EXISTS upwork_jobs (
    id INTEGER PRIMARY KEY,
    owner_id TEXT NOT NULL,
    upwork_job_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    job_url TEXT NOT NULL DEFAULT '',
    budget_text TEXT NOT NULL DEFAULT '',
    client_country TEXT NOT NULL DEFAULT '',
    skills_json TEXT NOT NULL DEFAULT '[]',
    published_at TEXT,
    status TEXT NOT NULL DEFAULT 'new'
        CHECK (status IN ('new', 'reviewed', 'converted', 'skipped')),
    created_at TEXT NOT NULL,
    UNIQUE(owner_id, upwork_job_id)
);
CREATE TABLE IF NOT EXISTS niche_keywords (
    id INTEGER PRIMARY KEY,
    keyword TEXT NOT NULL UNIQUE,
    weight INTEGER NOT NULL DEFAULT 10,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS buying_signals (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL
        CHECK (source IN ('hackernews', 'reddit', 'x', 'upwork', 'linkedin', 'web', 'csv', 'remoteok', 'wwr')),
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    company_name TEXT NOT NULL DEFAULT '',
    company_domain TEXT NOT NULL DEFAULT '',
    contact_email TEXT NOT NULL DEFAULT '',
    matched_keywords_json TEXT NOT NULL DEFAULT '[]',
    budget_signal TEXT NOT NULL DEFAULT '',
    gap_summary TEXT NOT NULL DEFAULT '',
    recommended_fix TEXT NOT NULL DEFAULT '',
    confidence_score INTEGER NOT NULL DEFAULT 0,
    audit_passed INTEGER NOT NULL DEFAULT 0,
    intent_label TEXT NOT NULL DEFAULT 'unknown',
    reject_reason TEXT NOT NULL DEFAULT '',
    published_at TEXT,
    converted_lead_id INTEGER,
    owner_id TEXT,
    status TEXT NOT NULL DEFAULT 'new'
        CHECK (status IN ('new', 'qualified', 'rejected', 'converted')),
    created_at TEXT NOT NULL,
    UNIQUE(source, external_id)
);
CREATE TABLE IF NOT EXISTS ai_provider_attempts (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL,
    task TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    utc_day TEXT NOT NULL,
    status TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    reserved_usd NUMERIC NOT NULL DEFAULT 0,
    daily_spend_usd NUMERIC NOT NULL DEFAULT 0,
    error_code TEXT NOT NULL DEFAULT '',
    fallback_reason TEXT NOT NULL DEFAULT '',
    retry_at TEXT,
    owner_id TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS ai_daily_spend (
    utc_day TEXT PRIMARY KEY,
    spent_usd NUMERIC NOT NULL DEFAULT 0,
    reserved_usd NUMERIC NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ai_provider_state (
    provider TEXT PRIMARY KEY,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    cooldown_until TEXT,
    last_error_code TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_attempts_run_id ON ai_provider_attempts(run_id);
CREATE INDEX IF NOT EXISTS idx_ai_attempts_created_at ON ai_provider_attempts(created_at);
CREATE INDEX IF NOT EXISTS idx_suppression_domain ON suppression_list(domain);
CREATE INDEX IF NOT EXISTS idx_sequence_steps_lead_id ON sequence_steps(lead_id);
CREATE INDEX IF NOT EXISTS idx_reply_events_lead_id ON reply_events(lead_id);
CREATE INDEX IF NOT EXISTS idx_domain_checks_domain ON domain_health_checks(domain);
CREATE INDEX IF NOT EXISTS idx_system_alerts_created_at ON system_alerts(created_at);
CREATE INDEX IF NOT EXISTS idx_upwork_jobs_owner_id ON upwork_jobs(owner_id);
CREATE INDEX IF NOT EXISTS idx_buying_signals_score ON buying_signals(confidence_score DESC);
CREATE TABLE IF NOT EXISTS send_queue (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    draft_id INTEGER REFERENCES drafts(id) ON DELETE SET NULL,
    sequence_step_id INTEGER REFERENCES sequence_steps(id) ON DELETE SET NULL,
    inbox_address TEXT NOT NULL DEFAULT '',
    to_email TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'sending', 'sent', 'blocked', 'failed', 'cancelled')),
    send_approved INTEGER NOT NULL DEFAULT 0,
    blocked_reason TEXT NOT NULL DEFAULT '',
    provider_message_id TEXT NOT NULL DEFAULT '',
    owner_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sent_at TEXT
);
CREATE TABLE IF NOT EXISTS inbox_cursors (
    inbox_address TEXT PRIMARY KEY,
    last_uid TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS enrichment_results (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    company_domain TEXT NOT NULL DEFAULT '',
    contact_email TEXT NOT NULL DEFAULT '',
    mx_valid INTEGER NOT NULL DEFAULT 0,
    verifier_status TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    owner_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS unsubscribe_tokens (
    token TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    lead_id INTEGER REFERENCES leads(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_send_queue_status ON send_queue(status);
CREATE INDEX IF NOT EXISTS idx_send_queue_lead_id ON send_queue(lead_id);
CREATE INDEX IF NOT EXISTS idx_enrichment_lead_id ON enrichment_results(lead_id);
CREATE TABLE IF NOT EXISTS secret_store (
    ref TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS service_profiles (
    service_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    keywords_json TEXT NOT NULL DEFAULT '[]',
    pain_json TEXT NOT NULL DEFAULT '[]',
    negative_json TEXT NOT NULL DEFAULT '[]',
    budget_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS site_audits (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    score INTEGER NOT NULL DEFAULT 0,
    result_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS linkedin_tasks (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    profile_url TEXT NOT NULL DEFAULT '',
    connection_note TEXT NOT NULL DEFAULT '',
    dm_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS call_tasks (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    phone TEXT NOT NULL DEFAULT '',
    script TEXT NOT NULL DEFAULT '',
    outcome TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS intent_signals (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    company_name TEXT NOT NULL DEFAULT '',
    company_domain TEXT NOT NULL DEFAULT '',
    role_title TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    remote_status TEXT NOT NULL DEFAULT 'unknown',
    work_mode TEXT NOT NULL DEFAULT 'unknown',
    signal_type TEXT NOT NULL DEFAULT 'pain',
    community_id TEXT NOT NULL DEFAULT '',
    compensation TEXT NOT NULL DEFAULT '',
    posted_at TEXT,
    source_url TEXT NOT NULL,
    snippet TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    service_id TEXT NOT NULL DEFAULT '',
    fit_score INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'new',
    reject_reason TEXT NOT NULL DEFAULT '',
    lead_id INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE(source, external_id)
);
CREATE TABLE IF NOT EXISTS community_sources (
    community_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    adapter TEXT NOT NULL,
    url TEXT NOT NULL,
    keywords_json TEXT NOT NULL DEFAULT '[]',
    enabled INTEGER NOT NULL DEFAULT 1,
    last_run_at TEXT,
    last_status TEXT NOT NULL DEFAULT 'idle',
    last_error TEXT NOT NULL DEFAULT '',
    signal_count INTEGER NOT NULL DEFAULT 0,
    qualified_yield INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS filter_presets (
    preset_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    owner_label TEXT NOT NULL DEFAULT 'owner',
    filters_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS motions (
    motion_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    signal_type TEXT NOT NULL,
    steps_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dossier_evidence (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER,
    signal_id INTEGER,
    claim TEXT NOT NULL,
    category TEXT NOT NULL,
    source_url TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    snippet TEXT NOT NULL DEFAULT '',
    method TEXT NOT NULL,
    confidence INTEGER NOT NULL DEFAULT 50
);
CREATE TABLE IF NOT EXISTS company_dossiers (
    lead_id INTEGER PRIMARY KEY,
    company_name TEXT NOT NULL,
    domain TEXT NOT NULL DEFAULT '',
    snapshot_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS win_scores (
    lead_id INTEGER PRIMARY KEY,
    score INTEGER NOT NULL,
    qualified INTEGER NOT NULL DEFAULT 0,
    breakdown_json TEXT NOT NULL DEFAULT '{}',
    threshold INTEGER NOT NULL DEFAULT 80,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS offers (
    lead_id INTEGER PRIMARY KEY,
    payload_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pricing_table (
    service_id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    price_low INTEGER NOT NULL,
    price_high INTEGER NOT NULL,
    benchmark TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fetch_cache (
    url TEXT PRIMARY KEY,
    status INTEGER NOT NULL,
    body TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dossier_people (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    linkedin_url TEXT NOT NULL DEFAULT '',
    x_url TEXT NOT NULL DEFAULT '',
    github_url TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS candidate_companies (
    id INTEGER PRIMARY KEY,
    company TEXT NOT NULL,
    domain TEXT NOT NULL UNIQUE,
    job_post_url TEXT NOT NULL DEFAULT '',
    job_title TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    posted_at TEXT,
    employee_count INTEGER,
    sales_count INTEGER,
    industry_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',
    reject_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contact_leads (
    id INTEGER PRIMARY KEY,
    company TEXT NOT NULL,
    website TEXT NOT NULL DEFAULT '',
    domain TEXT NOT NULL DEFAULT '',
    job_post_url TEXT NOT NULL DEFAULT '',
    contact_name TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    linkedin_url TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    email_status TEXT NOT NULL DEFAULT 'unknown',
    phone TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    evidence_url TEXT NOT NULL DEFAULT '',
    verified_by TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'rejected'
        CHECK (status IN ('valid', 'rejected')),
    reject_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contact_leads_status ON contact_leads(status);
CREATE INDEX IF NOT EXISTS idx_contact_leads_domain ON contact_leads(domain);
"""

POSTGRES_SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    domain TEXT UNIQUE,
    owner_id TEXT,
    next_eligible_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS leads (
    id BIGSERIAL PRIMARY KEY,
    company_id BIGINT NOT NULL REFERENCES companies(id),
    contact_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    service_interest TEXT NOT NULL,
    email TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT 'new',
    qualification TEXT NOT NULL DEFAULT 'pending',
    qualification_reason TEXT NOT NULL DEFAULT '',
    do_not_contact BOOLEAN NOT NULL DEFAULT FALSE,
    sequence_status TEXT NOT NULL DEFAULT 'idle',
    last_reply_class TEXT,
    last_replied_at TEXT,
    next_eligible_at TEXT,
    owner_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    claim TEXT NOT NULL,
    source_url TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    verified BOOLEAN NOT NULL DEFAULT FALSE,
    owner_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activities (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    activity_type TEXT NOT NULL,
    note TEXT NOT NULL,
    owner_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    channel TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_review',
    review_note TEXT NOT NULL DEFAULT '',
    owner_id TEXT,
    created_at TEXT NOT NULL,
    reviewed_at TEXT
);
CREATE TABLE IF NOT EXISTS system_controls (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    discovery_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    discovery_daily_target INTEGER NOT NULL DEFAULT 1000,
    outreach_mode TEXT NOT NULL DEFAULT 'DRAFT_ONLY'
        CHECK (outreach_mode IN ('DRAFT_ONLY', 'AUTO_SEND', 'PAUSED')),
    sends_per_inbox_min INTEGER NOT NULL DEFAULT 25,
    sends_per_inbox_max INTEGER NOT NULL DEFAULT 30,
    reaudit_cooldown_days INTEGER NOT NULL DEFAULT 75,
    daily_api_budget_usd NUMERIC(12, 6) NOT NULL DEFAULT 5.00,
    max_bounce_rate NUMERIC(6, 4) NOT NULL DEFAULT 0.03,
    pause_reason TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS suppression_list (
    id BIGSERIAL PRIMARY KEY,
    email TEXT UNIQUE,
    domain TEXT,
    reason TEXT NOT NULL CHECK (reason IN ('UNSUBSCRIBE', 'BOUNCE', 'MANUAL')),
    source_lead_id BIGINT REFERENCES leads(id) ON DELETE SET NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sequence_steps (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    step_number INTEGER NOT NULL,
    channel TEXT NOT NULL DEFAULT 'email',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'sent', 'paused', 'cancelled', 'completed')),
    scheduled_at TEXT,
    completed_at TEXT,
    pause_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reply_events (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT REFERENCES leads(id) ON DELETE SET NULL,
    sender_email TEXT NOT NULL DEFAULT '',
    sender_domain TEXT NOT NULL DEFAULT '',
    classification TEXT NOT NULL
        CHECK (classification IN (
            'INTERESTED', 'OBJECTION', 'OUT_OF_OFFICE',
            'NOT_INTERESTED', 'UNSUBSCRIBE', 'BOUNCE'
        )),
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    event_type TEXT NOT NULL DEFAULT 'reply',
    is_hard_bounce BOOLEAN NOT NULL DEFAULT FALSE,
    action_taken TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sending_domains (
    id BIGSERIAL PRIMARY KEY,
    domain TEXT NOT NULL UNIQUE,
    dkim_selector TEXT NOT NULL DEFAULT 'default',
    spf_valid BOOLEAN,
    dkim_valid BOOLEAN,
    dmarc_valid BOOLEAN,
    blacklist_status TEXT NOT NULL DEFAULT 'unchecked',
    sent_count INTEGER NOT NULL DEFAULT 0,
    bounce_count INTEGER NOT NULL DEFAULT 0,
    bounce_rate NUMERIC(6, 4) NOT NULL DEFAULT 0,
    last_checked_at TEXT,
    last_failure_reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'unknown'
        CHECK (status IN ('healthy', 'failing', 'unknown')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS domain_health_checks (
    id BIGSERIAL PRIMARY KEY,
    domain TEXT NOT NULL,
    spf_valid BOOLEAN NOT NULL DEFAULT FALSE,
    dkim_valid BOOLEAN NOT NULL DEFAULT FALSE,
    dmarc_valid BOOLEAN NOT NULL DEFAULT FALSE,
    blacklist_status TEXT NOT NULL DEFAULT 'unchecked',
    bounce_rate NUMERIC(6, 4) NOT NULL DEFAULT 0,
    passed BOOLEAN NOT NULL DEFAULT FALSE,
    failure_reason TEXT NOT NULL DEFAULT '',
    checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS system_alerts (
    id BIGSERIAL PRIMARY KEY,
    severity TEXT NOT NULL DEFAULT 'warning'
        CHECK (severity IN ('info', 'warning', 'critical')),
    source TEXT NOT NULL,
    message TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    acknowledged BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS upwork_profiles (
    id BIGSERIAL PRIMARY KEY,
    owner_id TEXT NOT NULL UNIQUE,
    upwork_user_id TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL DEFAULT '',
    profile_url TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    skills_json TEXT NOT NULL DEFAULT '[]',
    oauth_state TEXT NOT NULL DEFAULT '',
    access_token_ref TEXT NOT NULL DEFAULT '',
    refresh_token_ref TEXT NOT NULL DEFAULT '',
    token_expires_at TEXT,
    status TEXT NOT NULL DEFAULT 'disconnected'
        CHECK (status IN ('disconnected', 'pending_oauth', 'connected', 'error')),
    last_error TEXT NOT NULL DEFAULT '',
    last_synced_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS upwork_jobs (
    id BIGSERIAL PRIMARY KEY,
    owner_id TEXT NOT NULL,
    upwork_job_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    job_url TEXT NOT NULL DEFAULT '',
    budget_text TEXT NOT NULL DEFAULT '',
    client_country TEXT NOT NULL DEFAULT '',
    skills_json TEXT NOT NULL DEFAULT '[]',
    published_at TEXT,
    status TEXT NOT NULL DEFAULT 'new'
        CHECK (status IN ('new', 'reviewed', 'converted', 'skipped')),
    created_at TEXT NOT NULL,
    UNIQUE(owner_id, upwork_job_id)
);
CREATE TABLE IF NOT EXISTS niche_keywords (
    id BIGSERIAL PRIMARY KEY,
    keyword TEXT NOT NULL UNIQUE,
    weight INTEGER NOT NULL DEFAULT 10,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS buying_signals (
    id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL
        CHECK (source IN ('hackernews', 'reddit', 'x', 'upwork', 'linkedin', 'web', 'csv', 'remoteok', 'wwr')),
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    company_name TEXT NOT NULL DEFAULT '',
    company_domain TEXT NOT NULL DEFAULT '',
    contact_email TEXT NOT NULL DEFAULT '',
    matched_keywords_json TEXT NOT NULL DEFAULT '[]',
    budget_signal TEXT NOT NULL DEFAULT '',
    gap_summary TEXT NOT NULL DEFAULT '',
    recommended_fix TEXT NOT NULL DEFAULT '',
    confidence_score INTEGER NOT NULL DEFAULT 0,
    audit_passed BOOLEAN NOT NULL DEFAULT FALSE,
    intent_label TEXT NOT NULL DEFAULT 'unknown',
    reject_reason TEXT NOT NULL DEFAULT '',
    published_at TEXT,
    converted_lead_id BIGINT,
    owner_id TEXT,
    status TEXT NOT NULL DEFAULT 'new'
        CHECK (status IN ('new', 'qualified', 'rejected', 'converted')),
    created_at TEXT NOT NULL,
    UNIQUE(source, external_id)
);
CREATE TABLE IF NOT EXISTS ai_provider_attempts (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL,
    task TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    utc_day TEXT NOT NULL,
    status TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    reserved_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
    daily_spend_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
    error_code TEXT NOT NULL DEFAULT '',
    fallback_reason TEXT NOT NULL DEFAULT '',
    retry_at TEXT,
    owner_id TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS ai_daily_spend (
    utc_day TEXT PRIMARY KEY,
    spent_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
    reserved_usd NUMERIC(12, 6) NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ai_provider_state (
    provider TEXT PRIMARY KEY,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    cooldown_until TEXT,
    last_error_code TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_attempts_run_id ON ai_provider_attempts(run_id);
CREATE INDEX IF NOT EXISTS idx_ai_attempts_created_at ON ai_provider_attempts(created_at);
CREATE INDEX IF NOT EXISTS idx_suppression_domain ON suppression_list(domain);
CREATE INDEX IF NOT EXISTS idx_sequence_steps_lead_id ON sequence_steps(lead_id);
CREATE INDEX IF NOT EXISTS idx_reply_events_lead_id ON reply_events(lead_id);
CREATE INDEX IF NOT EXISTS idx_domain_checks_domain ON domain_health_checks(domain);
CREATE INDEX IF NOT EXISTS idx_system_alerts_created_at ON system_alerts(created_at);
CREATE INDEX IF NOT EXISTS idx_upwork_jobs_owner_id ON upwork_jobs(owner_id);
CREATE INDEX IF NOT EXISTS idx_buying_signals_score ON buying_signals(confidence_score DESC);
CREATE TABLE IF NOT EXISTS send_queue (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    draft_id BIGINT REFERENCES drafts(id) ON DELETE SET NULL,
    sequence_step_id BIGINT REFERENCES sequence_steps(id) ON DELETE SET NULL,
    inbox_address TEXT NOT NULL DEFAULT '',
    to_email TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'sending', 'sent', 'blocked', 'failed', 'cancelled')),
    send_approved BOOLEAN NOT NULL DEFAULT FALSE,
    blocked_reason TEXT NOT NULL DEFAULT '',
    provider_message_id TEXT NOT NULL DEFAULT '',
    owner_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sent_at TEXT
);
CREATE TABLE IF NOT EXISTS inbox_cursors (
    inbox_address TEXT PRIMARY KEY,
    last_uid TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS enrichment_results (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    company_domain TEXT NOT NULL DEFAULT '',
    contact_email TEXT NOT NULL DEFAULT '',
    mx_valid BOOLEAN NOT NULL DEFAULT FALSE,
    verifier_status TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    owner_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS unsubscribe_tokens (
    token TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    lead_id BIGINT REFERENCES leads(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_send_queue_status ON send_queue(status);
CREATE INDEX IF NOT EXISTS idx_send_queue_lead_id ON send_queue(lead_id);
CREATE INDEX IF NOT EXISTS idx_enrichment_lead_id ON enrichment_results(lead_id);
ALTER TABLE companies ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS next_eligible_at TEXT;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS next_eligible_at TEXT;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS sequence_status TEXT NOT NULL DEFAULT 'idle';
ALTER TABLE leads ADD COLUMN IF NOT EXISTS last_reply_class TEXT;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS last_replied_at TEXT;
ALTER TABLE evidence ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE activities ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE drafts ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE buying_signals ADD COLUMN IF NOT EXISTS intent_label TEXT NOT NULL DEFAULT 'unknown';
ALTER TABLE buying_signals ADD COLUMN IF NOT EXISTS reject_reason TEXT NOT NULL DEFAULT '';
ALTER TABLE buying_signals ADD COLUMN IF NOT EXISTS published_at TEXT;
ALTER TABLE buying_signals ADD COLUMN IF NOT EXISTS converted_lead_id BIGINT;
ALTER TABLE buying_signals ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE sequence_steps ADD COLUMN IF NOT EXISTS draft_id BIGINT;
ALTER TABLE sequence_steps ADD COLUMN IF NOT EXISTS subject TEXT NOT NULL DEFAULT '';
ALTER TABLE sequence_steps ADD COLUMN IF NOT EXISTS body TEXT NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS secret_store (
    ref TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS service_profiles (
    service_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    keywords_json TEXT NOT NULL DEFAULT '[]',
    pain_json TEXT NOT NULL DEFAULT '[]',
    negative_json TEXT NOT NULL DEFAULT '[]',
    budget_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS site_audits (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    score INTEGER NOT NULL DEFAULT 0,
    result_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS linkedin_tasks (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    profile_url TEXT NOT NULL DEFAULT '',
    connection_note TEXT NOT NULL DEFAULT '',
    dm_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS call_tasks (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    phone TEXT NOT NULL DEFAULT '',
    script TEXT NOT NULL DEFAULT '',
    outcome TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS intent_signals (
    id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    company_name TEXT NOT NULL DEFAULT '',
    company_domain TEXT NOT NULL DEFAULT '',
    role_title TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    remote_status TEXT NOT NULL DEFAULT 'unknown',
    work_mode TEXT NOT NULL DEFAULT 'unknown',
    signal_type TEXT NOT NULL DEFAULT 'pain',
    community_id TEXT NOT NULL DEFAULT '',
    compensation TEXT NOT NULL DEFAULT '',
    posted_at TEXT,
    source_url TEXT NOT NULL,
    snippet TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    service_id TEXT NOT NULL DEFAULT '',
    fit_score INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'new',
    reject_reason TEXT NOT NULL DEFAULT '',
    lead_id BIGINT,
    created_at TEXT NOT NULL,
    UNIQUE(source, external_id)
);
CREATE TABLE IF NOT EXISTS community_sources (
    community_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    adapter TEXT NOT NULL,
    url TEXT NOT NULL,
    keywords_json TEXT NOT NULL DEFAULT '[]',
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    last_run_at TEXT,
    last_status TEXT NOT NULL DEFAULT 'idle',
    last_error TEXT NOT NULL DEFAULT '',
    signal_count INTEGER NOT NULL DEFAULT 0,
    qualified_yield INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS filter_presets (
    preset_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    owner_label TEXT NOT NULL DEFAULT 'owner',
    filters_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS motions (
    motion_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    signal_type TEXT NOT NULL,
    steps_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dossier_evidence (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT,
    signal_id BIGINT,
    claim TEXT NOT NULL,
    category TEXT NOT NULL,
    source_url TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    snippet TEXT NOT NULL DEFAULT '',
    method TEXT NOT NULL,
    confidence INTEGER NOT NULL DEFAULT 50
);
CREATE TABLE IF NOT EXISTS company_dossiers (
    lead_id BIGINT PRIMARY KEY,
    company_name TEXT NOT NULL,
    domain TEXT NOT NULL DEFAULT '',
    snapshot_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS win_scores (
    lead_id BIGINT PRIMARY KEY,
    score INTEGER NOT NULL,
    qualified BOOLEAN NOT NULL DEFAULT FALSE,
    breakdown_json TEXT NOT NULL DEFAULT '{}',
    threshold INTEGER NOT NULL DEFAULT 80,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS offers (
    lead_id BIGINT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pricing_table (
    service_id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    price_low INTEGER NOT NULL,
    price_high INTEGER NOT NULL,
    benchmark TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fetch_cache (
    url TEXT PRIMARY KEY,
    status INTEGER NOT NULL,
    body TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dossier_people (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    linkedin_url TEXT NOT NULL DEFAULT '',
    x_url TEXT NOT NULL DEFAULT '',
    github_url TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS candidate_companies (
    id BIGSERIAL PRIMARY KEY,
    company TEXT NOT NULL,
    domain TEXT NOT NULL UNIQUE,
    job_post_url TEXT NOT NULL DEFAULT '',
    job_title TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    posted_at TEXT,
    employee_count INTEGER,
    sales_count INTEGER,
    industry_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',
    reject_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contact_leads (
    id BIGSERIAL PRIMARY KEY,
    company TEXT NOT NULL,
    website TEXT NOT NULL DEFAULT '',
    domain TEXT NOT NULL DEFAULT '',
    job_post_url TEXT NOT NULL DEFAULT '',
    contact_name TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    linkedin_url TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    email_status TEXT NOT NULL DEFAULT 'unknown',
    phone TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    evidence_url TEXT NOT NULL DEFAULT '',
    verified_by TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'rejected'
        CHECK (status IN ('valid', 'rejected')),
    reject_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contact_leads_status ON contact_leads(status);
CREATE INDEX IF NOT EXISTS idx_contact_leads_domain ON contact_leads(domain);
"""


def _sqlite_table_columns(connection: Any, table: str) -> set[str]:
    return {
        row["name"]
        for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
    }


def migrate_sqlite_schema(connection: Any) -> None:
    for table in ("companies", "leads", "evidence", "activities", "drafts"):
        columns = _sqlite_table_columns(connection, table)
        if "owner_id" not in columns:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN owner_id TEXT")

    company_columns = _sqlite_table_columns(connection, "companies")
    if "next_eligible_at" not in company_columns:
        connection.execute("ALTER TABLE companies ADD COLUMN next_eligible_at TEXT")

    lead_columns = _sqlite_table_columns(connection, "leads")
    if "next_eligible_at" not in lead_columns:
        connection.execute("ALTER TABLE leads ADD COLUMN next_eligible_at TEXT")
    if "sequence_status" not in lead_columns:
        connection.execute(
            "ALTER TABLE leads ADD COLUMN sequence_status TEXT NOT NULL DEFAULT 'idle'"
        )
    if "last_reply_class" not in lead_columns:
        connection.execute("ALTER TABLE leads ADD COLUMN last_reply_class TEXT")
    if "last_replied_at" not in lead_columns:
        connection.execute("ALTER TABLE leads ADD COLUMN last_replied_at TEXT")

    signal_columns = _sqlite_table_columns(connection, "buying_signals")
    if signal_columns:
        if "intent_label" not in signal_columns:
            connection.execute(
                "ALTER TABLE buying_signals ADD COLUMN intent_label TEXT NOT NULL DEFAULT 'unknown'"
            )
        if "reject_reason" not in signal_columns:
            connection.execute(
                "ALTER TABLE buying_signals ADD COLUMN reject_reason TEXT NOT NULL DEFAULT ''"
            )
        if "published_at" not in signal_columns:
            connection.execute("ALTER TABLE buying_signals ADD COLUMN published_at TEXT")
        if "converted_lead_id" not in signal_columns:
            connection.execute("ALTER TABLE buying_signals ADD COLUMN converted_lead_id INTEGER")
        if "owner_id" not in signal_columns:
            connection.execute("ALTER TABLE buying_signals ADD COLUMN owner_id TEXT")
        _rebuild_buying_signals_if_needed(connection)

    step_columns = _sqlite_table_columns(connection, "sequence_steps")
    if step_columns:
        if "draft_id" not in step_columns:
            connection.execute("ALTER TABLE sequence_steps ADD COLUMN draft_id INTEGER")
        if "subject" not in step_columns:
            connection.execute(
                "ALTER TABLE sequence_steps ADD COLUMN subject TEXT NOT NULL DEFAULT ''"
            )
        if "body" not in step_columns:
            connection.execute(
                "ALTER TABLE sequence_steps ADD COLUMN body TEXT NOT NULL DEFAULT ''"
            )

    connection.execute(
        "UPDATE companies SET owner_id = 'local' WHERE owner_id IS NULL OR owner_id = ''"
    )
    connection.execute(
        "UPDATE leads SET owner_id = 'local' WHERE owner_id IS NULL OR owner_id = ''"
    )
    connection.execute(
        "UPDATE evidence SET owner_id = 'local' WHERE owner_id IS NULL OR owner_id = ''"
    )
    connection.execute(
        "UPDATE activities SET owner_id = 'local' WHERE owner_id IS NULL OR owner_id = ''"
    )
    connection.execute(
        "UPDATE drafts SET owner_id = 'local' WHERE owner_id IS NULL OR owner_id = ''"
    )
    signal_columns = _sqlite_table_columns(connection, "intent_signals")
    if signal_columns:
        if "work_mode" not in signal_columns:
            connection.execute("ALTER TABLE intent_signals ADD COLUMN work_mode TEXT NOT NULL DEFAULT 'unknown'")
        if "signal_type" not in signal_columns:
            connection.execute("ALTER TABLE intent_signals ADD COLUMN signal_type TEXT NOT NULL DEFAULT 'pain'")
        if "community_id" not in signal_columns:
            connection.execute("ALTER TABLE intent_signals ADD COLUMN community_id TEXT NOT NULL DEFAULT ''")
    connection.execute(
        """CREATE TABLE IF NOT EXISTS community_sources (
            community_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            adapter TEXT NOT NULL,
            url TEXT NOT NULL,
            keywords_json TEXT NOT NULL DEFAULT '[]',
            enabled INTEGER NOT NULL DEFAULT 1,
            last_run_at TEXT,
            last_status TEXT NOT NULL DEFAULT 'idle',
            last_error TEXT NOT NULL DEFAULT '',
            signal_count INTEGER NOT NULL DEFAULT 0,
            qualified_yield INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS filter_presets (
            preset_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            owner_label TEXT NOT NULL DEFAULT 'owner',
            filters_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS motions (
            motion_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            signal_type TEXT NOT NULL,
            steps_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS candidate_companies (
            id INTEGER PRIMARY KEY,
            company TEXT NOT NULL,
            domain TEXT NOT NULL UNIQUE,
            job_post_url TEXT NOT NULL DEFAULT '',
            job_title TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            posted_at TEXT,
            employee_count INTEGER,
            sales_count INTEGER,
            industry_text TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'new',
            reject_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS contact_leads (
            id INTEGER PRIMARY KEY,
            company TEXT NOT NULL,
            website TEXT NOT NULL DEFAULT '',
            domain TEXT NOT NULL DEFAULT '',
            job_post_url TEXT NOT NULL DEFAULT '',
            contact_name TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            linkedin_url TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            email_status TEXT NOT NULL DEFAULT 'unknown',
            phone TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            evidence_url TEXT NOT NULL DEFAULT '',
            verified_by TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'rejected'
                CHECK (status IN ('valid', 'rejected')),
            reject_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )"""
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_contact_leads_status ON contact_leads(status)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_contact_leads_domain ON contact_leads(domain)"
    )


def _rebuild_buying_signals_if_needed(connection: Any) -> None:
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'buying_signals'"
    ).fetchone()
    sql = str(row["sql"] if row is not None and "sql" in row else (row[0] if row else ""))
    if "'csv'" in sql and "'remoteok'" in sql:
        return
    connection.execute("ALTER TABLE buying_signals RENAME TO buying_signals_legacy")
    connection.execute(
        """CREATE TABLE buying_signals (
            id INTEGER PRIMARY KEY,
            source TEXT NOT NULL
                CHECK (source IN ('hackernews', 'reddit', 'x', 'upwork', 'linkedin', 'web', 'csv', 'remoteok', 'wwr')),
            external_id TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL,
            author TEXT NOT NULL DEFAULT '',
            company_name TEXT NOT NULL DEFAULT '',
            company_domain TEXT NOT NULL DEFAULT '',
            contact_email TEXT NOT NULL DEFAULT '',
            matched_keywords_json TEXT NOT NULL DEFAULT '[]',
            budget_signal TEXT NOT NULL DEFAULT '',
            gap_summary TEXT NOT NULL DEFAULT '',
            recommended_fix TEXT NOT NULL DEFAULT '',
            confidence_score INTEGER NOT NULL DEFAULT 0,
            audit_passed INTEGER NOT NULL DEFAULT 0,
            intent_label TEXT NOT NULL DEFAULT 'unknown',
            reject_reason TEXT NOT NULL DEFAULT '',
            published_at TEXT,
            converted_lead_id INTEGER,
            owner_id TEXT,
            status TEXT NOT NULL DEFAULT 'new'
                CHECK (status IN ('new', 'qualified', 'rejected', 'converted')),
            created_at TEXT NOT NULL,
            UNIQUE(source, external_id)
        )"""
    )
    connection.execute(
        """INSERT INTO buying_signals (
               id, source, external_id, title, body, source_url, author, company_name,
               company_domain, contact_email, matched_keywords_json, budget_signal,
               gap_summary, recommended_fix, confidence_score, audit_passed, intent_label,
               reject_reason, published_at, converted_lead_id, owner_id, status, created_at
           )
           SELECT id, source, external_id, title, body, source_url, author, company_name,
                  company_domain, contact_email, matched_keywords_json, budget_signal,
                  gap_summary, recommended_fix, confidence_score, audit_passed,
                  COALESCE(intent_label, 'unknown'), COALESCE(reject_reason, ''),
                  published_at, converted_lead_id, owner_id, status, created_at
           FROM buying_signals_legacy"""
    )
    connection.execute("DROP TABLE buying_signals_legacy")
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_buying_signals_score ON buying_signals(confidence_score DESC)"
    )


def migrate_postgres_schema(connection: Any) -> None:
    """Idempotent Postgres follow-up migrations. Safe to run on every init."""
    statements = (
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS owner_id TEXT",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS next_eligible_at TEXT",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS owner_id TEXT",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS next_eligible_at TEXT",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS sequence_status TEXT NOT NULL DEFAULT 'idle'",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS last_reply_class TEXT",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS last_replied_at TEXT",
        "ALTER TABLE evidence ADD COLUMN IF NOT EXISTS owner_id TEXT",
        "ALTER TABLE activities ADD COLUMN IF NOT EXISTS owner_id TEXT",
        "ALTER TABLE drafts ADD COLUMN IF NOT EXISTS owner_id TEXT",
        "ALTER TABLE buying_signals ADD COLUMN IF NOT EXISTS intent_label TEXT NOT NULL DEFAULT 'unknown'",
        "ALTER TABLE buying_signals ADD COLUMN IF NOT EXISTS reject_reason TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE buying_signals ADD COLUMN IF NOT EXISTS published_at TEXT",
        "ALTER TABLE buying_signals ADD COLUMN IF NOT EXISTS converted_lead_id BIGINT",
        "ALTER TABLE buying_signals ADD COLUMN IF NOT EXISTS owner_id TEXT",
        "ALTER TABLE sequence_steps ADD COLUMN IF NOT EXISTS draft_id BIGINT",
        "ALTER TABLE sequence_steps ADD COLUMN IF NOT EXISTS subject TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE sequence_steps ADD COLUMN IF NOT EXISTS body TEXT NOT NULL DEFAULT ''",
        """CREATE TABLE IF NOT EXISTS secret_store (
            ref TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS intent_signals (
            id BIGSERIAL PRIMARY KEY,
            source TEXT NOT NULL,
            external_id TEXT NOT NULL,
            company_name TEXT NOT NULL DEFAULT '',
            company_domain TEXT NOT NULL DEFAULT '',
            role_title TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            remote_status TEXT NOT NULL DEFAULT 'unknown',
            work_mode TEXT NOT NULL DEFAULT 'unknown',
            signal_type TEXT NOT NULL DEFAULT 'pain',
            community_id TEXT NOT NULL DEFAULT '',
            compensation TEXT NOT NULL DEFAULT '',
            posted_at TEXT,
            source_url TEXT NOT NULL,
            snippet TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            service_id TEXT NOT NULL DEFAULT '',
            fit_score INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'new',
            reject_reason TEXT NOT NULL DEFAULT '',
            lead_id BIGINT,
            created_at TEXT NOT NULL,
            UNIQUE(source, external_id)
        )""",
        """CREATE TABLE IF NOT EXISTS dossier_evidence (
            id BIGSERIAL PRIMARY KEY,
            lead_id BIGINT,
            signal_id BIGINT,
            claim TEXT NOT NULL,
            category TEXT NOT NULL,
            source_url TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            snippet TEXT NOT NULL DEFAULT '',
            method TEXT NOT NULL,
            confidence INTEGER NOT NULL DEFAULT 50
        )""",
        """CREATE TABLE IF NOT EXISTS company_dossiers (
            lead_id BIGINT PRIMARY KEY,
            company_name TEXT NOT NULL,
            domain TEXT NOT NULL DEFAULT '',
            snapshot_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS win_scores (
            lead_id BIGINT PRIMARY KEY,
            score INTEGER NOT NULL,
            qualified BOOLEAN NOT NULL DEFAULT FALSE,
            breakdown_json TEXT NOT NULL DEFAULT '{}',
            threshold INTEGER NOT NULL DEFAULT 80,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS offers (
            lead_id BIGINT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS pricing_table (
            service_id TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            price_low INTEGER NOT NULL,
            price_high INTEGER NOT NULL,
            benchmark TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS fetch_cache (
            url TEXT PRIMARY KEY,
            status INTEGER NOT NULL,
            body TEXT NOT NULL,
            fetched_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS community_sources (
            community_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            adapter TEXT NOT NULL,
            url TEXT NOT NULL,
            keywords_json TEXT NOT NULL DEFAULT '[]',
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            last_run_at TEXT,
            last_status TEXT NOT NULL DEFAULT 'idle',
            last_error TEXT NOT NULL DEFAULT '',
            signal_count INTEGER NOT NULL DEFAULT 0,
            qualified_yield INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS filter_presets (
            preset_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            owner_label TEXT NOT NULL DEFAULT 'owner',
            filters_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS motions (
            motion_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            signal_type TEXT NOT NULL,
            steps_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        )""",
        "ALTER TABLE intent_signals ADD COLUMN IF NOT EXISTS work_mode TEXT NOT NULL DEFAULT 'unknown'",
        "ALTER TABLE intent_signals ADD COLUMN IF NOT EXISTS signal_type TEXT NOT NULL DEFAULT 'pain'",
        "ALTER TABLE intent_signals ADD COLUMN IF NOT EXISTS community_id TEXT NOT NULL DEFAULT ''",
        """CREATE TABLE IF NOT EXISTS dossier_people (
            id BIGSERIAL PRIMARY KEY,
            lead_id BIGINT NOT NULL,
            name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT '',
            linkedin_url TEXT NOT NULL DEFAULT '',
            x_url TEXT NOT NULL DEFAULT '',
            github_url TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL,
            fetched_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS candidate_companies (
            id BIGSERIAL PRIMARY KEY,
            company TEXT NOT NULL,
            domain TEXT NOT NULL UNIQUE,
            job_post_url TEXT NOT NULL DEFAULT '',
            job_title TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            posted_at TEXT,
            employee_count INTEGER,
            sales_count INTEGER,
            industry_text TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'new',
            reject_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS contact_leads (
            id BIGSERIAL PRIMARY KEY,
            company TEXT NOT NULL,
            website TEXT NOT NULL DEFAULT '',
            domain TEXT NOT NULL DEFAULT '',
            job_post_url TEXT NOT NULL DEFAULT '',
            contact_name TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            linkedin_url TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            email_status TEXT NOT NULL DEFAULT 'unknown',
            phone TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            evidence_url TEXT NOT NULL DEFAULT '',
            verified_by TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'rejected'
                CHECK (status IN ('valid', 'rejected')),
            reject_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_contact_leads_status ON contact_leads(status)",
        "CREATE INDEX IF NOT EXISTS idx_contact_leads_domain ON contact_leads(domain)",
    )
    for statement in statements:
        connection.execute(statement)


migrate_sqlite_owners = migrate_sqlite_schema
