"""what the panel puts on screen, driven through the real extension/panel.js.

two failures brought this file into being, and they were the same failure twice.

a campaign with nothing wrong renders an empty checklist, and an empty
checklist drawn in silence is indistinguishable from a checklist that failed to
draw - which is how a working panel got reported as a broken one.

and the six brief checks, with no sheet attached, all report could_not_verify
for one identical reason. six copies of one sentence in a strip 320px wide is
not six times the information; it is the rest of the panel pushed off screen.

so: nothing that could not run may be dropped, and nothing that is empty may be
silent about being empty. both are checked here against the real javascript.
"""

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

EXT = Path(__file__).resolve().parent.parent / "extension"
PANEL = (EXT / "panel.js").read_text(encoding="utf-8")

# the smallest document that lets panel.js load and lets these two functions
# run: they build their output with createElement and textContent, so nothing
# here needs to parse html. the finding cards do use innerHTML, which is why
# they are covered by the source guard at the bottom rather than by this
# harness.
HARNESS = """
const fs = require("fs"), vm = require("vm"), path = require("path");
const [ , , extDir, callJson] = process.argv;

class Node {
  constructor(tag) {
    this.tag = tag; this.className = ""; this.textContent = ""; this.title = "";
    this.hidden = false; this.disabled = false; this.checked = false;
    this.value = ""; this.dataset = {}; this.children = []; this._html = "";
    this.classList = { add() {}, remove() {}, toggle() {}, contains: () => false };
  }
  set innerHTML(v) { this._html = v; if (v === "") this.children = []; }
  get innerHTML() { return this._html; }
  appendChild(child) { this.children.push(child); return child; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  addEventListener() {}
}

const byId = {};
const document = {
  getElementById: (id) => (byId[id] = byId[id] || new Node("div")),
  createElement: (tag) => new Node(tag),
};

const chrome = {
  cookies: { onChanged: { addListener() {} } },
  tabs: { query: async () => [], onActivated: { addListener() {} }, create() {}, reload() {} },
  scripting: { getRegisteredContentScripts: async () => [], registerContentScripts: async () => {},
               unregisterContentScripts: async () => {}, executeScript: async () => {} },
  storage: { local: { get: async () => ({}), set: async () => {}, onChanged: { addListener() {} } },
             session: { get: async () => ({}), remove: async () => {},
                        onChanged: { addListener() {}, removeListener() {} } } },
};

const logged = [];
const shim = { groupCollapsed: (...a) => logged.push(a.join(" ")), groupEnd() {},
               log: (...a) => logged.push(a.map(String).join(" ")),
               table: (rows) => logged.push("table:" + JSON.stringify(rows)) };

const fetchStub = async () => ({ ok: false, status: 0, json: async () => ({}) });
const context = vm.createContext({ document, chrome, console: shim, self: {},
                                   setTimeout, clearTimeout, JSON, Promise, URLSearchParams, window: { location: { search: "" } },
                                   fetch: fetchStub, Headers: class {} });
// the real load order from panel.html: shared.js's definitions, then auth.js's
// session helpers (panel.js's bottom IIFE calls bootAuth(), which calls them),
// then panel.js itself.
for (const file of ["shared.js", "auth.js", "panel.js"]) {
  vm.runInContext(fs.readFileSync(path.join(extDir, file), "utf8"), context);
}

const call = JSON.parse(callJson);
const out = { lines: [], outstanding: null, logged: [] };
if (call.not_verified) {
  vm.runInContext("renderNotVerified(" + JSON.stringify(call.not_verified) + ")", context);
  out.lines = byId.notverified.children.map((c) => c.textContent);
}
if (call.outstanding !== undefined) {
  vm.runInContext("sayOutstanding(" + JSON.stringify(call.outstanding) + ", "
                  + call.total + ", " + JSON.stringify(call.verdict) + ")", context);
  out.outstanding = { text: byId.outstanding.textContent, hidden: byId.outstanding.hidden };
}
if (call.log) {
  vm.runInContext("logResult(" + JSON.stringify(call.log) + ")", context);
  out.logged = logged;
}
process.stdout.write(JSON.stringify(out));
"""


def _panel(**call) -> dict:
    """run one panel function under node. node is not a project dependency and
    CI does not install it, so this skips when it is absent - a sharper knife
    for anyone who has it, never a new requirement."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed; the source guard below stands on its own")
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "panel_harness.js"
        harness.write_text(HARNESS, encoding="utf-8")
        result = subprocess.run([node, str(harness), str(EXT), json.dumps(call)],
                                capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


NO_BRIEF = "no brief is attached to this campaign, so there is nothing to check it against."
BRIEF_RULES = ["brief_channel_matches", "brief_copy_matches", "brief_offer_matches",
               "brief_segment_matches", "brief_send_time_matches", "brief_subject_matches"]


def _could_not_verify() -> list[dict]:
    """what an in-app capture with no brief actually produces, verified against
    a live /api/check: the six brief checks, plus missing-input ones."""
    rows = [{"rule_id": rule, "reason": NO_BRIEF} for rule in BRIEF_RULES]
    rows += [{"rule_id": "links_resolve", "reason": "missing input: links"},
             {"rule_id": "unresolved_tokens", "reason": "missing input: body"},
             {"rule_id": "dnd_not_bypassed", "reason": "missing input: bypass_dnd"}]
    return rows


def test_the_brief_checks_are_one_line_not_six():
    lines = _panel(not_verified=_could_not_verify())["lines"]
    # the heading, the three real reasons, one line for the six briefs
    assert len(lines) == 5, f"expected the briefs collapsed to one line, got {lines}"
    assert not [line for line in lines if NO_BRIEF in line], (
        "the identical brief sentence is spelled out on screen again"
    )


def test_no_check_that_could_not_run_is_dropped_from_the_panel():
    """a check that could not run may get quieter. it may never go silent: the
    never-silently-pass rule is not satisfied by a console nobody opens."""
    lines = _panel(not_verified=_could_not_verify())["lines"]
    body = " ".join(lines)
    for rule in ("links_resolve", "unresolved_tokens", "dnd_not_bypassed"):
        assert rule in body, f"{rule} vanished from the panel entirely"
    assert str(len(BRIEF_RULES)) in body, (
        "the brief checks are counted, so the count has to be on screen"
    )


def test_one_brief_check_alone_is_not_called_checks():
    lines = _panel(not_verified=[{"rule_id": "brief_copy_matches", "reason": NO_BRIEF}])["lines"]
    assert [line for line in lines if "1 brief check:" in line], lines


def test_nothing_that_could_not_run_draws_nothing():
    assert _panel(not_verified=[])["lines"] == []


def test_an_empty_checklist_says_why_it_is_empty():
    """the bug this file exists for: zero findings drew literally nothing, and
    a panel drawing nothing reads as a panel that is broken."""
    clean = _panel(outstanding=None, total=0, verdict="clean")["outstanding"]
    assert clean["hidden"] is False, "an empty checklist went back to saying nothing"
    assert "nothing to tick" in clean["text"]

    incomplete = _panel(outstanding=None, total=0, verdict="incomplete")["outstanding"]
    assert incomplete["hidden"] is False
    assert incomplete["text"] != clean["text"], (
        "'no rule found a problem' and 'not enough was captured to judge' are "
        "opposite answers and must never read the same"
    )
    assert "captured" in incomplete["text"]


def test_the_outstanding_line_still_counts_findings_the_way_it_did():
    """the empty case is new; the counting cases are not, and must not shift."""
    unmarked = {"acknowledged_count": 0, "live_count": 2}
    assert _panel(outstanding=unmarked, total=2, verdict="blocked_findings")[
        "outstanding"]["text"] == "2 findings to fix."
    assert _panel(outstanding=unmarked, total=1, verdict="blocked_findings")[
        "outstanding"]["text"] == "1 finding to fix."
    assert _panel(outstanding={"acknowledged_count": 1, "live_count": 0}, total=1,
                  verdict="blocked_findings")["outstanding"]["text"] == (
        "all 1 marked intentional. nothing outstanding.")
    assert _panel(outstanding={"acknowledged_count": 1, "live_count": 1}, total=2,
                  verdict="blocked_findings")["outstanding"]["text"] == (
        "1 still to fix, 1 marked intentional.")


def test_the_console_carries_every_check_that_could_not_run():
    """the detail leaves the panel, so it has to arrive somewhere."""
    logged = _panel(log={"verdict": "clean", "checks_run": 1, "findings": [],
                         "not_verified": _could_not_verify(), "run_id": "abc"})["logged"]
    blob = " ".join(logged)
    for rule in BRIEF_RULES:
        assert rule in blob, f"{rule} is on neither the panel in full nor the console"
    assert "0 finding(s)" in blob


def test_the_panel_never_filters_a_finding_out_of_the_checklist():
    """could_not_verify may be grouped. a finding may not: no surface gets a
    control that removes one from view (CLAUDE.md)."""
    loop = re.search(r'el\("findings"\)\.innerHTML = "";\s*\n\s*for \(const f of ([^)]+)\)',
                     PANEL)
    assert loop, "the findings loop moved; this guard needs rewriting"
    assert loop.group(1).strip() == "result.findings || []", (
        "every finding the server returned is rendered, unfiltered and unsliced"
    )
    assert not re.search(r"findings[^\n]*\.(filter|slice)\(", PANEL), (
        "something is filtering the findings list before it reaches the checklist"
    )
