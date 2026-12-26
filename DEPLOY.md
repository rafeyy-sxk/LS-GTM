# Deploy LS-GTM

Primary host: **Vercel + Supabase Postgres**. AWS Amplify remains supported for a later move.

The Next.js app in `web/` is the hosted dashboard. The Python API stays in Vercel Functions under `/api`. The old vanilla dashboard in `src/lsgtm/static` is kept only as the local `lsgtm serve` fallback and for existing Python HTTP tests.

## Vercel + Supabase

### 1. Create Supabase

1. Create a Supabase project.
2. Enable Email auth.
3. Create the owner user.
4. Copy the **transaction pooler** connection string (port `6543`), not the direct `5432` URL.
5. Add `sslmode=require` if it is missing.

```text
DATABASE_URL=postgresql://postgres.[PROJECT]:[PASSWORD]@aws-0-[REGION].pooler.supabase.com:6543/postgres?sslmode=require
```

The API disables prepared statements so PgBouncer transaction mode works.

### 2. Run migrations

```bash
PYTHONPATH=src python3 -m lsgtm init --db "$DATABASE_URL"
```

`init` is idempotent.

### 3. Create the Vercel project

1. Import `rafeyy-sxk/LS-GTM`.
2. Use branch `cursor/finish-lsgtm-mvp-8cce` or the default branch after merge.
3. Set **Root Directory** to `web`. This is required. The repository root `package.json` is the Amplify CDK package and does not declare `next`.
4. Set **Framework Preset** to Next.js.
5. Leave Install Command and Build Command as the Next.js defaults. Do not run `pip install`. Vercel installs `web/requirements.txt` for the Python function itself. A bare `pip install` fails on Vercel's uv-managed Python.
6. Turn on **Include source files outside of the Root Directory** so the prebuild step can copy `../src/lsgtm` into `web/api/_lib/lsgtm`.
7. `web/vercel.json` rewrites `/api/*` and `/unsubscribe/*` to the Python function, so the UI and API share one domain.

### 4. Vercel environment variables

Required:

| Name | Purpose |
| --- | --- |
| `DATABASE_URL` | Supabase pooler URL |
| `AUTH_PROVIDER` | `supabase` |
| `SUPABASE_URL` | `https://<project>.supabase.co` |
| `SUPABASE_ANON_KEY` | Public anon key |
| `NEXT_PUBLIC_SUPABASE_URL` | Same as `SUPABASE_URL` |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Same as anon key |
| `SUPABASE_JWT_SECRET` | JWT secret, or omit and verify via JWKS |
| `WEBHOOK_SECRET` | Reply webhook auth |
| `CRON_SECRET` | Vercel Cron bearer token |
| `LSGTM_HOSTED` | `1` |

Optional / later:

| Name | Purpose |
| --- | --- |
| `GMAIL_ADDRESS` | Gmail sender |
| `GMAIL_APP_PASSWORD` | Gmail app password |
| `LSGTM_ALLOW_REAL_SEND` | Keep `0` until ready |
| `OUTREACH_PHYSICAL_ADDRESS` | CAN-SPAM address |
| `OUTREACH_FROM_NAME` | Default `Abdul Rafey` |
| `PUBLIC_BASE_URL` | Vercel site URL |
| `UPWORK_CLIENT_ID` / `UPWORK_CLIENT_SECRET` / `UPWORK_REDIRECT_URI` | Upwork OAuth |
| `GEMINI_API_KEY` / `GROQ_API_KEY` / `OPENROUTER_API_KEY` | AI providers |
| `DAILY_API_BUDGET_USD` | Default `5.00` |
| `REDDIT_USER_AGENT` | Reddit JSON user agent |

Hosted requests without a valid Supabase JWT are rejected. Cron routes require `Authorization: Bearer $CRON_SECRET`.

### 5. Cron and Hobby limits

Hobby cron jobs can run **once per day** only. The checked-in schedules are daily so a Hobby deploy succeeds:

- `07:00` `/api/cron/hourly` light hunt chunk (discovery, qualification progress, enrichment)
- `12:00` `/api/cron/send`
- `16:00` `/api/cron/replies`
- `06:15` `/api/cron/daily` start or continue a full hunt, build dossiers, then domain health

Hobby cron jobs can run **once per day** only, so those four schedules stay daily. On Pro, change the hunt expressions to hourly, for example `0 * * * *`. Until then, use **Hunt now** in the dashboard or run `lsgtm worker` locally.

### 6. Sign in

Open `/login` and sign in with the Supabase user. The browser stores the access token and sends it as `Authorization: Bearer`.

## Later: Amplify

Keep `amplify/` and `amplify.yml`. When moving:

1. Set `AUTH_PROVIDER=cognito`.
2. Point `DATABASE_URL` at RDS/Aurora.
3. Follow the Amplify console Git deploy already defined in `amplify.yml`.
4. Cognito JWT `sub` remains the `owner_id`.

## Local

```bash
PYTHONPATH=src python3 -m lsgtm serve --seed-demo
cd web && npm run dev
```

Local Python stays on `127.0.0.1:8765`. Next proxies `/api` there.
