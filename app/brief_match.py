"""
matching a sheet row to the campaign on screen.

this is the part of briefs most likely to be wrong in a way nobody notices, so
it is kept separate and its rules are stated rather than implied.

the problem, from a real 1013-row client workbook. the sheet carries no moengage
campaign id, and cannot: a brief is written before the campaign exists. the only
thing both sides hold is the campaign name, typed by hand into the dashboard by
the same person who wrote the row. with the sheet's bookkeeping serial removed:

    name alone                 25.0% of rows collide
    channel + name              3.0%
    channel + name + send date  0.0%

a quarter of names are shared, mostly for a good reason - "Insurance Upsell -
Jul W1" runs on push, sms and rcs, three rows, one intent per channel. channel
is free on both sides, and takes the collision rate to 3%.

so the resolution order is:

  1. a pin. a human confirmed once that this moengage campaign is that sheet
     row, and the pin is stored against the campaign id, which is stable. this
     is exact, survives renames on both sides, and is the only mechanism here
     that cannot be wrong.
  2. channel + normalised name, exactly one hit.
  3. anything else - no hit, or several - is not a match. it returns candidates
     for a human to pin, and the rules report could_not_verify.

there is no fuzzy fallback. the closest pairs in the real sheet differ by a
single word ("Travel Offer Nudge - Jul W1" against "Travel Offer Nudge - Jul
W2"), so a similarity threshold loose enough to absorb a typo is also loose
enough to pick the wrong week's campaign. candidates are offered to a person;
they are never silently adopted.
"""

import difflib

from app.brief import match_key, normalise_name

# how close a name has to be before it is worth showing a human as a candidate.
# only ever used to suggest, never to decide.
_SUGGEST_RATIO = 0.72
_MAX_CANDIDATES = 5


def resolve(vendor: str, fields: dict, campaigns: dict, pin: str = "") -> dict:
    """-> {matched, key, brief, reason, candidates}.

    `campaigns` is a brief snapshot's {match key: entry}. `pin` is a key a human
    already confirmed for this campaign, which wins over everything else.
    """
    name = fields.get("campaign_name") or ""
    channel = fields.get("channel") or ""
    out = {"matched": False, "key": "", "brief": None, "reason": "", "candidates": []}

    if pin and pin in campaigns:
        entry = campaigns[pin]
        if entry.get("ambiguous"):
            out["reason"] = ("the row this campaign is pinned to is one of several "
                             "claiming the same name and channel. fix the sheet, or "
                             "re-pin once it is unambiguous.")
            return out
        out.update(matched=True, key=pin, brief=entry, reason="pinned by a human")
        return out

    if pin:
        out["reason"] = ("this campaign is pinned to a brief row that the current "
                         "sheet no longer contains. re-upload the sheet, or pin it "
                         "again.")
        out["candidates"] = _candidates(name, channel, campaigns)
        return out

    if not name:
        out["reason"] = ("nothing in the capture names this campaign, so there is no "
                         "way to find its row in the sheet.")
        return out

    if not channel:
        out["reason"] = ("the campaign's channel could not be determined, and a name "
                         "on its own is not specific enough to match a brief: in a "
                         "real sheet a quarter of names are shared between channels.")
        out["candidates"] = _candidates(name, "", campaigns)
        return out

    key = match_key(vendor, channel, name)
    entry = campaigns.get(key)
    if entry is None:
        out["reason"] = (f"no row in the sheet is a {channel} campaign called "
                         f"'{name}'.")
        out["candidates"] = _candidates(name, channel, campaigns)
        return out

    if entry.get("ambiguous"):
        out["reason"] = (f"more than one row in the sheet is a {channel} campaign "
                         f"called '{name}', so which intent this is meant to match "
                         "is ambiguous. give each campaign one row, or pin this one.")
        return out

    out.update(matched=True, key=key, brief=entry, reason="matched on channel and name")
    return out


def _candidates(name: str, channel: str, campaigns: dict) -> list[dict]:
    """the closest rows, for a human to choose between. suggestions only.

    rows on the campaign's own channel are offered first, because a name shared
    across channels is the common case and the right row is almost always the
    one on the matching tab.
    """
    wanted = normalise_name(name)
    scored = []
    for key, entry in campaigns.items():
        if entry.get("ambiguous"):
            continue
        their_name = normalise_name(entry.get("campaign_name", ""))
        their_channel = (entry.get("expectations", {}) or {}).get("channel", "")
        ratio = difflib.SequenceMatcher(None, wanted, their_name).ratio()
        # "diwali sale" against "diwali sale final v3" scores 0.71 on ratio
        # alone, under any sane threshold, yet it is exactly the rename a human
        # needs offered. one name containing the other is its own signal.
        if wanted and their_name and (wanted in their_name or their_name in wanted):
            ratio = max(ratio, _SUGGEST_RATIO)
        if ratio < _SUGGEST_RATIO:
            continue
        same_channel = bool(channel) and str(their_channel).lower() == str(channel).lower()
        scored.append((same_channel, ratio, key, entry, their_channel))

    scored.sort(key=lambda s: (not s[0], -s[1]))
    return [{"key": key, "campaign_name": entry.get("campaign_name", ""),
             "channel": their_channel, "similarity": round(ratio, 3),
             "same_channel": same_channel}
            for same_channel, ratio, key, entry, their_channel in scored[:_MAX_CANDIDATES]]
