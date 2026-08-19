"""
the campaign review list: everything captured, curated into a human-readable
summary grouped by where it lives in the dashboard - so a marketer can eyeball
the whole campaign on one screen and knows exactly which step to open to change
anything.

strictly read-only, like everything here. the compliant answer to "apply the
change from here" is: the list shows what is set and where to change it; the
human changes it in the vendor's own ui; a re-capture confirms the fix took.
"""

_TRUNCATE = 160


def _clip(value) -> str:
    text = str(value)
    return text if len(text) <= _TRUNCATE else text[:_TRUNCATE - 1] + "…"


def build_summary(fields: dict) -> list[dict]:
    """extracted fields -> ordered groups of {label, value, warn} rows.
    only fields that were actually captured appear; nothing is guessed."""
    groups: list[dict] = []

    def group(title: str, where: str, rows: list) -> None:
        kept = [r for r in rows if r is not None]
        if kept:
            groups.append({"title": title, "where": where, "rows": kept})

    def row(label: str, value, warn: bool = False):
        if value in (None, "", [], {}):
            return None
        return {"label": label, "value": _clip(value), "warn": warn}

    def flag(label: str, value, on_text: str):
        """compliance switch: quiet when off, loud when on."""
        if value is None:
            return None
        if value is True:
            return {"label": label, "value": on_text, "warn": True}
        return {"label": label, "value": "off", "warn": False}

    group("campaign", "step 1 · setup", [
        row("name", fields.get("campaign_name")),
        row("channel", fields.get("channel")),
        row("route", fields.get("message_type")),
        row("platforms", fields.get("platforms")),
    ])

    filters = fields.get("segment_filters")
    filter_count = len(filters.get("filters", [])) if isinstance(filters, dict) else None
    group("audience", "step 1 · audience", [
        row("target audience", fields.get("target_audience")),
        row("custom segment", fields.get("custom_segment")),
        row("segment filters", f"{filter_count} filter(s) set" if filter_count else None),
    ])

    group("content", "content step", [
        row("subject", fields.get("subject")),
        row("body", fields.get("body")),
        row("preview text", fields.get("email_preview_text")),
        row("subtitle", fields.get("subtitle")),
        row("android title", fields.get("android_title")),
        row("whatsapp template", fields.get("template_name") or fields.get("wa_template_id")),
        row("template status", fields.get("template_status"),
            warn=str(fields.get("template_status", "")).upper() not in ("", "ACTIVE")),
        row("template body", fields.get("template_body")),
    ])

    group("sender", "content step", [
        row("sms sender", fields.get("sms_sender")),
        row("whatsapp sender", fields.get("wa_sender")),
        row("email sender", fields.get("email_sender")),
        row("from address", fields.get("email_from")),
    ])

    group("delivery & compliance", "last step · delivery controls", [
        row("delivery", fields.get("delivery")),
        row("ttl", fields.get("ttl")),
        flag("bypass do-not-disturb", fields.get("bypass_dnd"),
             "ON - will message people during dnd hours"),
        flag("ignore frequency cap", fields.get("ignore_fc"),
             "ON - can message past the daily limit"),
        flag("bypass frequency cap", fields.get("bypass_fc"),
             "ON - can message past the daily limit"),
        flag("bypass opt-in preference", fields.get("bypass_opt_in"),
             "ON - ignores users' opt-in choice"),
    ])

    return groups
