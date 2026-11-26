"""
the on-page badge: the one deliberate, narrow exception to "no injected ui, no
reading rendered content" (CLAUDE.md, 27 aug 2026). it is visible on every
moengage tab whether or not that tab's observer is armed - dim when it is not,
full colour when it is - because being seen is not the thing the consent rule
governs; watching is. detection stays passive - the badge only ever reacts to
a message background.js already sends when a draft response matches, the same
signal that drives the toolbar badge count, and a click only ever opens the
panel, never arms anything itself. these tests pin that the exception stays
exactly as narrow as it was written: the badge may render an isolated overlay
of its own and say whether it is watching, and nothing else.
"""
import json
import re
from pathlib import Path

EXT = Path(__file__).resolve().parent.parent / "extension"
BADGE = (EXT / "badge.js").read_text(encoding="utf-8")
SHARED = (EXT / "shared.js").read_text(encoding="utf-8")
WORKER = (EXT / "background.js").read_text(encoding="utf-8")
AUTO = (EXT / "autocheck.js").read_text(encoding="utf-8")
PANEL = (EXT / "panel.js").read_text(encoding="utf-8")

# badge.js documents the rule it follows in its header comment, in the same
# words the rule bans - so scanning the raw source would flag its own
# explanation. strip full-line // comments before checking for real usage.
BADGE_CODE = "\n".join(
    line for line in BADGE.splitlines() if not line.strip().startswith("//")
)


def test_badge_is_not_gated_by_arming():
    """the badge is visible on every moengage tab regardless of whether the
    observer is armed (CLAUDE.md, 27 aug 2026) - so, unlike tap.js and
    bridge.js, it must not live in the list one arm()/disarm() call
    registers and unregisters together."""
    found = re.search(r"const PLANB_SCRIPTS = (\[.*?\]);", SHARED, re.S)
    assert found, "shared.js must define PLANB_SCRIPTS as an array literal"
    ids = re.findall(r'id:\s*"([^"]+)"', found.group(1))
    assert ids == ["planb-bridge", "planb-tap"]
    assert "planb-badge" not in SHARED


def test_badge_is_declared_as_a_static_content_script():
    """a static entry is what makes it present before anyone arms anything -
    registerContentScripts only ever reaches a tab a human has already armed."""
    manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    scripts = manifest.get("content_scripts", [])
    assert scripts, "badge.js must be declared as a static content script"
    badge_entries = [s for s in scripts if "badge.js" in s.get("js", [])]
    assert len(badge_entries) == 1
    assert badge_entries[0]["matches"] == ["*://*.moengage.com/*"], (
        "the badge must not be declared for every site, only the one it runs on"
    )


def test_badge_asks_for_its_real_state_rather_than_assuming_off():
    """a page that loads while already armed must not sit dim - the badge asks
    background.js what is actually true instead of defaulting to a guess."""
    assert "planb_badge_state" in BADGE_CODE
    assert "planb_badge_state" in WORKER
    handler = WORKER[WORKER.index('msg.type === "planb_badge_state"'):]
    assert "isArmed()" in handler[:300], (
        "the state query must answer from the real registration, not a stored flag"
    )
    assert "return true" in handler[:300], (
        "the answer is async (isArmed() awaits chrome.scripting), so the "
        "listener must keep the message channel open for it"
    )


def test_badge_is_told_live_when_arm_state_changes():
    """arm()/disarm() cannot inject or remove the badge any more - it can only
    tell it, on every open moengage tab, which colour to be."""
    assert "planb_badge_armed" in BADGE_CODE
    assert "planb_badge_disarmed" in BADGE_CODE
    assert "setCaptureState" in PANEL
    assert 'type: enabled ? "planb_badge_armed" : "planb_badge_disarmed"' in WORKER
    assert '"planb_capture_control", enabled' in WORKER



def test_badge_click_never_arms_capture():
    """the badge is an entry point to the panel, not a second way to start
    capture - consent still has to happen inside the panel, on its own click."""
    click_handler = BADGE[BADGE.index("addEventListener(\"click\""):]
    click_body = click_handler[:click_handler.index("});") + 3]
    assert "planb_open_panel" in click_body
    for banned in ("registerContentScripts", "arm(", "chrome.scripting"):
        assert banned not in click_body, "the badge's click handler does " + banned


def test_badge_never_reads_the_host_page():
    """the exception is for showing something, not for seeing something. the
    badge may write its own shadow-root markup (attachShadow, its wrap's
    innerHTML/textContent), but must never read anything belonging to the
    page around it."""
    banned = [
        "document.cookie", "localStorage", "sessionStorage", "getComputedStyle",
        "document.title", ".value", "document.forms",
    ]
    for term in banned:
        assert term not in BADGE_CODE, "badge.js reads the host page via " + term
    # document.* may only be used to find/create its own attach point
    doc_calls = re.findall(r"document\.(\w+)", BADGE_CODE)
    assert set(doc_calls) <= {"getElementById", "createElement", "body", "documentElement"}, (
        "badge.js touches the page via document." + str(set(doc_calls))
    )
    # the one dom write it is allowed: mounting its own isolated host element
    assert "attachShadow" in BADGE, "badge.js must isolate its ui in a shadow root"
    assert 'mode: "closed"' in BADGE, "the shadow root must not be open to page script"


def test_badge_never_navigates():
    for banned in (r"location\.assign", r"location\.replace", r"location\.reload",
                   r"window\.open", r"history\.pushState", r"history\.replaceState",
                   r"history\.go\(", r"history\.back\(",
                   r"location(\.href)?\s*=(?!=)"):
        assert not re.search(banned, BADGE), "badge.js navigates with " + banned


def test_badge_never_makes_a_request():
    assert "fetch(" not in BADGE
    assert "new XMLHttpRequest" not in BADGE


def test_badge_detection_rides_the_existing_capture_signal():
    """the trust story ("we only observe responses your dashboard already
    fetched") has to stay true with the badge on screen too - so "campaign
    detected" cannot be a new read; it has to ride the message background.js
    already sends from inside the handler that processes a real capture."""
    # since 26 nov 2026 the handler hands the capture to planbAfterCapture,
    # which either says "detected", asks the one-time question or schedules
    # the automatic check. every badge line still starts from a real capture.
    assert "planb_badge_capture" in AUTO
    assert "planb_badge_capture" in BADGE
    assert 'msg.type === "planb_captured") queue(() => bufferCapture(tabId, msg))' in WORKER
    handler = WORKER.split("async function bufferCapture")[1].split("chrome.runtime.onMessage")[0]
    assert "planbAfterCapture(tabId" in handler
    after = AUTO.split("async function planbAfterCapture")[1].split("\nasync function")[0]
    assert "planb_badge_capture" in after



def test_badge_open_panel_goes_through_the_worker_not_a_direct_call():
    """content scripts cannot reach chrome.sidePanel; routing the click through
    the worker also keeps it gated by the same moengage-tab check as every
    other message the worker accepts."""
    assert "chrome.sidePanel" not in BADGE
    assert "planb_open_panel" in BADGE
    assert "planb_open_panel" in WORKER
    assert "chrome.sidePanel.open" in WORKER


def test_disarming_dims_the_badge_rather_than_removing_it():
    """the badge stays on screen either way now - only its colour is allowed
    to lie about capture state, never its presence. disarming must clear the
    "detected" pill too, or an old capture could still be advertised on a tab
    that has stopped watching."""
    disarmed_branch = BADGE[BADGE.index('"planb_badge_disarmed"'):]
    disarmed_branch = disarmed_branch[:disarmed_branch.index("}\n")]
    assert "detected" in disarmed_branch, (
        "turning the observer off must also collapse any 'campaign detected' "
        "pill still showing - it is not still true"
    )


def test_the_badge_asset_is_bundled_and_scoped_to_moengage():
    manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    war = manifest.get("web_accessible_resources", [])
    assert war, "badge.js needs its icon exposed via web_accessible_resources"
    assert war[0]["matches"] == ["*://*.moengage.com/*"], (
        "the icon must not be exposed to every site, only the one the badge runs on"
    )
    assert (EXT / "icons" / "badge.png").exists()


def test_the_manifest_still_asks_for_no_new_permissions():
    manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    assert sorted(manifest["permissions"]) == ["cookies", "scripting", "sidePanel", "storage"]
    assert sorted(manifest["host_permissions"]) == [
        "*://*.moengage.com/*", "http://127.0.0.1/*", "http://localhost/*",
    ]
    blob = json.dumps(manifest)
    for banned in ("webRequest", "declarativeNetRequest", "debugger", "<all_urls>"):
        assert banned not in blob, "manifest gained " + banned


def test_a_dragged_badge_is_remembered_by_the_worker_not_the_page():
    """pavan, 26 nov 2026: the badge sat on MoEngage's own Next button. it can
    now be dragged, and the spot is kept by the worker in extension storage,
    validated to a side and a number, never in the page's storage."""
    assert "planb_badge_place" in BADGE and "planb_badge_place" in WORKER
    handler = WORKER[WORKER.index('msg.type === "planb_badge_place"'):][:500]
    assert 'side === "left" || side === "right"' in handler
    assert "Number.isFinite(bottom)" in handler
    assert "chrome.storage.local.set({ badgePlace" in handler
    assert "suppressClick" in BADGE, "a drag must not also open the panel"
