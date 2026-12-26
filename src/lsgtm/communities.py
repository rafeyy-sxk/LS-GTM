from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import quote_plus, urlsplit

from lsgtm.db import DatabaseTarget, database
from lsgtm.fetch_budget import FetchBudget, parse_json
from lsgtm.intent_discovery import record_intent_signal, snippet_of
from lsgtm.service_profile import ensure_service_profile

DEFAULT_COMMUNITIES = [
    {"community_id": "discourse-n8n", "name": "n8n Discourse", "adapter": "discourse", "url": "https://community.n8n.io", "keywords": ["failing", "webhook", "timeout", "hiring"]},
    {"community_id": "discourse-supabase", "name": "Supabase Discussions", "adapter": "discourse", "url": "https://github.com/orgs/supabase/discussions", "keywords": ["slow", "postgres"]},
    {"community_id": "discourse-langchain", "name": "LangChain Forum", "adapter": "discourse", "url": "https://forum.langchain.com", "keywords": ["agent", "eval", "production"]},
    {"community_id": "discourse-vercel", "name": "Vercel Community", "adapter": "discourse", "url": "https://community.vercel.com", "keywords": ["deploy", "timeout"]},
    {"community_id": "discourse-openai", "name": "OpenAI Community", "adapter": "discourse", "url": "https://community.openai.com", "keywords": ["latency", "eval", "production"]},
    {"community_id": "discourse-homeassistant", "name": "Home Assistant Community", "adapter": "discourse", "url": "https://community.home-assistant.io", "keywords": ["voice", "automation"]},
    {"community_id": "github-issues", "name": "GitHub Issues search", "adapter": "github", "url": "https://api.github.com/search/issues", "keywords": ["twilio latency", "voice agent", "n8n failing"]},
    {"community_id": "stackoverflow", "name": "Stack Overflow", "adapter": "stackexchange", "url": "https://api.stackexchange.com/2.3/search/advanced", "keywords": ["twilio", "n8n", "langchain"]},
    {"community_id": "devto", "name": "Dev.to", "adapter": "devto", "url": "https://dev.to/api/articles", "keywords": ["voice ai", "n8n"]},
    {"community_id": "hashnode", "name": "Hashnode", "adapter": "hashnode", "url": "https://gql.hashnode.com", "keywords": ["voice ai"]},
    {"community_id": "lobsters", "name": "Lobsters", "adapter": "lobsters", "url": "https://lobste.rs/hottest.json", "keywords": ["llm", "postgres"]},
    {"community_id": "hn-ask", "name": "Ask HN", "adapter": "hn", "url": "https://hn.algolia.com/api/v1/search_by_date", "keywords": ["Ask HN"]},
    {"community_id": "bluesky", "name": "Bluesky public search", "adapter": "bluesky", "url": "https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts", "keywords": ["voice agent", "twilio"]},
    {"community_id": "mastodon", "name": "Mastodon public search", "adapter": "mastodon", "url": "https://mastodon.social/api/v2/search", "keywords": ["twilio", "n8n"]},
    {"community_id": "lemmy", "name": "Lemmy", "adapter": "lemmy", "url": "https://lemmy.world/api/v3/search", "keywords": ["hiring", "automation"]},
    {"community_id": "indiehackers", "name": "Indie Hackers", "adapter": "rss", "url": "https://www.indiehackers.com/feed.xml", "keywords": ["looking for", "hiring"]},
    {"community_id": "producthunt", "name": "Product Hunt discussions", "adapter": "rss", "url": "https://www.producthunt.com/feed", "keywords": ["voice", "ai"]},
    {"community_id": "google-news", "name": "Google News RSS", "adapter": "rss", "url": "https://news.google.com/rss/search", "keywords": ["voice AI receptionist"]},
    {"community_id": "sam-gov", "name": "SAM.gov", "adapter": "sam", "url": "https://api.sam.gov/opportunities/v2/search", "keywords": ["artificial intelligence", "call center"]},
    {"community_id": "uk-contracts", "name": "UK Contracts Finder", "adapter": "uk_contracts", "url": "https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search", "keywords": ["software", "automation"]},
    {"community_id": "remoteok", "name": "RemoteOK", "adapter": "remoteok", "url": "https://remoteok.com/api", "keywords": ["voice", "llm"]},
    {"community_id": "wwr", "name": "We Work Remotely", "adapter": "rss", "url": "https://weworkremotely.com/remote-jobs.rss", "keywords": ["engineer"]},
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_communities(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        count = connection.execute("SELECT COUNT(*) FROM community_sources").fetchone()
        if int(count[0]) == 0:
            for item in DEFAULT_COMMUNITIES:
                connection.execute(
                    """INSERT INTO community_sources (
                           community_id, name, adapter, url, keywords_json, enabled, last_status, updated_at
                       ) VALUES (?, ?, ?, ?, ?, ?, 'idle', ?)""",
                    (item["community_id"], item["name"], item["adapter"], item["url"], json.dumps(item["keywords"]), True, _now()),
                )
    return list_communities(db_target)


def list_communities(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        rows = connection.execute("SELECT * FROM community_sources ORDER BY name").fetchall()
    results = []
    for row in rows:
        item = dict(row)
        item["enabled"] = bool(item["enabled"])
        try:
            item["keywords"] = json.loads(str(item.get("keywords_json") or "[]"))
        except json.JSONDecodeError:
            item["keywords"] = []
        results.append(item)
    return results


def save_community(db_target: DatabaseTarget, payload: dict[str, object]) -> dict[str, object]:
    community_id = str(payload.get("community_id") or "").strip()
    if not community_id:
        raise ValueError("community_id is required.")
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO community_sources (
                   community_id, name, adapter, url, keywords_json, enabled, last_status, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, 'idle', ?)
               ON CONFLICT(community_id) DO UPDATE SET
                   name = excluded.name,
                   adapter = excluded.adapter,
                   url = excluded.url,
                   keywords_json = excluded.keywords_json,
                   enabled = excluded.enabled,
                   updated_at = excluded.updated_at""",
            (
                community_id,
                str(payload.get("name") or community_id),
                str(payload.get("adapter") or "rss"),
                str(payload.get("url") or ""),
                json.dumps(payload.get("keywords") or []),
                bool(payload.get("enabled", True)),
                _now(),
            ),
        )
    return next(item for item in list_communities(db_target) if item["community_id"] == community_id)


def _robots_allows(budget: FetchBudget, url: str) -> bool:
    parts = urlsplit(url)
    robots = f"{parts.scheme}://{parts.netloc}/robots.txt"
    status, body = budget.get(robots)
    if status >= 400 or not body:
        return True
    ua_block = False
    apply = False
    for line in body.splitlines():
        clean = line.split("#", 1)[0].strip()
        if clean.lower().startswith("user-agent:"):
            agent = clean.split(":", 1)[1].strip()
            apply = agent == "*" or "ls-gtm" in agent.lower()
        elif apply and clean.lower().startswith("disallow:"):
            path = clean.split(":", 1)[1].strip()
            if path == "/":
                ua_block = True
    return not ua_block


def _record_items(db_target: DatabaseTarget, source: dict[str, object], items: list[dict[str, object]]) -> int:
    services = ensure_service_profile(db_target)
    kept = 0
    for item in items:
        item.setdefault("source", source["adapter"])
        item.setdefault("community_id", source["community_id"])
        saved = record_intent_signal(db_target, item, services)
        if saved.get("status") == "kept":
            kept += 1
    return kept


def run_adapter(db_target: DatabaseTarget, source: dict[str, object], budget: FetchBudget) -> list[dict[str, object]]:
    adapter = str(source["adapter"])
    url = str(source["url"])
    keywords = source.get("keywords") or []
    query = str(keywords[0]) if keywords else "automation"
    if adapter == "discourse":
        status, body = budget.get(url.rstrip("/") + "/latest.json")
        payload = parse_json(body) if status < 300 else {}
        topics = ((payload.get("topic_list") or {}).get("topics") if isinstance(payload, dict) else []) or []
        return [
            {
                "external_id": str(topic.get("id")),
                "role_title": str(topic.get("title") or ""),
                "body": str(topic.get("excerpt") or topic.get("title") or ""),
                "source_url": f"{url.rstrip('/')}/t/{topic.get('slug')}/{topic.get('id')}",
                "posted_at": str(topic.get("created_at") or ""),
                "location": "",
            }
            for topic in topics[:15]
            if isinstance(topic, dict)
        ]
    if adapter == "github":
        status, body = budget.get(f"{url}?q={quote_plus(query + ' is:issue')}&per_page=10")
        payload = parse_json(body) if status < 300 else {}
        items = payload.get("items") if isinstance(payload, dict) else []
        return [
            {
                "external_id": str(item.get("id")),
                "role_title": str(item.get("title") or ""),
                "body": str(item.get("body") or ""),
                "source_url": str(item.get("html_url") or ""),
                "posted_at": str(item.get("created_at") or ""),
                "company_name": str((item.get("repository_url") or "").rsplit("/", 1)[-1]),
            }
            for item in items or []
            if isinstance(item, dict)
        ]
    if adapter == "stackexchange":
        status, body = budget.get(
            f"{url}?order=desc&sort=activity&q={quote_plus(query)}&site=stackoverflow&pagesize=10"
        )
        payload = parse_json(body) if status < 300 else {}
        return [
            {
                "external_id": str(item.get("question_id")),
                "role_title": str(item.get("title") or ""),
                "body": str(item.get("title") or ""),
                "source_url": str(item.get("link") or ""),
                "posted_at": str(item.get("creation_date") or ""),
            }
            for item in (payload.get("items") if isinstance(payload, dict) else []) or []
            if isinstance(item, dict)
        ]
    if adapter == "devto":
        status, body = budget.get(f"{url}?tag={quote_plus(query)}&per_page=10")
        payload = parse_json(body) if status < 300 else []
        return [
            {
                "external_id": str(item.get("id")),
                "role_title": str(item.get("title") or ""),
                "body": str(item.get("description") or ""),
                "source_url": str(item.get("url") or ""),
                "posted_at": str(item.get("published_at") or ""),
            }
            for item in payload if isinstance(payload, list) and isinstance(item, dict)
        ]
    if adapter == "hn":
        status, body = budget.get(f"{url}?query={quote_plus(query)}&tags=story&hitsPerPage=10")
        payload = parse_json(body) if status < 300 else {}
        return [
            {
                "external_id": str(item.get("objectID")),
                "role_title": str(item.get("title") or ""),
                "body": str(item.get("story_text") or item.get("title") or ""),
                "source_url": f"https://news.ycombinator.com/item?id={item.get('objectID')}",
                "posted_at": str(item.get("created_at") or ""),
            }
            for item in (payload.get("hits") if isinstance(payload, dict) else []) or []
            if isinstance(item, dict)
        ]
    if adapter == "bluesky":
        status, body = budget.get(f"{url}?q={quote_plus(query)}&limit=10")
        payload = parse_json(body) if status < 300 else {}
        posts = payload.get("posts") if isinstance(payload, dict) else []
        return [
            {
                "external_id": str(item.get("uri")),
                "role_title": snippet_of(str((item.get("record") or {}).get("text") or ""), 120),
                "body": str((item.get("record") or {}).get("text") or ""),
                "source_url": f"https://bsky.app/profile/{(item.get('author') or {}).get('handle')}",
                "posted_at": str((item.get("record") or {}).get("createdAt") or ""),
            }
            for item in posts or []
            if isinstance(item, dict)
        ]
    if adapter == "mastodon":
        status, body = budget.get(f"{url}?q={quote_plus(query)}&type=statuses&limit=10")
        payload = parse_json(body) if status < 300 else {}
        return [
            {
                "external_id": str(item.get("id")),
                "role_title": snippet_of(re.sub("<[^>]+>", " ", str(item.get("content") or "")), 120),
                "body": re.sub("<[^>]+>", " ", str(item.get("content") or "")),
                "source_url": str(item.get("url") or ""),
                "posted_at": str(item.get("created_at") or ""),
            }
            for item in (payload.get("statuses") if isinstance(payload, dict) else []) or []
            if isinstance(item, dict)
        ]
    if adapter == "lemmy":
        status, body = budget.get(f"{url}?q={quote_plus(query)}&type_=Posts&limit=10")
        payload = parse_json(body) if status < 300 else {}
        posts = payload.get("posts") if isinstance(payload, dict) else []
        results = []
        for row in posts or []:
            post = row.get("post") if isinstance(row, dict) else None
            if not isinstance(post, dict):
                continue
            results.append(
                {
                    "external_id": str(post.get("id")),
                    "role_title": str(post.get("name") or ""),
                    "body": str(post.get("body") or ""),
                    "source_url": str(post.get("ap_id") or ""),
                    "posted_at": str(post.get("published") or ""),
                }
            )
        return results
    if adapter == "lobsters":
        status, body = budget.get(url)
        payload = parse_json(body) if status < 300 else []
        return [
            {
                "external_id": str(item.get("short_id")),
                "role_title": str(item.get("title") or ""),
                "body": str(item.get("title") or ""),
                "source_url": str(item.get("comments_url") or item.get("url") or ""),
                "posted_at": str(item.get("created_at") or ""),
            }
            for item in payload if isinstance(payload, list) and isinstance(item, dict)
        ][:15]
    if adapter == "remoteok":
        status, body = budget.get(url)
        payload = parse_json(body) if status < 300 else []
        if not isinstance(payload, list):
            return []
        return [
            {
                "external_id": str(item.get("id")),
                "role_title": str(item.get("position") or ""),
                "body": str(item.get("description") or ""),
                "company_name": str(item.get("company") or ""),
                "source_url": str(item.get("url") or ""),
                "posted_at": str(item.get("date") or ""),
                "location": "remote",
            }
            for item in payload if isinstance(payload, list) and isinstance(item, dict) and item.get("id")
        ][:25]
    if adapter == "rss":
        fetch_url = url
        if "news.google.com" in url:
            fetch_url = f"{url}?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"
        status, body = budget.get(fetch_url)
        if status >= 300 or "<" not in body:
            return []
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            return []
        items = []
        for node in root.findall("./channel/item")[:15]:
            items.append(
                {
                    "external_id": (node.findtext("guid") or node.findtext("link") or node.findtext("title") or ""),
                    "role_title": (node.findtext("title") or "").strip(),
                    "body": node.findtext("description") or "",
                    "source_url": (node.findtext("link") or "").strip(),
                    "posted_at": node.findtext("pubDate") or "",
                }
            )
        return items
    if adapter in {"hashnode", "sam", "uk_contracts"}:
        # These public endpoints need a free key or a POST body. Stay disabled unless a fixture fetch returns data.
        status, body = budget.get(url)
        payload = parse_json(body) if status < 300 else {}
        if isinstance(payload, dict) and payload.get("items"):
            return [
                {
                    "external_id": str(item.get("id") or item.get("title")),
                    "role_title": str(item.get("title") or ""),
                    "body": str(item.get("description") or item.get("title") or ""),
                    "source_url": str(item.get("url") or url),
                    "posted_at": str(item.get("posted_at") or ""),
                }
                for item in payload["items"]
                if isinstance(item, dict)
            ]
        return []
    return []


def run_one_community(
    db_target: DatabaseTarget,
    community_id: str,
    *,
    fetch=None,
    live: bool = True,
) -> dict[str, object]:
    sources = {str(item["community_id"]): item for item in ensure_communities(db_target)}
    source = sources.get(community_id)
    if source is None:
        raise ValueError("Community source was not found.")
    if not live:
        return {"community_id": community_id, "status": "ok", "signals": 0, "kept": 0, "error": ""}
    budget = FetchBudget(db_target, limit=8, fetch=fetch)
    status = "ok"
    error = ""
    kept = 0
    count = 0
    try:
        if fetch is None and not _robots_allows(budget, str(source["url"])):
            raise ValueError("robots.txt disallows this source")
        items = run_adapter(db_target, source, budget)
        count = len(items)
        kept = _record_items(db_target, source, items)
    except Exception as exc:
        status = "error"
        error = str(exc)
    with database(db_target) as connection:
        connection.execute(
            """UPDATE community_sources
               SET last_run_at = ?, last_status = ?, last_error = ?, signal_count = signal_count + ?,
                   qualified_yield = qualified_yield + ?, updated_at = ?
               WHERE community_id = ?""",
            (_now(), status, error, count, kept, _now(), source["community_id"]),
        )
    return {"community_id": community_id, "status": status, "signals": count, "kept": kept, "error": error}


def run_communities(db_target: DatabaseTarget, *, fetch=None, limit: int = 8) -> dict[str, object]:
    sources = [item for item in ensure_communities(db_target) if item.get("enabled")]
    report = [run_one_community(db_target, str(source["community_id"]), fetch=fetch, live=True) for source in sources[:limit]]
    return {"sources": report, "fetches": sum(int(item.get("signals") or 0) for item in report)}
