"""the public, no-login demo: the real engine on synthetic campaigns.

this exists so anyone (a recruiter, a hiring manager, a curious marketer) can
open one link and watch waffled catch a wrong offer before it goes out. it has
no accounts, no database and no stored runs: every request builds a synthetic
capture, sends it through the same parse -> extract -> brief match -> check
pipeline the product uses, and returns the verdict. nothing is written
anywhere except the brief's raw archive, which lands in a temp folder.

the hard lines still hold: it never touches a real platform, the verdict comes
from the deterministic rulepack (no llm), and a check that cannot run says so.
"""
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
from app.check_engine import run_checks  # noqa: E402
from app.extraction import extract_campaign  # noqa: E402
from app.har_parser import parse_har  # noqa: E402

VENDOR = "demo"
MAX_TEXT = 1000  # a visitor can rewrite the copy, but not post a novel at the engine

CHANNEL_LABELS = {"push": "push", "sms": "sms", "email": "email",
                  "whatsapp": "whatsapp", "inapp": "in-app"}


@lru_cache(maxsize=1)
def _brief() -> dict:
    """the demo brief, parsed once per process. raw-before-parse still applies,
    so the archive goes to a temp folder on hosts with a read-only disk."""
    return parse_brief("waffled-demo-brief.csv", demo.brief_bytes(), vendor=VENDOR)


def scenarios() -> dict:
    """what the demo page needs to draw itself: per channel, what the brief
    asked for and what the draft in the dashboard actually says."""
    out = []
    for channel in demo.CHANNELS:
        draft = demo.fields(channel, corrected=False)
        approved = demo.fields(channel, corrected=True)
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
    return {"vendor": VENDOR, "scenarios": out}


def _capture(channel: str, subject: str | None, body: str | None) -> bytes:
    campaign = demo.fields(channel, corrected=False)
    if subject is not None:
        campaign["content"]["subject"] = subject
    if body is not None:
        campaign["content"]["body"] = body
    return json.dumps({"log": {"version": "1.2", "entries": [{
        "request": {"method": "GET", "url": f"https://demo-platform.example/api/campaigns/{channel}"},
        "response": {"status": 200, "content": {"mimeType": "application/json",
                     "text": json.dumps({"data": {"campaign": campaign}})}},
    }]}}).encode()


def check(channel: str, subject: str | None = None, body: str | None = None) -> dict:
    """run one check. subject/body default to the draft as it sits in the
    dashboard; pass the visitor's edit to re-check their fix."""
    channel = (channel or "").strip().lower()
    if channel not in demo.CHANNELS:
        raise ValueError("choose one of: " + ", ".join(demo.CHANNELS))
    for value in (subject, body):
        if value is not None and len(value) > MAX_TEXT:
            raise ValueError(f"keep the copy under {MAX_TEXT} characters")

    extracted = extract_campaign(parse_har(_capture(channel, subject, body)), vendor=VENDOR)
    match = resolve(VENDOR, extracted.get("fields", {}), _brief()["campaigns"])
    brief = match["brief"] if match["brief"] is not None else {"unmatched_reason": match["reason"]}
    verdict = run_checks(extracted, network=False, brief=brief)
    verdict["channel"] = channel
    verdict["brief_matched"] = match["matched"]
    verdict["brief_match_reason"] = match["reason"]
    return verdict
