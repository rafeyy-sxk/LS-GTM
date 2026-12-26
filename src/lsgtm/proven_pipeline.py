from __future__ import annotations

from lsgtm.db import DatabaseTarget
from lsgtm.dossier import build_dossier, convert_kept_signal
from lsgtm.intent_discovery import list_intent_signals, run_intent_discovery
from lsgtm.offer_builder import build_offer, call_brief
from lsgtm.win_score import list_qualified_leads, score_lead


def run_proven_pipeline(db_target: DatabaseTarget, *, fetch=None, live: bool = True, limit: int = 12) -> dict[str, object]:
    discovery = run_intent_discovery(db_target, fetch=fetch, live=live)
    converted = []
    for signal in list_intent_signals(db_target, kept_only=True)[:limit]:
        lead = convert_kept_signal(db_target, int(signal["id"]))
        lead_id = int(lead["id"])
        build_dossier(db_target, lead_id, fetch=fetch, live=live)
        score = score_lead(db_target, lead_id)
        offer = None
        brief = None
        if score["qualified"]:
            offer = build_offer(db_target, lead_id)
            brief = call_brief(db_target, lead_id)
        converted.append({"lead_id": lead_id, "score": score, "offer": offer, "brief": brief})
    return {
        "discovery": discovery,
        "converted": converted,
        "qualified": list_qualified_leads(db_target),
    }
