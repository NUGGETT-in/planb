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
// permissions do not back it, and we hold localhost permission for the plan B
// site itself, so this is what actually keeps the observer - and the reload -
// on moengage. panel.js and background.js both read it from here.
const MOENGAGE_TAB = /^https?:\/\/(?:[a-z0-9-]+\.)*moengage\.com(?::\d+)?(?:\/|$)/i;

// ------------------------------------------------------------- the refresh
//
// the problem. the tap loads with the page, and the draft json the checks read
// is fetched while the page boots. a marketer who opens a campaign, fills in
// three steps and then runs the checks is checking the draft as it was when the
// screen opened, not what they just typed.
//
// the fix is to make the dashboard fetch its own draft again, which means
// reloading the tab: the tap observes requests and is never allowed to make one,
// so there is no other refresh available.
//
// the trigger is the click on "run the checks", not a page of the wizard. the
// first attempt counted wizard pages by watching the url, and moengage does not
// change its url between steps - the counter sat on page one however far a
// marketer clicked, so it could never fire. the check itself is a signal that
// needs no vendor knowledge at all: it is the moment the marketer says they are
// finished, on every channel and every editor generation.
//
// like automatic capture, opt-in and off until a human turns it on. unlike it,
// it moves something on the marketer's screen. tests/test_autocapture.py pins
// the default.
const PLANB_AUTORELOAD_DEFAULT = false;

// how long to wait for the dashboard to re-fetch its draft after the reload.
// generous: a slow dashboard must not be reported as a failed refresh. when it
// does run out the panel says so rather than checking the old capture quietly.
const PLANB_REFRESH_WAIT_MS = 12000;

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

// the worker has no window; the panel has no importScripts. this covers both.
if (typeof self !== "undefined") {
  self.PLANB_SCRIPTS = PLANB_SCRIPTS;
  self.PLANB_SCRIPT_IDS = PLANB_SCRIPT_IDS;
  self.PLANB_AUTOCAPTURE_DEFAULT = PLANB_AUTOCAPTURE_DEFAULT;
  self.PLANB_AUTORELOAD_DEFAULT = PLANB_AUTORELOAD_DEFAULT;
  self.PLANB_REFRESH_WAIT_MS = PLANB_REFRESH_WAIT_MS;
  self.PLANB_BUFFER_LIMIT = PLANB_BUFFER_LIMIT;
  self.MOENGAGE_TAB = MOENGAGE_TAB;
  self.planbCampaignOf = planbCampaignOf;
  self.planbAbsorb = planbAbsorb;
  self.planbNewestDraft = planbNewestDraft;
}
