# LS-GTM

Personal GTM and CRM system for finding clients for Voice AI, SMS AI, and GTM-automation services.

Local development uses Python, SQLite, and either the Next.js dashboard in `web/` or the vanilla loopback fallback. Hosted deploys currently target Vercel + Supabase. Amplify/Lambda remains available for later.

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

## Start hunting

The hosted workspace stays empty until you sign in and press **Run hunt now** on Overview. That wizard stores niches, sources, work mode, and geography, then fetches one free source per request so Vercel stays inside the function time limit. Cron continues the same hunt: `/api/cron/hourly` runs a light chunk, `/api/cron/daily` starts or continues a full hunt and still runs health checks. Hobby plans fire each cron once per day.

## Design credits

The dashboard layout follows MIT-licensed open source. Star counts were checked on 2026-12-26.

| Project | Stars | License | Use |
| --- | --- | --- | --- |
| [satnaing/shadcn-admin](https://github.com/satnaing/shadcn-admin) | 17,462 | MIT | Base sidebar, header, and inset layout |
| [shadcn-ui/ui](https://github.com/shadcn-ui/ui) | 131,642 | MIT | Components and dashboard blocks |
| [magicuidesign/magicui](https://github.com/magicuidesign/magicui) | 24,548 | MIT | Shimmer button, border beam, marquee, gradient text |
| [motiondivision/motion](https://github.com/motiondivision/motion) | 37,404 | MIT | Spring motion via `framer-motion` |
| [pmndrs/react-three-fiber](https://github.com/pmndrs/react-three-fiber) | 34,675 | MIT | Login and overview globe |
| [pmndrs/drei](https://github.com/pmndrs/drei) | 10,347 | MIT | Globe helpers |
| [TanStack/table](https://github.com/TanStack/table) | 28,876 | MIT | Data tables |
| [recharts/recharts](https://github.com/recharts/recharts) | 27,969 | MIT | Charts |
| [Kiranism/next-shadcn-dashboard-starter](https://github.com/Kiranism/next-shadcn-dashboard-starter) | 7,410 | MIT | Optional Next.js layout patterns |
| [calcom/font](https://github.com/calcom/font) | — | OFL | Cal Sans display headings |

TailAdmin was not used. Tremor (`tremorlabs/tremor-npm`, 16,461 stars, Apache-2.0) was evaluated and not added; charts use Recharts.

## Hosted deploy

See [DEPLOY.md](DEPLOY.md) for Vercel + Supabase setup, the full environment variable list, Hobby cron limits, and the later Amplify path.

## Free discovery, audit, and outreach

With no AI and no paid APIs, LS-GTM can:

- Score signals against the editable service profile
- Pull HN, Reddit public JSON, RemoteOK, We Work Remotely RSS, CSV, and Upwork when a token exists
- Audit a public homepage with timeouts and an SSRF guard
- Generate email, LinkedIn, and call scripts from templates
- Send through Gmail only when you explicitly enable real sending

Optional keys: `PAGESPEED_API_KEY` for Google PageSpeed, Upwork OAuth, and Gmail app password for live mail. Twilio is not required.

## AI is optional

LS-GTM works with zero AI providers configured. If Ollama is unreachable and no cloud keys are set:

- Signal scoring uses keyword and buyer/vendor rules
- Drafts use the evidence template
- Replies use the built-in classifier
- Sequences and the send queue still run

`GET /api/health` and the dashboard show `AI: off, using rules & templates`. If an optional model is requested and fails, the request falls back to the template instead of crashing.

## Compliance notes

Live email requires a physical mailing address (`OUTREACH_PHYSICAL_ADDRESS`) and an unsubscribe link. Unsubscribes and hard bounces go on the global suppression list. Do not enable real sending until those values and domain health checks are in place.
