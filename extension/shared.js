// the definitions the side panel and the service worker must agree on. loaded
// by both (importScripts in the worker, a plain script tag in the panel), so
// there is exactly one copy of each rule.

// the observer pair. registering these is the whole of "arming": the browser
// injects them at document_start on moengage pages and nothing else. we never
// navigate, never poll, and never inject anywhere else.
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

// ------------------------------------------------------- the automatic reload
//
// why a reload is needed at all: the tap loads with the page, and the draft
// json the checks read is fetched while the page boots. a marketer who fills in
// three steps and then runs the checks is checking the draft as it was when the
// screen opened, not what they just typed. reloading makes the dashboard fetch
// its own draft again, which is the only refresh available to us - the tap
// observes requests and is never allowed to make one.
//
// like automatic capture, this is opt-in and off until a human turns it on.
// unlike it, it moves something on the marketer's screen, so the default
// matters more, not less. tests/test_autocapture.py pins it.
const PLANB_AUTORELOAD_DEFAULT = false;

// which page of the wizard triggers it. the third is the last step on every
// channel captured so far (setup, content, then delivery and scheduling): it is
// the screen a marketer is on immediately before clicking create campaign, and
// the moment when everything worth checking has been entered. reloading on
// arrival, before anything on that step is typed, is also the point in the flow
// where a reload can cost the least.
const PLANB_RELOAD_ON_STEP = 3;

// cache busters change on every navigation without the page changing. counting
// them as steps would reload a marketer's screen at random.
const PLANB_NAV_NOISE = /([?&])(_|t|ts|cb|rand|nocache|timestamp)=[^&#]*/g;

// two urls are the same page of the wizard when they differ only by noise. the
// origin is dropped because the dashboard host never changes mid-campaign, and
// the hash is kept because a single-page wizard often puts the step there.
function planbNavKey(href) {
  let text = String(href).replace(/^https?:\/\/[^/]*/i, "");
  text = text.replace(PLANB_NAV_NOISE, "$1").replace(/[?&]+(?=[?#]|$)/g, "");
  return text.replace(/\/(?=[?#]|$)/, "") || "/";
}

// the pages of this campaign's wizard, in the order they were first seen.
// distinct, so going back to a step already visited is not a new one.
function planbTrail(trail, href) {
  const key = planbNavKey(href);
  const seen = trail || [];
  return seen.includes(key) ? seen.slice() : seen.concat([key]);
}

// the whole decision, as one pure function, so the worker holds no logic of its
// own and tests/test_autocapture.py can mirror it exactly.
//
// two independent guards stop a reload loop, and both are needed. the trail is
// emptied when the page loads, so after a reload the count starts at one again
// and would have to climb back to three. the latch then refuses a second reload
// for the same campaign however it climbs.
function planbReloadDecision(state, href, on, campaign) {
  const trail = planbTrail(state.trail, href);
  const latch = campaign || "unknown";
  const out = { trail, step: trail.length, reload: false,
                reloadedFor: state.reloadedFor || "" };
  if (!on || trail.length < PLANB_RELOAD_ON_STEP) return out;
  if (state.reloadedFor === latch) return out;
  out.reload = true;
  out.reloadedFor = latch;
  return out;
}

// the worker has no window; the panel has no importScripts. this covers both.
if (typeof self !== "undefined") {
  self.PLANB_SCRIPTS = PLANB_SCRIPTS;
  self.PLANB_SCRIPT_IDS = PLANB_SCRIPT_IDS;
  self.PLANB_AUTOCAPTURE_DEFAULT = PLANB_AUTOCAPTURE_DEFAULT;
  self.PLANB_AUTORELOAD_DEFAULT = PLANB_AUTORELOAD_DEFAULT;
  self.PLANB_RELOAD_ON_STEP = PLANB_RELOAD_ON_STEP;
  self.PLANB_BUFFER_LIMIT = PLANB_BUFFER_LIMIT;
  self.MOENGAGE_TAB = MOENGAGE_TAB;
  self.planbCampaignOf = planbCampaignOf;
  self.planbAbsorb = planbAbsorb;
  self.planbNavKey = planbNavKey;
  self.planbTrail = planbTrail;
  self.planbReloadDecision = planbReloadDecision;
}
