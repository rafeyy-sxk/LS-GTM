from __future__ import annotations

TEMPLATES = {
    "voice_ai": {
        "hiring": "Hi {first_name}, I saw {company} is hiring help for missed calls. I build voice AI receptionists that answer and book after hours.",
        "pain": "Hi {first_name}, {missing} stood out on {company}'s site. A voice agent could catch those missed calls without adding staff.",
    },
    "sms_automation": {
        "hiring": "Hi {first_name}, your post about SMS follow-up matches work I do for teams that lose leads after a missed call.",
        "pain": "Hi {first_name}, {company} looks like a fit for missed-call SMS. {missing}",
    },
    "fullstack_rescue": {
        "hiring": "Hi {first_name}, I help teams rescue broken sites and apps. Your note about needing a developer is the kind of work I take on.",
        "pain": "Hi {first_name}, I checked {company}'s public site. {missing} If useful, I can send a short fix list.",
    },
    "crm_integrations": {
        "hiring": "Hi {first_name}, I connect CRMs and automations such as HubSpot and n8n when follow-up is still manual.",
        "pain": "Hi {first_name}, {missing} A small HubSpot or n8n workflow could close that gap.",
    },
    "agentic_workflows": {
        "hiring": "Hi {first_name}, I build multi-agent workflows when a team needs more than a single chatbot.",
        "pain": "Hi {first_name}, {company} may benefit from an agent workflow around {service}. {missing}",
    },
    "llm_evals": {
        "hiring": "Hi {first_name}, I help teams evaluate and tighten LLM features before they reach customers.",
        "pain": "Hi {first_name}, if {company} is shipping model features, a lightweight eval pass can catch regressions early.",
    },
}


def render_template(service_id: str, signal_type: str, variables: dict[str, str]) -> str:
    service = TEMPLATES.get(service_id) or TEMPLATES["fullstack_rescue"]
    template = service.get(signal_type) or service.get("pain") or next(iter(service.values()))
    safe = {key: str(value) for key, value in variables.items()}
    for key, value in safe.items():
        template = template.replace("{" + key + "}", value)
    return template


def linkedin_note(variables: dict[str, str]) -> dict[str, str]:
    first = variables.get("first_name") or "there"
    company = variables.get("company") or "your team"
    service = variables.get("service") or "automation"
    return {
        "connection_note": f"Hi {first}, I work on {service} for teams like {company}. Open to connecting?",
        "dm": f"Hi {first}, if {company} is dealing with missed calls or a brittle site, I can share a short punch list.",
    }


def call_script(variables: dict[str, str]) -> str:
    return (
        f"Hi {variables.get('first_name') or 'there'}, this is Abdul. "
        f"I looked at {variables.get('company') or 'your site'} and noticed {variables.get('missing') or 'a few public gaps'}. "
        "Do you have two minutes to see if a fix is useful?"
    )
