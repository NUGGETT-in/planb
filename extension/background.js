// plan B service worker: opens the side panel on toolbar click, and buffers
// captured responses plus tap health per tab in session storage (gone when the
// browser closes).
//
// it injects nothing on its own initiative. the one thing it will do unasked is
// re-register the observer at browser start, and only when the user has already
// turned automatic capture on - see reconcile() below.

importScripts("shared.js");

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });

async function autocaptureOn() {
  const got = await chrome.storage.local.get("autocapture");
  return got.autocapture === undefined ? PLANB_AUTOCAPTURE_DEFAULT : !!got.autocapture;
}

async function autoreloadOn() {
  const got = await chrome.storage.local.get("autoreload");
  return got.autoreload === undefined ? PLANB_AUTORELOAD_DEFAULT : !!got.autoreload;
}

async function isArmed() {
  const scripts = await chrome.scripting.getRegisteredContentScripts();
  return scripts.some((s) => s.id === "planb-tap");
}

// additive only: it can arm what the user asked to have armed, and never
// disarms anything. a session the user armed by hand is left alone.
async function reconcile() {
  try {
    if (!(await autocaptureOn()) || (await isArmed())) return;
    await chrome.scripting.registerContentScripts(
      PLANB_SCRIPTS.map((s) => Object.assign({}, s, { persistAcrossSessions: true })));
  } catch (e) { /* arming is best effort; the panel reports the real state */ }
}

chrome.runtime.onStartup.addListener(reconcile);
chrome.runtime.onInstalled.addListener(reconcile);

async function bump(tabId, patch) {
  const key = "meta_" + tabId;
  const got = await chrome.storage.session.get(key);
  const meta = got[key] || { ready: false, seen: 0 };
  Object.assign(meta, patch(meta));
  await chrome.storage.session.set({ [key]: meta });
}

// the campaign the tab is currently holding, from what it has captured. the
// draft url names it, which is what makes the reload latch survive the reload.
async function campaignOfTab(tabId) {
  const got = await chrome.storage.session.get("cap_" + tabId);
  return (got["cap_" + tabId] || []).map((e) => planbCampaignOf(e.url)).find(Boolean) || "";
}

// one step of the wizard. the decision itself lives in shared.js; this reads
// the state, applies it and writes the result back, so there is one place where
// the rule can be wrong and it is the place the tests mirror.
async function navigated(tabId, href) {
  const on = await autoreloadOn();
  const key = "meta_" + tabId;
  const got = await chrome.storage.session.get(key);
  const meta = got[key] || { ready: false, seen: 0 };
  const decision = planbReloadDecision(meta, href, on, await campaignOfTab(tabId));

  meta.trail = decision.trail;
  meta.step = decision.step;
  meta.reloadedFor = decision.reloadedFor;
  if (decision.reload) meta.reloadedAt = Date.now();
  await chrome.storage.session.set({ [key]: meta });

  // the marketer's own page moves, so it is only ever done on their standing
  // opt-in, on their own dashboard, and the panel says afterwards that we did it
  if (decision.reload) chrome.tabs.reload(tabId);
}

// every meta write is a read, a change and a write back, and the messages that
// do it arrive independently: a step, a seen ping and a capture can all land
// while one of them is mid-flight, and the last write would win with a stale
// trail. one queue, so they take turns. this is not polling: it holds no timer
// and does nothing at all until a message arrives.
let writes = Promise.resolve();

function queue(work) {
  writes = writes.then(work).catch(() => {});
}

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (!msg || !sender.tab || sender.tab.id == null) return;
  // the observer is registered for moengage only, so this is belt and braces -
  // and belt and braces is the right amount for something that reloads a page.
  if (!MOENGAGE_TAB.test(sender.tab.url || "")) return;
  const tabId = sender.tab.id;

  // a fresh document starts the step count again, at the page it loaded on.
  // this is the first of the two guards against a reload loop: whatever we
  // reload lands back on step one and has to climb again.
  if (msg.type === "planb_ready") {
    const first = msg.href ? [planbNavKey(msg.href)] : [];
    queue(() => bump(tabId, () => ({ ready: true, trail: first, step: first.length })));
  }
  if (msg.type === "planb_seen") {
    queue(() => bump(tabId, (m) => ({ seen: (m.seen || 0) + 1 })));
  }
  if (msg.type === "planb_nav" && typeof msg.href === "string") {
    queue(() => navigated(tabId, msg.href));
  }

  if (msg.type === "planb_captured") {
    const key = "cap_" + tabId;
    queue(async () => {
      const got = await chrome.storage.session.get(key);
      const before = got[key] || [];
      const entry = { url: msg.url, body: msg.body, at: Date.now() };
      // absorb holds the one-campaign-at-a-time rule, shared with the panel
      const list = planbAbsorb(before, entry, PLANB_BUFFER_LIMIT);
      await chrome.storage.session.set({ [key]: list });
      // a different campaign is a different wizard: its steps are counted from
      // the beginning, so arriving at campaign B never inherits A's position.
      const was = before.map((e) => planbCampaignOf(e.url)).find(Boolean);
      const now = list.map((e) => planbCampaignOf(e.url)).find(Boolean);
      if (was && now && was !== now) await bump(tabId, () => ({ trail: [], step: 0 }));
      // badge = captured count, so the state is visible without opening the panel
      chrome.action.setBadgeBackgroundColor({ color: "#028090" });
      chrome.action.setBadgeText({ tabId, text: String(list.length) });
    });
  }
});

// keep the badge honest when the panel clears a tab's captures
chrome.storage.session.onChanged.addListener((changes) => {
  for (const key of Object.keys(changes)) {
    if (key.startsWith("cap_") && !changes[key].newValue) {
      const tabId = Number(key.slice(4));
      if (Number.isFinite(tabId)) chrome.action.setBadgeText({ tabId, text: "" });
    }
  }
});
