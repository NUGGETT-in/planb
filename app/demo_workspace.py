"""the demo workspace: the product's own screens, filled with sample runs.

the public site shows one campaign being caught. this shows what a team would
see after a week of using waffled: a history of checked campaigns, each with
its verdict, findings and the brief it was held against. there is no sign-in,
no database and nothing is saved. every run below is a synthetic campaign put
through the same pipeline as the playground (public_demo.run), so each verdict
is the engine's real answer, recomputed on every cold start and identical each
time (the determinism rule).

the hard lines still hold: read-only, no llm in any verdict, and a check that
cannot run says so.
"""
import copy
from functools import lru_cache

from app import public_demo
from app.public_demo import GROUPS, GROUP_OF, CHANNEL_LABELS, capture_of

WORKSPACE = {
    "name": "YourShop",
    "platform": "MoEngage",
    "member": {"name": "Demo user", "role": "CRM lead"},
    "note": "a sample workspace. the campaigns are made up; the checks are real.",
}

# the brief the sample team signed off, as the product shows it. one row per
# campaign, same rows the engine matches against (public_demo._brief).
def _brief_rows() -> list:
    rows = []
    for channel in ("push", "sms", "email", "whatsapp", "inapp"):
        c = public_demo._campaign(channel, corrected=True)
        rows.append({"campaign_name": c["name"], "channel": channel,
                     "channel_label": CHANNEL_LABELS[channel],
                     "subject": c["content"]["subject"], "copy": c["content"]["body"],
                     "audience": c["audience"]["description"],
                     "send_at": c["schedule"]["send_at"], "status": "approved"})
    return rows


def _base(channel: str) -> dict:
    return copy.deepcopy(public_demo._campaign(channel, corrected=True))


def _set_body(c: dict, body: str) -> None:
    c["content"]["body"] = body
    if "template" in c:
        c["template"]["body"] = body


# each sample run: who checked it, when, and what was different about the
# draft. ordered newest first, the way the history screen lists them.
def _runs_spec() -> list:
    specs = []

    def add(run_id, checked_at, checked_by, channel, story, change=None):
        c = _base(channel)
        if change:
            change(c)
        specs.append({"id": run_id, "checked_at": checked_at, "checked_by": checked_by,
                      "story": story, "campaign": c})

    add("run-108", "2026-12-18T17:58:00+05:30", "Ananya", "push",
        "re-checked after fixing the offer. goes out as briefed.")
    add("run-107", "2026-12-18T17:52:00+05:30", "Ananya", "push",
        "the offer was copied as 50% instead of the briefed 20%.",
        lambda c: _set_body(c, "50% off everything this weekend. Use code WEEKEND."))
    add("run-106", "2026-12-18T15:10:00+05:30", "Rohit", "whatsapp",
        "the approved template was paused by meta an hour before the send.",
        lambda c: c["template"].update(status="PAUSED"))
    add("run-105", "2026-12-17T19:30:00+05:30", "Rohit", "sms",
        "a name placeholder with no fallback, and an emoji that makes the sms bill as two.",
        lambda c: _set_body(c, "Hi {{user.first_name}} \U0001F389 20% off everything this weekend. "
                               "Use code WEEKEND at checkout before Sunday midnight, on every order."))
    add("run-104", "2026-12-17T12:05:00+05:30", "Meera", "email",
        "set to ignore do-not-disturb hours and the frequency cap, with no preview text.",
        lambda c: (c["settings"].update(bypass_dnd=True, ignore_fc=True), c["content"].pop("preview", None)))
    add("run-103", "2026-12-16T16:40:00+05:30", "Meera", "inapp",
        "matches the brief on every point.")
    add("run-102", "2026-12-16T11:20:00+05:30", "Ananya", "email",
        "the audience was switched to lapsed users, and the send moved a day early.",
        lambda c: (c["audience"].update(description="lapsed users"),
                   c["schedule"].update(send_at="2026-10-09T10:00:00+05:30")))
    add("run-101", "2026-12-15T18:15:00+05:30", "Rohit", "push",
        "a new campaign with no row in the brief, so the brief checks could not run.",
        lambda c: c.update(name="flash sale push"))
    return specs


def _summary(run: dict) -> dict:
    counts = {"passed": 0, "failed": 0, "could_not_verify": 0, "not_applicable": 0}
    for check in run["checks"]:
        counts[check["status"]] += 1
    return {"id": run["id"], "checked_at": run["checked_at"], "checked_by": run["checked_by"],
            "campaign_name": run["campaign"]["name"], "channel": run["campaign"]["channel"],
            "channel_label": CHANNEL_LABELS[run["campaign"]["channel"]],
            "audience_count": run["campaign"]["audience_count"],
            "verdict": run["verdict"], "story": run["story"],
            "findings": len(run["findings"]), "counts": counts}


@lru_cache(maxsize=1)
def _runs() -> dict:
    out = {}
    for spec in _runs_spec():
        c = spec["campaign"]
        verdict = public_demo.run(capture_of(c), c["channel"])
        out[spec["id"]] = {
            "id": spec["id"], "checked_at": spec["checked_at"], "checked_by": spec["checked_by"],
            "story": spec["story"],
            "campaign": {"name": c["name"], "channel": c["channel"],
                         "channel_label": CHANNEL_LABELS[c["channel"]],
                         "subject": c["content"].get("subject"), "body": c["content"].get("body"),
                         "preview": c["content"].get("preview"), "links": c["content"].get("links", []),
                         "audience": c["audience"]["description"], "audience_count": c["audience"]["count"],
                         "send_at": c["schedule"]["send_at"], "settings": c.get("settings", {}),
                         "template": c.get("template")},
            "verdict": verdict["verdict"],
            "brief_matched": verdict["brief_matched"],
            "brief_match_reason": verdict["brief_match_reason"],
            "findings": verdict["findings"],
            "not_verified": verdict["not_verified"],
            "checks": verdict["checks"],
            "duration_ms": verdict.get("duration_ms"),
        }
    return out


def workspace() -> dict:
    """everything the home and history screens need in one response."""
    runs = [_summary(r) for r in _runs().values()]
    by_verdict = {}
    for r in runs:
        by_verdict[r["verdict"]] = by_verdict.get(r["verdict"], 0) + 1
    return {"workspace": WORKSPACE, "runs": runs,
            "totals": {"runs": len(runs), "by_verdict": by_verdict,
                       "findings": sum(r["findings"] for r in runs)}}


def run_detail(run_id: str) -> dict:
    run = _runs().get(run_id)
    if run is None:
        raise KeyError(run_id)
    return run


def briefs() -> dict:
    return {"briefs": [{"id": "weekend-sale", "name": "Weekend sale brief",
                        "uploaded_at": "2026-12-15T10:00:00+05:30", "uploaded_by": "Meera",
                        "rows": _brief_rows()}]}


def rules() -> dict:
    """the checks, grouped by the question each answers, as the checks screen lists them."""
    pack = {r["id"]: r for r in public_demo._rules()}
    groups = []
    for key, question, ids in GROUPS:
        groups.append({"group": key, "question": question, "checks": [
            {"rule_id": rid, "plain": pack[rid].get("plain", ""), "severity": pack[rid].get("severity"),
             "channels": (pack[rid].get("applies_to") or {}).get("channels", [])}
            for rid in ids if rid in pack]})
    return {"groups": groups, "total": sum(len(g["checks"]) for g in groups),
            "ungrouped": [rid for rid in pack if rid not in GROUP_OF]}
