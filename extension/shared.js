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

// automatic capture is opt-in and off until a human turns it on. this default
// is the consent rule in one line, and tests/test_autocapture.py pins it.
const PLANB_AUTOCAPTURE_DEFAULT = false;

// the campaign a captured response belongs to. the draft endpoint names the
// campaign id in its url; template metadata does not (it is keyed by template).
// mirrored in python by tests/test_autocapture.py, which reads this file.
const PLANB_CAMPAIGN_ID = /\/draft\/campaigns\/get\/([^/?#]+)/;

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
  if (incoming) {
    const buffered = next.map((e) => planbCampaignOf(e.url)).find(Boolean);
    if (buffered && buffered !== incoming) next = [];
  }
  // one entry per url, newest wins: re-fetches of the same draft replace it
  const existing = next.findIndex((e) => e.url === entry.url);
  if (existing >= 0) next.splice(existing, 1);
  next.push(entry);
  while (next.length > limit) next.shift();
  return next;
}

const PLANB_BUFFER_LIMIT = 50;

// the one host test. the tab query's url filter is documented as ignored when
// permissions do not back it, and we hold localhost permission for the plan B
// site itself, so this is what actually keeps the observer - and the reload -
// on moengage. panel.js and background.js both read it from here.
const MOENGAGE_TAB = /^https?:\/\/([^/]+\.)?moengage\.com(\/|$)/i;

// the worker has no window; the panel has no importScripts. this covers both.
if (typeof self !== "undefined") {
  self.PLANB_SCRIPTS = PLANB_SCRIPTS;
  self.PLANB_SCRIPT_IDS = PLANB_SCRIPT_IDS;
  self.PLANB_AUTOCAPTURE_DEFAULT = PLANB_AUTOCAPTURE_DEFAULT;
  self.PLANB_BUFFER_LIMIT = PLANB_BUFFER_LIMIT;
  self.MOENGAGE_TAB = MOENGAGE_TAB;
  self.planbCampaignOf = planbCampaignOf;
  self.planbAbsorb = planbAbsorb;
}
