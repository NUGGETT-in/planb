"""
campaign identity: the key a campaign keeps across re-checks.

this lives on its own because more than one thing needs it and none of them
should have to import each other to get it. acknowledgements attach a marketer's
judgement to a campaign; briefs attach an intent to one; both need the same
answer to "which campaign is this", and the first arrangement - where briefs
reached through acknowledgements for it - was a genuine import cycle.

the module depends on nothing else in app/, which is what keeps it usable from
anywhere in the pipeline.
"""

import re

_UNSAFE = re.compile(r"[^a-z0-9]+")


def campaign_key(vendor: str, fields: dict, run_id: str = "") -> str:
    """a stable identity for a campaign, from whatever the capture yielded.

    the vendor's own id when extraction found one, which is the only genuinely
    stable answer: it survives the campaign being renamed. then the name. then
    the run's own id, which deliberately does not persist across runs at all.

    that last fallback is the important one. a key that might collide is worse
    than one that does not persist, because two nameless campaigns sharing a key
    would mean one campaign's judgements, or one campaign's brief, silently
    landing on another.
    """
    campaign_id = str(fields.get("campaign_id") or "").strip()
    if campaign_id:
        return f"{vendor}:id:{campaign_id}"

    name = str(fields.get("campaign_name") or "").strip().lower()
    if name:
        return f"{vendor}:name:{_UNSAFE.sub('-', name).strip('-')}"

    return f"{vendor}:run:{run_id}"
