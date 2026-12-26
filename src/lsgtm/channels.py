from __future__ import annotations

from lsgtm.outreach import gmail_configured

_CHANNELS = (
    ("email", "Email", "direct"),
    ("linkedin", "LinkedIn", "direct"),
    ("instagram", "Instagram", "direct"),
    ("x", "X", "direct"),
    ("reddit", "Reddit", "direct"),
    ("discord", "Discord", "direct"),
    ("hacker_news", "Hacker News", "community"),
    ("community", "Other communities", "community"),
)
CHANNEL_IDS = frozenset(channel_id for channel_id, _, _ in _CHANNELS)

def list_channel_statuses() -> list[dict[str, object]]:
    statuses = []
    for channel_id, label, mode in _CHANNELS:
        configured = channel_id == "email" and gmail_configured()
        statuses.append(
            {
                "id": channel_id,
                "label": label,
                "mode": mode,
                "provider": "gmail_smtp" if configured else None,
                "status": "ready" if configured else "unconfigured",
                "inbound_enabled": configured,
                "outbound_enabled": configured,
                "detail": (
                    "Gmail SMTP/IMAP is configured. Sends stay mocked unless LSGTM_ALLOW_REAL_SEND=1."
                    if configured
                    else "Choose a provider and approve its setup before connecting this channel."
                ),
            }
        )
    return statuses


def get_channel_status(channel_id: str) -> dict[str, object] | None:
    return next(
        (channel for channel in list_channel_statuses() if channel["id"] == channel_id),
        None,
    )
