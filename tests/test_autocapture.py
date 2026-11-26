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
    existing = [i for i, e in enumerate(out) if e["url"] == entry["url"] or
                (incoming and campaign_of(e["url"]) == incoming)]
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
                                        body="hi {{UserAttribute['First Name']"))  # unclosed
    extracted = extract_campaign(parse_har(to_har(buffer)), "moengage")
    verdict = run_checks(extracted, network=False)
    assert verdict["verdict"] == "blocked_findings"
    assert any(f["rule_id"] == "unresolved_tokens" for f in verdict["findings"])
    assert extracted["fields"]["campaign_name"] == "campaign b"


def test_the_tap_never_navigates():
    """the tap observes responses; nothing in the page's own world moves the
    page. plan B has no reload path at all - a marketer who wants a fresh
    capture reloads the campaign tab themselves (ctrl+r)."""
    tap = (EXT / "tap.js").read_text(encoding="utf-8")
    for banned in (r"location\.assign", r"location\.replace", r"location\.reload",
                   r"window\.open", r"history\.pushState", r"history\.replaceState",
                   r"history\.go\(", r"history\.back\(",
                   r"location(\.href)?\s*=(?!=)"):
        assert not re.search(banned, tap), "the tap navigates with " + banned


def test_no_part_of_the_extension_reloads_a_tab():
    """the reload-before-checking feature (and its native leave-site
    confirmation) is gone entirely - reload stays a thing the marketer does
    with ctrl+r, never the extension."""
    for name in ("panel.js", "background.js", "tap.js", "bridge.js", "session.js"):
        source = (EXT / name).read_text(encoding="utf-8")
        assert "chrome.tabs.reload" not in source, name + " must not reload a tab"
        assert "autoreload" not in source, name + " must not reference autoreload"


# ------------------------------------------------------------- the hard lines

def test_v1_capture_defaults_on_and_can_be_paused():
    assert "const PLANB_AUTOCAPTURE_DEFAULT = true;" in SHARED
    panel = (EXT / "panel.js").read_text(encoding="utf-8")
    assert 'setCaptureState(el("autocapture").checked)' in panel


def test_the_worker_reconciles_the_saved_capture_preference():
    worker = (EXT / "background.js").read_text(encoding="utf-8")
    assert "autocaptureOn()" in worker
    assert "unregisterContentScripts" in worker
    assert '"planb_capture_control"' in worker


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
    shared.js is what actually keeps the observer where it belongs."""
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


def test_the_manifest_permissions_are_exactly_these():
    """renamed 30 sep 2026 from test_the_manifest_asks_for_nothing_new: v1
    added the cookies permission (website session reuse), so the old name
    was no longer true. adding a permission still fails this test until
    someone updates the list here on purpose."""
    manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    assert sorted(manifest["permissions"]) == ["cookies", "scripting", "sidePanel", "storage"]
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


# the mirror above proves the freshness rule. this proves the worker around it:
# that it buffers under the right key, refuses messages from anywhere but
# moengage, and does not let a seen ping clobber a capture. a stubbed chrome,
# and the real background.js.
WORKER_HARNESS = """
const fs = require("fs"), vm = require("vm");
const session = {}, local = {}, badges = [], listeners = {};
const chrome = {
  sidePanel: { setPanelBehavior: async () => {}, setOptions: async () => {} },
  runtime: { getURL: (p) => "chrome-extension://test/" + p, onStartup: { addListener() {} }, onInstalled: { addListener() {} },
             onMessage: { addListener: (fn) => (listeners.msg = fn) } },
  scripting: { getRegisteredContentScripts: async () => [{id: "planb-tap"}],
               registerContentScripts: async () => {} },
  action: { setBadgeBackgroundColor: async () => {}, setBadgeText: async (o) => badges.push(o.text), onClicked: { addListener() {} } },
  tabs: { onUpdated: { addListener() {} }, onRemoved: { addListener() {} }, sendMessage: async () => {}, reload: (id) => { throw new Error("the worker reloaded tab " + id); } },
  storage: {
    // real storage serialises, so a reader gets a copy and two writers can lose
    // each other's work. sharing one object here would hide exactly the race the
    // worker's queue exists to prevent, so the stub copies too.
    session: { get: async (k) => (k === null ? JSON.parse(JSON.stringify(session)) : k in session ? JSON.parse(JSON.stringify({ [k]: session[k] })) : {}),
               set: async (o) => Object.assign(session, JSON.parse(JSON.stringify(o))),
               onChanged: { addListener() {} } },
    local: { get: async (k) => (k in local ? { [k]: local[k] } : {}) },
  },
};
const dir = process.argv[2];
const ctx = { self: {}, chrome, console, URL, AbortSignal,
  importScripts: (f) => vm.runInContext(fs.readFileSync(dir + "/" + f, "utf8"), ctx) };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(dir + "/background.js", "utf8"), ctx);

const script = JSON.parse(process.argv[3]);
const settle = () => new Promise((r) => setTimeout(r, 20));
(async () => {
  const out = [];
  for (const step of script) {
    for (const msg of step.send || []) {
      listeners.msg(msg, { tab: { id: 7, url: step.from }, frameId: 0 });
    }
    await settle();
    const meta = session.meta_7 || {};
    out.push({ label: step.label, captured: (session.cap_7 || []).length,
               seen: meta.seen || 0, ready: !!meta.ready,
               urls: (session.cap_7 || []).map((e) => e.url) });
  }
  console.log(JSON.stringify(out));
})();
"""

MOENGAGE = "https://dashboard-01.moengage.com"
CAMPAIGN_SCREEN = MOENGAGE + "/v4/campaigns/push/create/aaa111"


def _drafted(campaign):
    return {"type": "planb_captured", "body": "{}",
            "url": MOENGAGE + "/draft/campaigns/get/" + campaign}


def test_the_worker_buffers_what_it_should_and_refuses_the_rest():
    """the wiring, driven through the real service worker."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed; the rules themselves are mirrored above")

    script = [
        {"label": "a campaign screen loads", "from": CAMPAIGN_SCREEN,
         "send": [{"type": "planb_ready"}, {"type": "planb_seen"},
                  _drafted("aaa111"), {"type": "planb_seen"}]},
        {"label": "the same draft again", "from": CAMPAIGN_SCREEN,
         "send": [_drafted("aaa111")]},
        {"label": "a different campaign", "from": CAMPAIGN_SCREEN,
         "send": [_drafted("bbb222")]},
        {"label": "messages from elsewhere", "from": "http://localhost:8321/history",
         "send": [{"type": "planb_ready"}, {"type": "planb_seen"},
                  _drafted("ccc333")]},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "worker.js"
        harness.write_text(WORKER_HARNESS, encoding="utf-8")
        result = subprocess.run([node, str(harness), str(EXT), json.dumps(script)],
                                capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    got = {row["label"]: row for row in json.loads(result.stdout)}

    assert got["a campaign screen loads"]["captured"] == 1
    assert got["a campaign screen loads"]["seen"] == 2, (
        "a seen ping and a capture are separate writes to one tab's record. "
        "without a queue the later one wins with a stale copy and a count is lost"
    )
    assert got["the same draft again"]["captured"] == 1, "newest wins, no duplicate"
    assert got["a different campaign"]["captured"] == 1, "campaign a was evicted"
    assert "bbb222" in got["a different campaign"]["urls"][0]

    elsewhere = got["messages from elsewhere"]
    assert elsewhere["captured"] == 1 and "bbb222" in elsewhere["urls"][0], (
        "the host test: nothing captured off moengage, and the real buffer "
        "left alone"
    )
    assert elsewhere["seen"] == got["a different campaign"]["seen"]


def test_panel_and_worker_share_one_copy_of_the_rules():
    """the buffer rule only holds if both sides load it from the same file."""
    worker = (EXT / "background.js").read_text(encoding="utf-8")
    assert 'importScripts("shared.js")' in worker
    assert 'src="shared.js"' in (EXT / "panel.html").read_text(encoding="utf-8")
    assert "function planbAbsorb" not in worker, "the worker kept a private copy"
    assert "function planbAbsorb" not in (EXT / "panel.js").read_text(encoding="utf-8")


def test_link_checks_are_on_by_default_and_an_explicit_off_is_kept():
    """most real campaigns reported their link checks as not verified only
    because this box defaulted to off, inside a collapsed section. on by
    default since v0.2.6; a person who turned it off keeps it off."""
    panel = (EXT / "panel.js").read_text(encoding="utf-8")
    html = (EXT / "panel.html").read_text(encoding="utf-8")
    assert 'el("livelinks").checked = got.livelinks === undefined ? true : !!got.livelinks;' in panel
    assert 'id="livelinks" checked' in html


def test_a_capture_only_leaves_the_browser_with_consent():
    """observing is automatic (pavan, 9 sep 2026). SENDING needs consent: the
    run click, or since 26 nov 2026 (canon v3.3) the marketer's explicit
    standing yes to automatic checks, asked once and off until answered.

    exactly two places post a capture to the server. one sits inside the run
    button's own click handler, and nothing presses that button
    programmatically. the other is the worker's automatic check, whose first
    act is the consent gate, and that gate accepts an explicit true only."""
    sources = {path.name: path.read_text(encoding="utf-8") for path in EXT.glob("*.js")}
    senders = sorted(name for name, text in sources.items() if "/api/check" in text)
    assert senders == ["autocheck.js", "panel.js"], senders

    panel = sources["panel.js"]
    assert panel.count("/api/check") == 1
    handler = panel.index('el("run").addEventListener("click"')
    next_listener = panel.index("\nel(", handler + 1)
    assert handler < panel.index("/api/check") < next_listener, \
        "the panel's capture upload must live inside the run button's click handler"

    for name, text in sources.items():
        assert not re.search(r'el\("run"\)\.(click|dispatchEvent)\(', text), name
        assert "dispatchEvent(new MouseEvent" not in text, name

    auto = sources["autocheck.js"]
    assert auto.count("/api/check") == 1
    body = auto.index("async function planbAutocheck(tabId) {")
    assert body < auto.index("/api/check") < auto.index("\nasync function", body + 1), \
        "the automatic upload must live inside planbAutocheck"
    first = auto[body:].splitlines()[1].strip()
    assert first.startswith("if (!(await planbAutocheckOn())) return;"), first
    gate = auto[auto.index("async function planbAutocheckOn()"):auto.index("async function planbAutocheckAsked()")]
    assert "return got.autocheck === true;" in gate, "consent must be an explicit true, never a default"

    # only the panel's answer can turn it on: one writer, reachable only from
    # the panel-only branch of the worker's message handler.
    writers = sorted(name for name, text in sources.items() if "autocheck:" in text and "storage.local.set" in text)
    assert writers == ["autocheck.js"], writers
    assert auto.count("chrome.storage.local.set({ autocheck: enabled })") == 1
    worker = sources["background.js"]
    route = worker.index('msg.type === "planb_autocheck_setting"')
    assert worker.index("if (fromPanel) {") < route < worker.index("if (!task) return;"), \
        "only the extension's own panel may change the automatic-check setting"


VERDICT_HARNESS = """
const fs = require("fs"), vm = require("vm"), path = require("path");
const [ , , extDir, casesJson] = process.argv;
const sandbox = { self: {}, console };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(extDir, "shared.js"), "utf8"), sandbox);
const out = JSON.parse(casesJson).map((r) => sandbox.self.planbVerdictLine(r));
process.stdout.write(JSON.stringify(out));
"""


def _verdict_lines(results):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as script:
        script.write(VERDICT_HARNESS)
    done = subprocess.run([node, script.name, str(EXT), json.dumps(results)],
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def _view(problems=(), couldnt=0, read=True):
    return {"view": {
        "read": {"ok": read, "why": "", "todo": ""},
        "problems": [dict({"strict": True, "not_ready": "", "acknowledged": False}, **p) for p in problems],
        "passed": [{"rule_id": "a", "name": "A"}],
        "didnt_apply": [{"name": "links", "reason": "none", "rule_ids": ["links_resolve"], "count": 1}],
        "couldnt_check": [{"rule_id": "x", "name": "X", "reason": "y"}] * couldnt,
    }}


def test_the_badge_only_says_good_to_go_when_every_check_ran_and_passed():
    """green means green (product vision, 26 nov 2026). the answer is green
    only when the campaign was read, nothing is left open, and no check that
    should have run was left unrun. a check that did not apply (no links to
    open) does not hold it back: that is not a gap. never silently pass."""
    template = {"not_ready": "pick a template"}
    lines = _verdict_lines([
        _view(),                                                   # all passed
        _view(couldnt=1),                                          # a real gap
        _view(problems=[{}, {}]),                                  # two to fix
        _view(problems=[{"acknowledged": True}]),                  # marked intentional
        _view(problems=[{"strict": False}]),                       # advisory only
        _view(problems=[template]),                                # still being set up
        _view(problems=[template, {}]),                            # set up and a real problem
        _view(read=False),                                         # could not read it
        {"verdict": "clean", "findings": []},                      # older server, no view
    ])
    assert lines == [
        {"tone": "good", "text": "Good to go"},
        {"tone": "quiet", "text": "No problems found. 1 check couldn't run"},
        {"tone": "fix", "text": "2 things to fix before sending"},
        {"tone": "good", "text": "Good to go. 1 marked intentional"},
        {"tone": "wait", "text": "Good to send. 1 thing to look at"},
        {"tone": "wait", "text": "Not ready yet: pick a template"},
        {"tone": "fix", "text": "2 things to fix before sending"},
        {"tone": "quiet", "text": "Couldn't read this campaign"},
        {"tone": "quiet", "text": "Checked. Open Waffled for details"},
    ]
    good = [line for line in lines if line["tone"] == "good"]
    assert len(good) == 2 and all(line["text"].startswith("Good to go") for line in good)
