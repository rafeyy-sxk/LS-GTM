# LS-GTM

Local-first GTM and CRM lead pipeline for selling SMS AI, Voice AI, GTM/CRM automation, and business automation.

The source repositories inform the system design, but are kept isolated as references.
The LS-GTM application itself is a small local Python/SQLite workflow. It does not send
outreach or write to production services.

## Start using the CRM

The database is created inside this workspace at `data/lsgtm.sqlite3`:

```bash
PYTHONPATH=src python3 -m lsgtm init
PYTHONPATH=src python3 -m lsgtm serve
```

Open `http://127.0.0.1:8765` for the local dashboard. It supports lead search and filters,
company/contact records, evidence, activity history, qualification, pipeline stages,
do-not-contact suppression, and draft review. Keep it on this device; the server rejects
non-loopback binds and is not ready for public hosting. Leads are entered manually for now;
discovery, enrichment, and external channel integrations are not connected.
The local API lists future channels at `/api/channels` and reports each channel's setup state
at `/api/channels/<channel>/status`. Email, LinkedIn, Instagram, X, Reddit, Discord, Hacker
News, and community drafts can be created for review, but channel providers are unconfigured
and no send endpoint exists.

You can also manage records from the command line:

```bash
PYTHONPATH=src python3 -m lsgtm company add --name "Example Co" --domain example.com
PYTHONPATH=src python3 -m lsgtm company list
```

Add a lead, attach sourced evidence, qualify it, and create a draft for human review:

```bash
PYTHONPATH=src python3 -m lsgtm lead add \
  --company-id 1 --contact-name "Alex Example" --role Founder \
  --service "Voice AI" --email alex@example.com

PYTHONPATH=src python3 -m lsgtm lead evidence --id 1 \
  --claim "Hiring an operations manager" \
  --source-url https://example.com/careers \
  --observed-at 2026-12-22 --verified

PYTHONPATH=src python3 -m lsgtm lead stage --id 1 --stage researching
PYTHONPATH=src python3 -m lsgtm lead qualify --id 1 \
  --result qualified --reason "Verified role and service fit"
PYTHONPATH=src python3 -m lsgtm draft create --lead-id 1 --channel email
PYTHONPATH=src python3 -m lsgtm draft list
PYTHONPATH=src python3 -m lsgtm draft review --id 1 \
  --decision approved --note "Reviewed by Abdul"
```

The workflow also supports `linkedin`, `x`, and `instagram` draft formats, local activity
logging, lead suppression, and an optional Ollama draft assistant:

```bash
PYTHONPATH=src python3 -m lsgtm draft create --lead-id 1 \
  --channel email --ollama-model YOUR_LOCAL_MODEL
```

Ollama must be running locally at `127.0.0.1:11434`. Model output remains an untrusted
draft and always needs human review. Draft approval does not send anything; there is no
send command.

## Test

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Reference repository catalog

Reference clones were kept locally under `sources/` and are excluded from this repository.
The deduplicated public catalog is `data/source_registry.json`; it contains 1,856 repository
references discovered from those directories and three live GitHub topic pages.

The referenced projects are not installed as runtime dependencies and their code is not
executed by LS-GTM. Review license, security, and fit before selectively reusing anything.
Unknown or missing licenses mean no code reuse by default. The catalog can be refreshed
with `PYTHONPATH=src python3 scripts/catalog_sources.py`.
