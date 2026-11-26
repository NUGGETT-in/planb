// the definitions the side panel and the service worker must agree on. loaded
// by both (importScripts in the worker, a plain script tag in the panel), so
// there is exactly one copy of each rule.

// the observer pair. registering these is the whole of "arming": the browser
// injects them at document_start on moengage pages and nothing else. we never
// navigate, never poll, and never inject anywhere else.
//
// badge.js is not in this list. it is declared as a static content script in
// manifest.json instead, because it is visible on every moengage tab whether
// or not the observer below is armed (CLAUDE.md, 27 aug 2026) - it just
// renders dim until it hears otherwise. it asks background.js for the current
// arm state on load (planb_badge_state) and is told about changes live
// (planb_badge_armed / planb_badge_disarmed), rather than existing only while
// arm()/disarm() has it registered.
const PLANB_SCRIPTS = [
  { id: "planb-bridge", js: ["bridge.js"], matches: ["*://*.moengage.com/*"],
    runAt: "document_start" },
  { id: "planb-tap", js: ["tap.js"], matches: ["*://*.moengage.com/*"],
    runAt: "document_start", world: "MAIN" },
];

const PLANB_SCRIPT_IDS = PLANB_SCRIPTS.map((s) => s.id);

// V1 product decision, September 2026: capture automatically on install.
// A previously saved pause is always respected. Uploading remains a click.
const PLANB_AUTOCAPTURE_DEFAULT = true;

// the campaign a captured response belongs to. the draft endpoint names the
// campaign id in its url; template metadata does not (it is keyed by template).
// mirrored in python by tests/test_autocapture.py, which reads this file.
const PLANB_CAMPAIGN_ID = /\/(?:draft\/campaigns\/get|campaigns\/inapp\/draft)\/([^/?#]+)/;

function planbCampaignOf(url) {
  const found = String(url).match(PLANB_CAMPAIGN_ID);
  return found ? found[1] : null;
}

// The campaign editor can change steps without replacing the document.
function planbEditorCampaign(url) {
  try {
    return new URL(url).pathname.match(/\/campaigns\/[^/]+\/(?:create|edit)\/([^/]+)/)?.[1] || null;
  } catch (_) { return null; }
}

// one campaign in the buffer at a time.
//
// with capture armed continuously, a marketer moving from campaign A to
// campaign B would otherwise leave both drafts buffered, and extraction takes
// the first match it sees - so the verdict would describe the campaign they
// just left, with nothing on screen saying so. when a draft for a different
// campaign arrives, the buffer starts again.
function planbAbsorb(list, entry, limit) {
  let next = list.slice();
  const incoming = planbCampaignOf(entry.url);
  // A slow response from the campaign just left must not replace a newer
  // request's draft. Arrival order alone is insufficient during navigation.
  const newestRequest = Math.max(0, ...next.filter((e) => incoming ? planbCampaignOf(e.url) : e.url === entry.url)
    .map((e) => e.startedAt || 0));
  if (entry.startedAt && entry.startedAt < newestRequest) return next;
  if (incoming) {
    const buffered = next.map((e) => planbCampaignOf(e.url)).find(Boolean);
    if (buffered && buffered !== incoming) next = [];
  }
  // one entry per url, newest wins: re-fetches of the same draft replace it
  const existing = next.findIndex((e) => e.url === entry.url ||
    (incoming && planbCampaignOf(e.url) === incoming));
  if (existing >= 0) next.splice(existing, 1);
  next.push(entry);
  while (next.length > limit) next.shift();
  return next;
}

const PLANB_BUFFER_LIMIT = 50;

// Verdicts depend on template metadata too, not only the draft response.
function planbNewestCapture(list) {
  return Math.max(0, ...(list || []).map((entry) => entry.at || 0));
}

// the one host test. the tab query's url filter is documented as ignored when
// permissions do not back it, and we hold localhost permission for the waffled
// site itself, so this is what actually keeps the observer on moengage.
// panel.js and background.js both read it from here.
const MOENGAGE_TAB = /^https?:\/\/(?:[a-z0-9-]+\.)*moengage\.com(?::\d+)?(?:\/|$)/i;

// the tap loads with the page, and the draft json the checks read is fetched
// while the page boots. a marketer who opens a campaign, fills in three steps
// and then runs the checks is checking the draft as it was when the screen
// opened, not what they just typed - there is no reload path anywhere in the
// extension (chrome's own "leave site, changes may not be saved" dialog is
// not something an extension can dismiss without risking a marketer's real
// unsaved edits), so getting a fresh draft into the buffer is a ctrl+r the
// marketer does themselves before clicking "run the checks".

// a draft response, from either editor generation. the classic url names the
// campaign after /draft/campaigns/get/; the in-app v4 editor puts it inside
// /campaigns/inapp/draft/{id}/partial, which PLANB_CAMPAIGN_ID does not match -
// so freshness cannot be decided by the campaign id alone.
const PLANB_DRAFT_URL = /\/draft\/campaigns\/get\/|\/campaigns\/inapp\/draft\//;

// when the newest draft response in a buffer arrived, or 0 if there is none.
// comparing this before and after a reload is how the panel knows the refresh
// actually produced something, rather than assuming it did.
function planbNewestDraft(list) {
  let newest = 0;
  for (const entry of list || []) {
    const at = entry.at || 0;
    if (PLANB_DRAFT_URL.test(String(entry.url)) && at > newest) newest = at;
  }
  return newest;
}

// the buffer as the har file the server checks. one copy, used by the panel's
// run button and by the worker's automatic check, so both send the same thing.
function planbToHar(list) {
  let version = "";
  try { version = chrome.runtime.getManifest().version; } catch (_) { /* tests */ }
  return {
    log: {
      version: "1.2",
      creator: { name: "waffled extension", version },
      entries: (list || []).map((e) => ({
        request: { method: "GET", url: e.url, headers: [] },
        response: {
          status: 200, headers: [],
          content: { mimeType: "application/json", text: e.body, size: e.body.length },
        },
      })),
    },
  };
}

// the one line the on-page badge shows for a finished check. "good to go" is
// only said when every check ran and found nothing: a check that could not run
// keeps the line from going green (never silently pass, CLAUDE.md).
function planbVerdictLine(result) {
  const findings = (result && result.findings) || [];
  const live = result && result.outstanding ? result.outstanding.live_count : findings.length;
  const unchecked = ((result && result.not_verified) || []).length;
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
  switch (result && result.verdict) {
    case "blocked_findings":
      return live
        ? { tone: "fix", text: plural(live, "thing", "things") + " to fix before sending" }
        : { tone: "note", text: "Every finding is marked intentional" };
    case "advisory_only":
      return live
        ? { tone: "note", text: "Good to send. " + plural(live, "note", "notes") + " to read" }
        : { tone: "note", text: "Good to send. Notes marked intentional" };
    case "clean":
      return unchecked
        ? { tone: "note", text: "No problems found. " + plural(unchecked, "check", "checks") + " could not run" }
        : { tone: "good", text: "Good to go" };
    case "incomplete":
      return { tone: "note", text: "Could not check yet. Reload the campaign" };
    default:
      return { tone: "note", text: "Checked. Open Waffled for details" };
  }
}

// the worker has no window; the panel has no importScripts. this covers both.
if (typeof self !== "undefined") {
  self.planbToHar = planbToHar;
  self.planbVerdictLine = planbVerdictLine;
  self.PLANB_SCRIPTS = PLANB_SCRIPTS;
  self.PLANB_SCRIPT_IDS = PLANB_SCRIPT_IDS;
  self.PLANB_AUTOCAPTURE_DEFAULT = PLANB_AUTOCAPTURE_DEFAULT;
  self.PLANB_BUFFER_LIMIT = PLANB_BUFFER_LIMIT;
  self.MOENGAGE_TAB = MOENGAGE_TAB;
  self.planbCampaignOf = planbCampaignOf;
  self.planbAbsorb = planbAbsorb;
  self.planbNewestDraft = planbNewestDraft;
}
