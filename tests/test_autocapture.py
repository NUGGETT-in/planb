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


def _reload_step() -> int:
    found = re.search(r"const PLANB_RELOAD_ON_STEP = (\d+);", SHARED)
    assert found, "shared.js must define PLANB_RELOAD_ON_STEP"
    return int(found.group(1))


def _noise_pattern() -> re.Pattern:
    found = re.search(r"const PLANB_NAV_NOISE = /(.+)/g;", SHARED)
    assert found, "shared.js must define PLANB_NAV_NOISE as a regex literal"
    return re.compile(found.group(1).replace(r"\/", "/"))


def nav_key(href):
    """python mirror of planbNavKey."""
    text = re.sub(r"(?i)^https?://[^/]*", "", str(href))
    text = _noise_pattern().sub(r"\1", text)
    text = re.sub(r"[?&]+(?=[?#]|$)", "", text)
    return re.sub(r"/(?=[?#]|$)", "", text, count=1) or "/"


def reload_decision(state, href, on, campaign=""):
    """python mirror of planbReloadDecision. the worker holds no logic of its
    own, so mirroring this one function covers the whole feature."""
    key = nav_key(href)
    trail = list(state.get("trail") or [])
    if key not in trail:
        trail.append(key)
    latch = campaign or "unknown"
    out = {"trail": trail, "step": len(trail), "reload": False,
           "reloadedFor": state.get("reloadedFor") or ""}
    if not on or len(trail) < _reload_step():
        return out
    if state.get("reloadedFor") == latch:
        return out
    out["reload"] = True
    out["reloadedFor"] = latch
    return out


def walk(pages, on=True, campaign="", state=None):
    """click through a wizard. -> (state after, the pages that reloaded)."""
    state = dict(state or {})
    reloads = []
    for page in pages:
        state = reload_decision(state, page, on, campaign)
        if state["reload"]:
            reloads.append(page)
    return state, reloads


WIZARD = DASHBOARD + "/v4/campaigns/push/create/aaa111"
STEPS = [WIZARD + "#/setup", WIZARD + "#/content", WIZARD + "#/schedule"]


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


# ------------------------------------------------------- the automatic reload

def test_the_reload_waits_for_the_third_page():
    """the first two pages are the marketer filling the campaign in. reloading
    on either would throw away the work the reload exists to capture."""
    _, reloads = walk(STEPS[:2])
    assert reloads == []

    _, reloads = walk(STEPS)
    assert reloads == [STEPS[2]]


def test_nothing_reloads_until_a_human_turns_it_on():
    _, reloads = walk(STEPS + [WIZARD + "#/review"], on=False)
    assert reloads == [], "the opt-in is the whole consent story for this feature"


def test_one_reload_per_campaign_however_far_they_wander():
    """the latch. a marketer who keeps clicking must not keep being reloaded."""
    state, reloads = walk(STEPS, campaign="aaa111")
    assert len(reloads) == 1
    _, more = walk([WIZARD + "#/review", WIZARD + "#/goals", WIZARD + "#/preview"],
                   campaign="aaa111", state=state)
    assert more == [], "the campaign was already reloaded once"


def test_the_reload_cannot_reload_itself():
    """the loop that would matter most. a reload starts a fresh document, the
    tap reports the page it landed on, and the count starts again at one - so
    the very next report cannot be step three.
    """
    state, reloads = walk(STEPS, campaign="aaa111")
    assert reloads == [STEPS[2]]

    # what the worker does on planb_ready: the trail is the loaded page alone
    after = {"trail": [nav_key(STEPS[2])], "reloadedFor": state["reloadedFor"]}
    landed = reload_decision(after, STEPS[2], True, "aaa111")
    assert landed["step"] == 1 and not landed["reload"]


def test_going_back_a_page_is_not_a_new_page():
    """steps are the pages of the wizard, not the number of clicks. bouncing
    between two of them must never reach three."""
    _, reloads = walk([STEPS[0], STEPS[1], STEPS[0], STEPS[1], STEPS[0]])
    assert reloads == []


def test_a_cache_buster_is_not_a_page():
    """a url that differs only by a cache buster is the same page. counting
    those as steps would reload a marketer's screen at random."""
    same = [WIZARD + "#/setup", WIZARD + "?_=1699999#/setup", WIZARD + "?t=2#/setup"]
    assert len({nav_key(u) for u in same}) == 1
    _, reloads = walk(same)
    assert reloads == []


def test_the_reload_is_decided_per_campaign_not_per_tab():
    """campaign B gets its own single reload, and A's latch does not spend it."""
    state, reloads = walk(STEPS, campaign="aaa111")
    assert len(reloads) == 1
    other = "/v4/campaigns/push/create/bbb222"
    fresh = {"trail": [], "reloadedFor": state["reloadedFor"]}
    _, theirs = walk([DASHBOARD + other + "#/setup", DASHBOARD + other + "#/content",
                      DASHBOARD + other + "#/schedule"],
                     campaign="bbb222", state=fresh)
    assert len(theirs) == 1


def test_a_new_campaign_starts_its_step_count_from_scratch():
    """without this the marketer arrives at campaign B already on step three,
    and is reloaded on the audience page before they have chosen one."""
    worker = (EXT / "background.js").read_text(encoding="utf-8")
    assert "was !== now" in worker and "trail: []" in worker, (
        "background.js must empty the trail when the buffer changes campaign"
    )


def test_automatic_reload_is_off_until_a_human_turns_it_on():
    assert "const PLANB_AUTORELOAD_DEFAULT = false;" in SHARED, (
        "the reload moves the marketer's own page: it must default to off, and "
        "turning capture on must never imply it"
    )
    panel = (EXT / "panel.js").read_text(encoding="utf-8")
    assert 'el("autoreload")' in panel, "the panel must own a separate switch"
    worker = (EXT / "background.js").read_text(encoding="utf-8")
    assert "autoreloadOn()" in worker, "the worker must consult the stored opt-in"


def test_the_tap_reports_where_the_page_is_and_never_moves_it():
    """observing navigation must stay observation. the reload is chrome's, asked
    for by the worker on a standing opt-in; the page's own world never does it."""
    tap = (EXT / "tap.js").read_text(encoding="utf-8")
    assert "post({ nav:" in tap, "the tap must report navigation"
    for banned in (r"location\.assign", r"location\.replace", r"location\.reload",
                   r"window\.open", r"history\.pushState\(", r"history\.go\(",
                   r"history\.back\(",
                   # assignment, not the comparison the reporter makes
                   r"location(\.href)?\s*=(?!=)"):
        assert not re.search(banned, tap), "the tap navigates with " + banned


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
    shared.js is what actually keeps the observer where it belongs - and, since
    the reload landed, what keeps the reload there too."""
    found = re.search(r"const MOENGAGE_TAB = /(.+)/i;", SHARED)
    assert found, "shared.js must define the host test"
    host = re.compile(found.group(1).replace(r"\/", "/"), re.I)

    for user in ("panel.js", "background.js"):
        text = (EXT / user).read_text(encoding="utf-8")
        assert "MOENGAGE_TAB.test(" in text, user + " must apply the host test"
        assert "const MOENGAGE_TAB" not in text, user + " kept a private copy"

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


NAV_HARNESS = """
const fs = require("fs"), vm = require("vm");
const ctx = { self: {} };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), ctx);
const cases = JSON.parse(process.argv[3]);
const out = cases.map(({ pages, on, campaign }) => {
  let state = {}, reloads = [];
  for (const page of pages) {
    state = ctx.self.planbReloadDecision(state, page, on, campaign);
    if (state.reload) reloads.push(page);
  }
  return [state.trail, state.step, reloads];
});
console.log(JSON.stringify(out));
"""


def test_the_reload_mirror_agrees_with_the_real_javascript():
    """same deal as the buffer mirror: worth something only while it matches."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed; the python mirror stands on its own here")

    cases = [
        {"pages": STEPS, "on": True, "campaign": "aaa111"},
        {"pages": STEPS, "on": False, "campaign": "aaa111"},
        {"pages": STEPS[:2], "on": True, "campaign": ""},
        {"pages": [STEPS[0], STEPS[1], STEPS[0], STEPS[1]], "on": True, "campaign": "a"},
        {"pages": [WIZARD + "#/setup", WIZARD + "?_=1#/setup", WIZARD + "?t=9#/setup"],
         "on": True, "campaign": "a"},
        {"pages": STEPS + [WIZARD + "#/review", WIZARD + "#/goals"],
         "on": True, "campaign": "aaa111"},
        {"pages": [DASHBOARD, DASHBOARD + "/", DASHBOARD + "/?cb=4"],
         "on": True, "campaign": ""},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "nav.js"
        harness.write_text(NAV_HARNESS, encoding="utf-8")
        result = subprocess.run(
            [node, str(harness), str(EXT / "shared.js"), json.dumps(cases)],
            capture_output=True, text=True, timeout=60,
        )
    assert result.returncode == 0, result.stderr

    from_py = []
    for case in cases:
        state, reloads = walk(case["pages"], case["on"], case["campaign"])
        from_py.append([state["trail"], state["step"], reloads])

    assert json.loads(result.stdout) == from_py, (
        "the reload rule in extension/shared.js and the python mirror disagree"
    )


# the mirrors above prove the rule. this proves the wiring around it: that the
# worker reads the stored opt-in, empties the trail on a fresh document, keeps
# the latch across the reload it caused, and does not let a seen ping clobber a
# step. a stubbed chrome, and the real background.js.
WORKER_HARNESS = """
const fs = require("fs"), vm = require("vm");
const session = {}, local = {}, reloads = [], listeners = {};
const chrome = {
  sidePanel: { setPanelBehavior() {} },
  runtime: { onStartup: { addListener() {} }, onInstalled: { addListener() {} },
             onMessage: { addListener: (fn) => (listeners.msg = fn) } },
  scripting: { getRegisteredContentScripts: async () => [],
               registerContentScripts: async () => {} },
  action: { setBadgeBackgroundColor() {}, setBadgeText() {} },
  tabs: { reload: (id) => reloads.push(id) },
  storage: {
    // real storage serialises, so a reader gets a copy and two writers can lose
    // each other's work. sharing one object here would hide exactly the race the
    // worker's queue exists to prevent, so the stub copies too.
    session: { get: async (k) => (k in session ? JSON.parse(JSON.stringify({ [k]: session[k] })) : {}),
               set: async (o) => Object.assign(session, JSON.parse(JSON.stringify(o))),
               onChanged: { addListener() {} } },
    local: { get: async (k) => (k in local ? { [k]: local[k] } : {}) },
  },
};
const dir = process.argv[2];
const ctx = { self: {}, chrome, console,
  importScripts: (f) => vm.runInContext(fs.readFileSync(dir + "/" + f, "utf8"), ctx) };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(dir + "/background.js", "utf8"), ctx);

const script = JSON.parse(process.argv[3]);
const settle = () => new Promise((r) => setTimeout(r, 20));
(async () => {
  const out = [];
  for (const step of script) {
    if (step.autoreload !== undefined) local.autoreload = step.autoreload;
    for (const msg of step.send || []) {
      listeners.msg(msg, { tab: { id: 7, url: msg.from || step.from } });
    }
    await settle();
    const meta = session.meta_7 || {};
    out.push({ label: step.label, reloads: reloads.length, step: meta.step || 0,
               seen: meta.seen || 0, latch: meta.reloadedFor || "" });
  }
  console.log(JSON.stringify(out));
})();
"""

MOENGAGE = "https://dashboard-01.moengage.com"
WIZARD_PAGE = MOENGAGE + "/v4/campaigns/push/create/"


def _nav(page, campaign="aaa111"):
    return {"type": "planb_nav", "href": WIZARD_PAGE + campaign + page}


def _loaded(page, campaign="aaa111"):
    return {"type": "planb_ready", "href": WIZARD_PAGE + campaign + page}


def _drafted(campaign):
    return {"type": "planb_captured", "body": "{}",
            "url": MOENGAGE + "/draft/campaigns/get/" + campaign}


def test_the_worker_reloads_once_on_the_third_page_and_not_otherwise():
    """the whole feature, driven through the real service worker."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed; the rule itself is mirrored above")

    here = WIZARD_PAGE + "aaa111"
    script = [
        # first, with the switch already on and nothing captured, so no latch is
        # standing that could refuse the reload for some other reason
        {"label": "messages from elsewhere", "autoreload": True,
         "from": "http://localhost:8321/history",
         "send": [{"type": "planb_ready", "href": "http://localhost:8321/history"},
                  {"type": "planb_nav", "href": "http://localhost:8321/a"},
                  {"type": "planb_nav", "href": "http://localhost:8321/b"},
                  {"type": "planb_nav", "href": "http://localhost:8321/c"}]},
        {"label": "switch off, three pages", "autoreload": False, "from": here,
         "send": [_loaded("#/setup"), _drafted("aaa111"),
                  _nav("#/content"), _nav("#/schedule")]},
        {"label": "switched on, two pages", "autoreload": True, "from": here,
         "send": [_loaded("#/setup"), _drafted("aaa111"),
                  {"type": "planb_seen"}, _nav("#/content"),
                  {"type": "planb_seen"}, _nav("?_=99#/content")]},
        {"label": "the third page", "from": here, "send": [_nav("#/schedule")]},
        {"label": "the reload lands", "from": here,
         "send": [_loaded("#/schedule"), _drafted("aaa111")]},
        {"label": "they keep clicking", "from": here,
         "send": [_nav("#/goals"), _nav("#/preview"), _nav("#/review")]},
        {"label": "a different campaign", "from": here, "send": [_drafted("bbb222")]},
        {"label": "two pages of it", "from": here,
         "send": [_nav("#/setup", "bbb222"), _nav("#/content", "bbb222")]},
        {"label": "its third page", "from": here, "send": [_nav("#/schedule", "bbb222")]},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "worker.js"
        harness.write_text(WORKER_HARNESS, encoding="utf-8")
        result = subprocess.run([node, str(harness), str(EXT), json.dumps(script)],
                                capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    got = {row["label"]: row for row in json.loads(result.stdout)}

    assert got["switch off, three pages"]["reloads"] == 0, (
        "the opt-in is the whole consent story: three pages with it off is nothing"
    )
    assert got["switched on, two pages"]["reloads"] == 0
    assert got["switched on, two pages"]["step"] == 2, "a cache buster is not a page"
    assert got["the third page"]["reloads"] == 1
    assert got["the third page"]["latch"] == "aaa111"
    assert got["the third page"]["seen"] == 2, (
        "a seen ping and a step are separate writes to one record. without a "
        "queue the later one wins with a stale copy and a count is lost"
    )
    assert got["the reload lands"]["step"] == 1, (
        "the first loop guard: a reload starts the count again"
    )
    assert got["they keep clicking"]["reloads"] == 1, (
        "the second loop guard: one reload per campaign, however far they go"
    )
    assert got["a different campaign"]["step"] == 0, (
        "campaign B must not inherit campaign A's position in the wizard"
    )
    assert got["two pages of it"]["reloads"] == 1
    assert got["its third page"]["reloads"] == 2, "campaign B gets its own one"
    assert got["messages from elsewhere"]["reloads"] == 0, (
        "the host test: three pages deep on localhost, with the switch on and "
        "nothing else standing in the way, still moves nothing"
    )


def test_panel_and_worker_share_one_copy_of_the_rules():
    """the buffer rule only holds if both sides load it from the same file."""
    worker = (EXT / "background.js").read_text(encoding="utf-8")
    assert 'importScripts("shared.js")' in worker
    assert 'src="shared.js"' in (EXT / "panel.html").read_text(encoding="utf-8")
    assert "function planbAbsorb" not in worker, "the worker kept a private copy"
    assert "function planbAbsorb" not in (EXT / "panel.js").read_text(encoding="utf-8")
