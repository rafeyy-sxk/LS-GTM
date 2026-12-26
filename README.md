# LS-GTM

Personal GTM and CRM system for finding clients for Voice AI, SMS AI, and GTM-automation services.

Local development uses Python, SQLite, and a loopback dashboard. Hosted deploys use AWS Amplify Gen 2, Cognito, API Gateway, Lambda, and PostgreSQL.

## What works

- Buying-signal discovery from Hacker News, Reddit public JSON, CSV import, and Upwork jobs after OAuth
- Buyer-vs-vendor scoring with a 75% audit threshold
- Convert a qualified signal into a company, lead, and evidence record
- Enrichment with domain discovery and MX email checks
- Draft review, follow-up sequences, and a send queue that defaults to draft-only
- Gmail SMTP/IMAP transport, mocked unless `LSGTM_ALLOW_REAL_SEND=1`
- Reply classification, global suppression, 75-day cooldown, budget breaker, and domain health checks
- Hourly/daily workers locally (`lsgtm worker`) and on EventBridge-scheduled Lambda

## Start locally

```bash
python3 -m pip install -e .
PYTHONPATH=src python3 -m lsgtm init
PYTHONPATH=src python3 -m lsgtm seed-demo
PYTHONPATH=src python3 -m lsgtm serve --seed-demo
```

Open `http://127.0.0.1:8765`. The dashboard stays on loopback. Mutating requests need the local CSRF token.

Default outreach mode is `DRAFT_ONLY`. Approving a draft creates sequence steps and queues the first email. That email does not leave the queue until you approve the send. Tests and local development mock the mail transport.

## CLI

```bash
PYTHONPATH=src python3 -m lsgtm worker --job hourly
PYTHONPATH=src python3 -m lsgtm worker --job send
PYTHONPATH=src python3 -m lsgtm worker --job replies
PYTHONPATH=src python3 -m lsgtm worker --job daily
```

## Test

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m ruff check src tests
```

## Hosted deploy

See [DEPLOY.md](DEPLOY.md) for Amplify console Git deploys, required environment variables, Cognito, PostgreSQL, and Gmail setup.

## Compliance notes

Live email requires a physical mailing address (`OUTREACH_PHYSICAL_ADDRESS`) and an unsubscribe link. Unsubscribes and hard bounces go on the global suppression list. Do not enable real sending until those values and domain health checks are in place.
