# LS-GTM API Contract

> **Architecture:** Strict **5-agent pipeline** (Agents 1–5 only — **no Agent 6+**).  
> **Database:** Dual SQLite (`LSGTM_DB_PATH`) and PostgreSQL (`DATABASE_URL`) schema.  
> **Local Security:** Dashboard binds to `127.0.0.1` only. Mutating routes (`POST`, `PATCH`) require matching `Host`, `Origin`, and `X-LSGTM-CSRF` header.

---

## 1. Independent Control Switches

### `GET /api/controls`
Returns the singleton control record from `system_controls` (`id = 1`).

```json
{
  "discovery_enabled": true,
  "discovery_daily_target": 1000,
  "outreach_mode": "DRAFT_ONLY",
  "sends_per_inbox_min": 25,
  "sends_per_inbox_max": 30,
  "reaudit_cooldown_days": 75,
  "daily_api_budget_usd": 5.0,
  "max_bounce_rate": 0.03,
  "pause_reason": "",
  "updated_at": "2026-12-26T06:30:00+00:00"
}
```

### `PATCH /api/controls`
Updates either control switch or safety threshold independently:
- `discovery_enabled` (`boolean`, default `true`): Enables hourly discovery/audit batches toward the `1000` leads/day discovery/audit pool.
- `outreach_mode` (`"DRAFT_ONLY" | "AUTO_SEND" | "PAUSED"`, default `"DRAFT_ONLY"`): Controls Agent 4 outreach. When `"AUTO_SEND"`, inbox rotation caps enforce `sends_per_inbox_min`–`sends_per_inbox_max` (default `25`–`30` sends/inbox/day).
- `reaudit_cooldown_days` (`integer >= 1`, default `75`, env `REAUDIT_COOLDOWN_DAYS`): Lockout window (60–90 day default band) before Agent 1 can re-discover or re-audit a company.
- `daily_api_budget_usd` (`number >= 0`, default `5.00`, env `DAILY_API_BUDGET_USD`): Hard daily spend cap enforced by the cost circuit breaker.
- `max_bounce_rate` (`number` in `[0, 1]`, default `0.03`, env `MAX_BOUNCE_RATE`): Bounce-rate safety threshold for Agent 5 domain health checks.
- `pause_reason` (`string`): Optional reason shown when `outreach_mode` is `"PAUSED"`.

---

## 2. Safeguard 1 — Reply Triage & Global DNC Suppression (Agent 4 / Webhook)

### `POST /api/webhooks/reply`
Classifies an incoming reply or bounce event into one of:
- `INTERESTED`
- `OBJECTION`
- `OUT_OF_OFFICE`
- `NOT_INTERESTED`
- `UNSUBSCRIBE`
- `BOUNCE`

**Request Body:**
```json
{
  "sender_email": "lead@example.com",
  "subject": "Re: Quick question",
  "body": "Please unsubscribe me from future emails.",
  "lead_id": 12,
  "event_type": "reply",
  "is_hard_bounce": false
}
```

**Automated Actions:**
1. On **any reply or unsubscribe**, immediately pauses/cancels all remaining `pending` rows in `sequence_steps` for that lead (`cancelled` for `UNSUBSCRIBE`, hard `BOUNCE`, and `NOT_INTERESTED`; `paused` for `INTERESTED`, `OBJECTION`, and `OUT_OF_OFFICE`).
2. On `UNSUBSCRIBE` or hard `BOUNCE`, inserts the normalized email/domain into global `suppression_list` (DNC) and sets `leads.do_not_contact = true`.
3. Logs the event in `reply_events` and records an activity entry on the lead.

**Response (`200 OK`):**
```json
{
  "event_id": 1,
  "lead_id": 12,
  "sender_email": "lead@example.com",
  "classification": "UNSUBSCRIBE",
  "is_hard_bounce": false,
  "sequence_status": "cancelled",
  "steps_affected": 3,
  "suppressed": true,
  "suppression_id": 1
}
```

### `GET /api/suppression`
Lists global DNC entries from `suppression_list` (newest first, up to 100).

### `POST /api/suppression`
Manually adds an `email` and/or `domain` to `suppression_list` (`reason`: `"UNSUBSCRIBE" | "BOUNCE" | "MANUAL"`).

---

## 3. Safeguard 2 — Re-Audit Cooldown Window (Agent 1 / DB)

Companies and leads carry a `next_eligible_at` ISO-8601 UTC timestamp.

### `POST /api/leads/{id}/cooldown`
Locks out the lead and its company for `days` (defaults to `system_controls.reaudit_cooldown_days`, 75 days). Used when Agent 2/3 rejects a company or when a sequence completes with no reply.

```json
{
  "days": 75,
  "reason": "Rejected by Agent 3 qualification"
}
```

**Response (`200 OK`):**
```json
{
  "lead_id": 12,
  "next_eligible_at": "2027-03-11T06:30:00+00:00"
}
```

### `GET /api/discovery/eligibility?domain=example.com&email=lead@example.com`
Checked by Agent 1 before discovering or re-auditing a target. Verifies:
1. Not in global `suppression_list` (email or domain) -> otherwise `eligible: false, reason: "suppressed_dnc"`.
2. Neither `companies.next_eligible_at` nor `leads.next_eligible_at` is in the future -> otherwise `eligible: false, reason: "cooldown_active"`.

```json
{
  "eligible": false,
  "reason": "cooldown_active",
  "next_eligible_at": "2027-03-11T06:30:00+00:00"
}
```

---

## 4. Safeguard 3 — Hard Daily API Cost Circuit Breaker (Worker + Agent 5)

LLM token and USD spend are tracked per run in `ai_provider_attempts` (`daily_spend_usd`) and aggregated per UTC day in `ai_daily_spend` (`spent_usd`, `reserved_usd`).

### `GET /api/ai/usage`
Returns daily token/run totals plus current `budget` circuit-breaker status.

### `POST /api/budget/check`
Evaluates today's `spent_usd + reserved_usd` against `DAILY_API_BUDGET_USD` (default `$5.00/day`).
If the cap is reached while `discovery_enabled` is `true`, automatically:
1. Sets `system_controls.discovery_enabled = false`.
2. Inserts a `critical` alert in `system_alerts` with `source = "cost_circuit_breaker"`.
3. Surfaces the alert and budget state on `GET /api/summary`, `GET /api/ai/usage`, and `GET /api/alerts`.

### `GET /api/alerts?unacknowledged=true`
Lists system alerts (circuit breaker trips, domain health failures, bounce threshold breaches).

---

## 5. Safeguard 4 — Domain Deliverability Check (Agent 5 Daily Cron)

### `GET /api/domains`
Lists all configured sending domains and their latest SPF/DKIM/DMARC/blacklist/bounce metrics from `sending_domains`.

### `POST /api/domains`
Registers or updates a sending domain.

```json
{
  "domain": "mail.example.com",
  "dkim_selector": "default",
  "sent_count": 100,
  "bounce_count": 1
}
```

### `POST /api/domains/check`
Runs Agent 5's daily check across every configured sending domain:
- Validates **SPF** (`v=spf1` TXT on `<domain>`)
- Validates **DKIM** (`v=DKIM1` TXT on `<selector>._domainkey.<domain>`)
- Validates **DMARC** (`v=DMARC1` TXT on `_dmarc.<domain>`)
- Runs the pluggable **blacklist check** hook (`default_blacklist_check`, placeholder returning `clean_placeholder`)
- Verifies `bounce_count / sent_count <= max_bounce_rate`

Records every check in `domain_health_checks` and updates `sending_domains`. If **any** domain fails DNS validation, is blacklisted, or exceeds the bounce threshold, automatically:
1. Sets `system_controls.outreach_mode = "PAUSED"`.
2. Stores the exact failure in `system_controls.pause_reason`.
3. Logs a `critical` alert in `system_alerts` with `source = "domain_health"`.

---

## 6. Dashboard Summary

### `GET /api/summary`
Returns pipeline counts plus `suppressed_count`, `active_alerts`, `controls`, `budget`, and recent `alerts`.

---

## 7. Upwork OAuth 2.0 & GraphQL Integration (Per-User `owner_id`)

Official Upwork endpoints only (no scraping or CAPTCHA bypassing):
- Authorize: `https://www.upwork.com/ab/account-security/oauth2/authorize`
- Token: `https://www.upwork.com/api/v3/oauth2/token`
- GraphQL: `https://api.upwork.com/graphql`

Raw access/refresh tokens are **never** stored in the SQL database or returned in API responses; only opaque references (e.g., `secretsmanager://lsgtm/upwork/<owner_id>/access_token`) are persisted.

### `GET /api/integrations/upwork/status`
Returns the authenticated user's Upwork connection state, `configured` flag (`UPWORK_CLIENT_ID`, `UPWORK_CLIENT_SECRET`, `UPWORK_REDIRECT_URI`), profile metadata, and `has_access_token` boolean.

### `POST /api/integrations/upwork/connect`
Generates a CSRF-safe OAuth `state` token stored on `upwork_profiles` for the authenticated `owner_id` and returns:
```json
{
  "owner_id": "local",
  "authorization_url": "https://www.upwork.com/ab/account-security/oauth2/authorize?...",
  "state": "<csrf-state>"
}
```
Returns `400 Bad Request` if the Upwork OAuth env vars are not configured.

### `POST /api/integrations/upwork/callback`
Validates `state` in constant time (`hmac.compare_digest`), exchanges `code` for tokens via `UPWORK_TOKEN_URL`, stores opaque token references, and marks the profile `connected`.

```json
{
  "code": "<oauth-code>",
  "state": "<csrf-state>"
}
```

### `GET /api/integrations/upwork/jobs?status=new`
Lists synced Upwork marketplace jobs scoped strictly to the authenticated `owner_id`.

### `POST /api/integrations/upwork/disconnect`
Clears stored OAuth state and token references and resets status to `disconnected`.

---

## 8. AWS Amplify Gen 2 Architecture (Web Hosting + Multi-User)

- **Frontend Hosting:** `amplify.yml` deploys `src/lsgtm/static/`.
- **Authentication:** `amplify/auth/resource.ts` defines Amazon Cognito email sign-in so you and your friend have separate accounts.
- **Tenant Isolation:** Every backend request behind API Gateway + Lambda MUST derive `owner_id` from the verified Cognito JWT `sub` claim (never from request body).
- **Database:** PostgreSQL via `DATABASE_URL` (RDS / Aurora Serverless Postgres) while keeping SQLite for local development.
- **Secrets:** Store `UPWORK_CLIENT_ID`, `UPWORK_CLIENT_SECRET`, `DATABASE_URL`, and OAuth tokens in AWS Secrets Manager — never in source control.

