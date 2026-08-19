"""
automatic capture: the buffer rule, and the hard lines it must not cross.

capture can now be left armed instead of clicked on per session, which changes
two things worth pinning.

the first is correctness. with the observer always present, a marketer moving
from campaign A to campaign B leaves both drafts in the tab's buffer, and
extraction takes the first match it finds - so the verdict would describe the
campaign they just left, and nothing on screen would say so. extension/shared.js
holds the rule that prevents it; these tests mirror that rule from the file
itself and then prove the fix through the real pipeline.

the second is consent. automatic capture is opt-in, off until a human turns it
on, and still never issues a request of its own. those are asserted against the
extension source, so a later change cannot quietly walk them back.
"""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from app.check_engine import run_checks
from app.extraction import extract_campaign
from app.har_parser import parse_har

EXT = Path(__file__).resolve().parent.parent / "extension"
SHARED = (EXT / "shared.js").read_text(encoding="utf-8")

DASHBOARD = "https://dashboard-01.moengage.com"


# ---------------------------------------------------------------- the mirror

def _campaign_pattern() -> re.Pattern:
    """read the campaign-id regex out of shared.js rather than restating it, so
    the mirror cannot drift from the rule it is mirroring."""
    found = re.search(r"const PLANB_CAMPAIGN_ID = /(.+?)/;", SHARED)
    assert found, "shared.js must define PLANB_CAMPAIGN_ID as a regex literal"
    return re.compile(found.group(1).replace(r"\/", "/"))


def _limit() -> int:
    found = re.search(r"const PLANB_BUFFER_LIMIT = (\d+);", SHARED)
    assert found, "shared.js must define PLANB_BUFFER_LIMIT"
    return int(found.group(1))


def campaign_of(url):
    found = _campaign_pattern().search(str(url))
    return found.group(1) if found else None


def absorb(buffer, entry, limit=None):
    """python mirror of planbAbsorb in extension/shared.js."""
    limit = _limit() if limit is None else limit
    out = list(buffer)
    incoming = campaign_of(entry["url"])
    if incoming:
        buffered = next((c for c in (campaign_of(e["url"]) for e in out) if c), None)
        if buffered and buffered != incoming:
            out = []
    existing = [i for i, e in enumerate(out) if e["url"] == entry["url"]]
    if existing:
        out.pop(existing[0])
    out.append(entry)
    while len(out) > limit:
        out.pop(0)
    return out


# ------------------------------------------------------------------ fixtures

def draft_entry(name, campaign_id, body="hello there"):
    payload = {"data": {"campaign_draft": {"draft": {
        "campaignName": name,
        "campaignType": "SMS Campaign",
        "message": body,
        "messageType": "PROMO",
        "selectedConnector": {"senderId": "PLANBX"},
    }}}}
    return {"url": DASHBOARD + "/draft/campaigns/get/" + campaign_id,
            "body": json.dumps(payload)}


def template_entry(template_id, status="ACTIVE"):
    payload = {"data": {"templateName": "welcome_v2", "status": status,
                        "body": "hi", "category": "MARKETING"}}
    return {"url": DASHBOARD + "/template_meta/" + template_id,
            "body": json.dumps(payload)}


def to_har(buffer):
    """the same synthetic HAR panel.js builds, pinned by test_extension_contract."""
    return json.dumps({"log": {
        "version": "1.2",
        "creator": {"name": "plan B extension", "version": "0.1.0"},
        "entries": [{
            "request": {"method": "GET", "url": e["url"], "headers": []},
            "response": {"status": 200, "headers": [], "content": {
                "mimeType": "application/json", "text": e["body"],
                "size": len(e["body"])}},
        } for e in buffer],
    }}).encode()


def checked_campaign(buffer):
    extracted = extract_campaign(parse_har(to_har(buffer)), "moengage")
    return extracted["fields"].get("campaign_name", "")


# -------------------------------------------------------- the correctness bug

def test_a_second_campaign_evicts_the_first():
    buffer = absorb([], draft_entry("campaign a", "aaa111"))
    buffer = absorb(buffer, draft_entry("campaign b", "bbb222"))
    assert len(buffer) == 1
    assert campaign_of(buffer[0]["url"]) == "bbb222"


def test_the_verdict_describes_the_campaign_on_screen_not_the_previous_one():
    """the whole reason the buffer rule exists, proven through the real parse
    and extract rather than the mirror alone."""
    unscoped = [draft_entry("campaign a", "aaa111"),
                draft_entry("campaign b", "bbb222")]
    assert checked_campaign(unscoped) == "campaign a", (
        "guard on the bug itself: without eviction, extraction takes the first "
        "draft it sees, which is the campaign the marketer already left"
    )

    scoped = []
    for entry in unscoped:
        scoped = absorb(scoped, entry)
    assert checked_campaign(scoped) == "campaign b"


def test_the_evicted_campaign_takes_its_template_metadata_with_it():
    """a stale template would otherwise decide wa_template_active for a
    campaign it does not belong to."""
    buffer = absorb([], draft_entry("whatsapp a", "aaa111"))
    buffer = absorb(buffer, template_entry("t" * 24, status="PAUSED"))
    assert len(buffer) == 2

    buffer = absorb(buffer, draft_entry("whatsapp b", "bbb222"))
    assert [campaign_of(e["url"]) for e in buffer] == ["bbb222"]
    assert not any("/template_meta/" in e["url"] for e in buffer)


def test_refetching_the_same_campaign_replaces_it_and_keeps_its_template():
    """clicking between steps of one campaign re-fetches its draft. that must
    not evict anything, and must not accumulate duplicates."""
    buffer = absorb([], draft_entry("campaign a", "aaa111", body="first"))
    buffer = absorb(buffer, template_entry("t" * 24))
    buffer = absorb(buffer, draft_entry("campaign a", "aaa111", body="edited"))

    assert len(buffer) == 2
    assert sum("/draft/campaigns/get/" in e["url"] for e in buffer) == 1
    assert any("/template_meta/" in e["url"] for e in buffer)
    # newest wins, so the check sees the edit
    extracted = extract_campaign(parse_har(to_har(buffer)), "moengage")
    assert extracted["fields"]["body"] == "edited"


def test_the_buffer_is_still_capped():
    buffer = []
    for i in range(80):
        buffer = absorb(buffer, template_entry("%024d" % i))
    assert len(buffer) == _limit()


def test_an_evicting_capture_still_produces_a_normal_verdict():
    """eviction must leave a buffer the engine is happy with, not a stub."""
    buffer = absorb([], draft_entry("campaign a", "aaa111"))
    buffer = absorb(buffer, draft_entry("campaign b", "bbb222",
                                        body="hi {{first_name}}"))
    extracted = extract_campaign(parse_har(to_har(buffer)), "moengage")
    verdict = run_checks(extracted, network=False)
    assert verdict["verdict"] == "blocked_findings"
    assert any(f["rule_id"] == "unresolved_tokens" for f in verdict["findings"])
    assert extracted["fields"]["campaign_name"] == "campaign b"


# ------------------------------------------------------------- the hard lines

def test_automatic_capture_is_off_until_a_human_turns_it_on():
    assert "const PLANB_AUTOCAPTURE_DEFAULT = false;" in SHARED, (
        "automatic capture must default to off: it is the consent rule"
    )


def test_the_worker_only_ever_arms_what_the_user_asked_for():
    worker = (EXT / "background.js").read_text(encoding="utf-8")
    assert "autocaptureOn()" in worker, "the worker must consult the stored opt-in"
    assert "unregisterContentScripts" not in worker, (
        "the service worker may re-arm on the stored opt-in, but must never "
        "disarm behind the panel's back"
    )


@pytest.mark.parametrize("source", sorted(p.name for p in EXT.glob("*.js")))
def test_no_polling_anywhere_in_the_extension(source):
    """no background polling of dashboards, from CLAUDE.md, as a test."""
    text = (EXT / source).read_text(encoding="utf-8")
    for banned in ("setInterval", "chrome.alarms"):
        assert banned not in text, source + " polls with " + banned


def test_the_tap_still_never_issues_a_request():
    tap = (EXT / "tap.js").read_text(encoding="utf-8")
    assert "new XMLHttpRequest" not in tap
    assert ".send(" not in tap
    assert "origFetch.apply" in tap, "the tap observes by wrapping, never by calling"


def test_the_tap_is_only_ever_injected_into_moengage_tabs():
    """arming covers tabs that are already open, and the tab query's url filter
    is documented as ignored when permissions do not back it. we also hold
    localhost permission for the plan B site itself, so the host test in
    panel.js is what actually keeps the observer where it belongs."""
    panel = (EXT / "panel.js").read_text(encoding="utf-8")
    found = re.search(r"const MOENGAGE_TAB = /(.+)/i;", panel)
    assert found, "panel.js must test the host before injecting"
    host = re.compile(found.group(1).replace(r"\/", "/"), re.I)

    for allowed in ("https://dashboard-01.moengage.com/v4/campaigns",
                    "https://moengage.com/x", "https://app.moengage.com"):
        assert host.match(allowed), allowed
    for refused in ("http://localhost:8321/history",
                    "http://127.0.0.1:8321/audit-report",
                    "https://evil-moengage.com.attacker.io/x",
                    "https://notmoengage.com/x", ""):
        assert not host.match(refused), refused


def test_the_manifest_asks_for_nothing_new():
    manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    assert sorted(manifest["permissions"]) == ["scripting", "sidePanel", "storage"]
    assert sorted(manifest["host_permissions"]) == [
        "*://*.moengage.com/*", "http://127.0.0.1/*", "http://localhost/*",
    ]
    blob = json.dumps(manifest)
    for banned in ("webRequest", "declarativeNetRequest", "debugger", "<all_urls>"):
        assert banned not in blob, "manifest gained " + banned


# ----------------------------------------------------- the mirror, cross-checked

NODE_HARNESS = """
const fs = require("fs"), vm = require("vm");
const ctx = { self: {} };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), ctx);
const cases = JSON.parse(process.argv[3]);
const out = cases.map((entries) => {
  let buffer = [];
  for (const e of entries) buffer = ctx.self.planbAbsorb(buffer, e, ctx.self.PLANB_BUFFER_LIMIT);
  return buffer.map((e) => e.url);
});
console.log(JSON.stringify(out));
"""


def test_the_python_mirror_agrees_with_the_real_javascript():
    """the mirror above is only worth something if it still matches shared.js.

    this runs the actual planbAbsorb under node over the same sequences and
    compares. node is not a project dependency and CI does not install it, so
    this skips when it is absent - it is a sharper knife for anyone who has it,
    never a new requirement.
    """
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed; the python mirror stands on its own here")

    sequences = [
        [draft_entry("a", "aaa111"), draft_entry("b", "bbb222")],
        [draft_entry("a", "aaa111"), template_entry("t" * 24), draft_entry("b", "bbb222")],
        [draft_entry("a", "aaa111"), template_entry("t" * 24), draft_entry("a", "aaa111")],
        [template_entry("%024d" % i) for i in range(60)],
        [draft_entry("a", "aaa111?step=2"), draft_entry("a", "aaa111")],
    ]
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "harness.js"
        harness.write_text(NODE_HARNESS, encoding="utf-8")
        result = subprocess.run(
            [node, str(harness), str(EXT / "shared.js"), json.dumps(sequences)],
            capture_output=True, text=True, timeout=60,
        )
    assert result.returncode == 0, result.stderr
    from_js = json.loads(result.stdout)

    from_py = []
    for entries in sequences:
        buffer = []
        for entry in entries:
            buffer = absorb(buffer, entry)
        from_py.append([e["url"] for e in buffer])

    assert from_js == from_py, (
        "extension/shared.js and the python mirror in this file disagree"
    )


def test_panel_and_worker_share_one_copy_of_the_rules():
    """the buffer rule only holds if both sides load it from the same file."""
    worker = (EXT / "background.js").read_text(encoding="utf-8")
    assert 'importScripts("shared.js")' in worker
    assert 'src="shared.js"' in (EXT / "panel.html").read_text(encoding="utf-8")
    assert "function planbAbsorb" not in worker, "the worker kept a private copy"
    assert "function planbAbsorb" not in (EXT / "panel.js").read_text(encoding="utf-8")
