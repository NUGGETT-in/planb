"""the public, no-login demo: the real engine on synthetic campaigns.

this exists so anyone (a recruiter, a hiring manager, a curious marketer) can
open one link and watch waffled catch a wrong offer before it goes out. it has
no accounts, no database and no stored runs: every request builds a synthetic
capture, sends it through the same parse -> extract -> brief match -> check
pipeline the product uses, and returns the verdict. nothing is written
anywhere except the brief's raw archive, which lands in a temp folder.

the hard lines still hold: it never touches a real platform, the verdict comes
from the deterministic rulepack (no llm), and a check that cannot run says so.

the campaigns use their own synthetic vendor, `showcase`: the demo shape plus
the send settings and template body, so every check that can run offline does.
"""
import csv
import io
import json
import os
import tempfile
from functools import lru_cache

# must be set before app.brief is imported: it fixes its archive folder at import.
# hosts like vercel only allow writes under the temp folder.
os.environ.setdefault("PLANB_STORAGE_DIR", tempfile.gettempdir())

from app import demo  # noqa: E402
from app.brief import parse_brief  # noqa: E402
from app.brief_match import resolve  # noqa: E402
from app.check_engine import load_rulepack, run_checks  # noqa: E402
from app.extraction import extract_campaign  # noqa: E402
from app.har_parser import parse_har  # noqa: E402

VENDOR = "showcase"
MAX_TEXT = 1000  # a visitor can rewrite the copy, but not post a novel at the engine
LINK = "https://shop.example/weekend-offer"

# the four questions a marketer asks, in the order the page shows them.
GROUPS = [
    ("briefed", "is this what we briefed?", ["brief_channel_matches", "brief_segment_matches", "brief_offer_matches",
                                             "brief_subject_matches", "brief_copy_matches", "brief_send_time_matches"]),
    ("reach", "will it reach people?", ["wa_template_chosen", "wa_template_active", "opt_in_not_bypassed",
                                        "dnd_not_bypassed", "fc_not_ignored", "sms_promo_on_trans_route"]),
    ("read", "will it read right?", ["campaign_named", "subject_present", "body_present", "unresolved_tokens",
                                     "unresolved_tokens_subject", "unrecognised_tokens", "personalisation_fallback",
                                     "sms_length", "push_title_length", "whatsapp_length",
                                     "email_preview_text_present", "email_subject_length", "sms_unicode_cost"]),
    ("tap", "will the tap work?", ["links_resolve", "link_tokens_unresolved", "deeplink_lands_on_content"]),
]
GROUP_OF = {rid: key for key, _, ids in GROUPS for rid in ids}

# where a marketer would go to fix a field, in the platform's own words.
FIX_IN = {"body": "content \u203a message body", "subject": "content \u203a subject",
          "links": "content \u203a links", "email_preview_text": "content \u203a preview text",
          "segment_description": "audience", "target_audience": "audience",
          "send_time": "schedule", "scheduled_at": "schedule", "channel": "channel",
          "campaign_name": "campaign name", "wa_template_id": "template", "template_status": "template",
          "bypass_dnd": "delivery controls \u203a do not disturb",
          "ignore_fc": "delivery controls \u203a frequency capping",
          "bypass_opt_in": "delivery controls \u203a opt-in"}

CHANNEL_LABELS = {"push": "push", "sms": "sms", "email": "email",
                  "whatsapp": "whatsapp", "inapp": "in-app"}


# the site tells one story: a weekend sale approved at 20% off that goes out as
# 50%. the demo campaign says exactly what the page says, so the playground and
# the story never disagree.
STORY_SUBJECT = "Weekend sale"
STORY_BODY = "{pct}% off everything this weekend. Use code WEEKEND."
STORY_AUDIENCE = 400_000
STORY_SEND_AT = "2026-12-19T10:00:00+05:30"  # the saturday the site's story is set on


def _campaign(channel: str, corrected: bool = False) -> dict:
    campaign = demo.fields(channel, corrected=corrected)
    campaign["content"]["subject"] = STORY_SUBJECT
    campaign["content"]["body"] = STORY_BODY.format(pct=20 if corrected else 50)
    campaign["audience"]["count"] = STORY_AUDIENCE
    campaign["schedule"]["send_at"] = STORY_SEND_AT
    campaign["audience"]["description"] = "all customers"
    campaign["content"]["links"] = [LINK]
    campaign["settings"] = {"bypass_opt_in": False, "bypass_dnd": False,
                            "ignore_fc": False, "message_type": "PROMO"}
    if channel == "whatsapp":
        campaign["template"]["body"] = campaign["content"]["body"]
    return campaign


def _brief_bytes() -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["campaign name", "channel", "subject", "approved copy",
                     "copy status", "target audience", "send time"])
    for channel in demo.CHANNELS:
        c = _campaign(channel, corrected=True)
        writer.writerow([c["name"], channel, c["content"]["subject"], c["content"]["body"],
                         "approved", c["audience"]["description"], c["schedule"]["send_at"]])
    return out.getvalue().encode()


@lru_cache(maxsize=1)
def _brief() -> dict:
    """the demo brief, parsed once per process (raw-before-parse still applies)."""
    return parse_brief("waffled-demo-brief.csv", _brief_bytes(), vendor=VENDOR)


@lru_cache(maxsize=1)
def _rules() -> list:
    """the pack's rules in the page's order: grouped by the question they answer.
    a rule the pack gains later, with no group yet, goes last rather than vanishing."""
    order = {rid: i for i, rid in enumerate(rid for _, _, ids in GROUPS for rid in ids)}
    rules = load_rulepack()["rules"]
    return sorted(rules, key=lambda r: order.get(r["id"], len(order)))


def scenarios() -> dict:
    """what the demo page needs to draw itself: per channel, what the brief
    asked for and what the draft in the dashboard actually says."""
    out = []
    for channel in demo.CHANNELS:
        draft = _campaign(channel, corrected=False)
        approved = _campaign(channel, corrected=True)
        out.append({
            "channel": channel,
            "label": CHANNEL_LABELS[channel],
            "campaign_name": draft["name"],
            "brief": {"subject": approved["content"]["subject"],
                      "body": approved["content"]["body"],
                      "audience": approved["audience"]["description"]},
            "draft": {"subject": draft["content"]["subject"],
                      "body": draft["content"]["body"],
                      "audience": draft["audience"]["description"],
                      "audience_count": draft["audience"]["count"]},
        })
    return {"vendor": VENDOR, "scenarios": out,
            "groups": [{"group": key, "question": q, "count": len(ids)} for key, q, ids in GROUPS],
            "checks": [{"rule_id": r["id"], "group": GROUP_OF.get(r["id"], "other"),
                        "plain": r.get("plain", "")} for r in _rules()]}


def _capture(channel: str, subject: str | None, body: str | None) -> bytes:
    campaign = _campaign(channel, corrected=False)
    if subject is not None:
        campaign["content"]["subject"] = subject
    if body is not None:
        campaign["content"]["body"] = body
        if "template" in campaign:
            campaign["template"]["body"] = body
    return capture_of(campaign)


def capture_of(campaign: dict) -> bytes:
    """a synthetic capture holding one campaign, shaped like a real har."""
    channel = campaign["channel"]
    return json.dumps({"log": {"version": "1.2", "entries": [{
        "request": {"method": "GET", "url": f"https://demo-platform.example/api/campaigns/{channel}"},
        "response": {"status": 200, "content": {"mimeType": "application/json",
                     "text": json.dumps({"data": {"campaign": campaign}})}},
    }]}}).encode()


def _applies(rule: dict, channel: str, fields: dict) -> bool:
    """the engine's own skip conditions, mirrored so every rule gets a status."""
    applies = rule.get("applies_to") or {}
    inputs = applies.get("inputs")
    if inputs and "campaign" not in inputs:
        return False
    channels = [str(c).lower() for c in applies.get("channels", [])]
    if channels and channel not in channels:
        return False
    guard = rule.get("when") or {}
    if guard:
        value = fields.get(guard.get("path", ""))
        if value not in (None, "", []) and str(value).strip().lower() != str(guard.get("equals", "")).strip().lower():
            return False
    return True


def check(channel: str, subject: str | None = None, body: str | None = None) -> dict:
    """run one check. subject/body default to the draft as it sits in the
    dashboard; pass the visitor's edit to re-check their fix."""
    channel = (channel or "").strip().lower()
    if channel not in demo.CHANNELS:
        raise ValueError("choose one of: " + ", ".join(demo.CHANNELS))
    for value in (subject, body):
        if value is not None and len(value) > MAX_TEXT:
            raise ValueError(f"keep the copy under {MAX_TEXT} characters")

    return run(_capture(channel, subject, body), channel)


def run(capture: bytes, channel: str) -> dict:
    """the product pipeline on one synthetic capture: parse, extract, match the
    brief, check. shared by the playground and the demo workspace."""
    extracted = extract_campaign(parse_har(capture), vendor=VENDOR)
    fields = extracted.get("fields", {})
    match = resolve(VENDOR, fields, _brief()["campaigns"])
    brief = match["brief"] if match["brief"] is not None else {"unmatched_reason": match["reason"]}
    verdict = run_checks(extracted, network=False, brief=brief)

    # one status per rule in the pack, so the page can fill all 28 squares
    # without guessing: failed and could-not-verify come from the engine itself.
    failed = {f["rule_id"] for f in verdict["findings"]}
    unverified = {n["rule_id"] for n in verdict["not_verified"]}
    statuses = []
    for rule in _rules():
        rid = rule["id"]
        if rid in failed:
            status = "failed"
        elif rid in unverified:
            status = "could_not_verify"
        elif _applies(rule, channel, fields):
            status = "passed"
        else:
            status = "not_applicable"
        statuses.append({"rule_id": rid, "group": GROUP_OF.get(rid, "other"), "status": status})

    for finding in verdict["findings"]:
        evidence = finding.get("evidence") or {}
        field = evidence.get("field", "")
        if not field and evidence.get("fields"):
            # a placeholder rule names every field it scanned; the body is where
            # a marketer would usually go, so point there when it was scanned.
            scanned = evidence["fields"]
            field = "body" if "body" in scanned else scanned[0]
        finding["fix_in"] = FIX_IN.get(field, field)

    verdict["checks"] = statuses
    verdict["channel"] = channel
    verdict["brief_matched"] = match["matched"]
    verdict["brief_match_reason"] = match["reason"]
    return verdict
