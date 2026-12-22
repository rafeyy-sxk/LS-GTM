from __future__ import annotations

from typing import Optional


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
    return [
        {
            "id": channel_id,
            "label": label,
            "mode": mode,
            "provider": None,
            "status": "unconfigured",
            "inbound_enabled": False,
            "outbound_enabled": False,
            "detail": "Choose a provider and approve its setup before connecting this channel.",
        }
        for channel_id, label, mode in _CHANNELS
    ]


def get_channel_status(channel_id: str) -> Optional[dict[str, object]]:
    return next(
        (channel for channel in list_channel_statuses() if channel["id"] == channel_id),
        None,
    )
