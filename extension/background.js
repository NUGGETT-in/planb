// plan B service worker: opens the side panel on toolbar click, and buffers
// captured responses plus tap health per tab in session storage (gone when the
// browser closes). also answers the on-page badge's "am I armed" query and
// tells it live when that changes, relays its "campaign detected" pill (off
// the same capture signal, never a new read), and relays its open-panel
// click, since a content script cannot reach chrome.sidePanel on its own.
//
// it injects nothing on its own initiative except backfillBadge(), which
// draws the badge into tabs that were already open when the extension
// (re)started - a static content script only reaches future navigations, and
// the badge is meant to be visible whether or not anything is armed (CLAUDE.md,
// 27 aug 2026). the one thing it does unasked that touches the observer itself
// is re-registering it at browser start, and only when the user has already
// turned automatic capture on - see reconcile() below.

importScripts("shared.js");

// the toolbar icon opens the panel through this alone - no action.onClicked
// listener is needed, or wanted, alongside it. logged rather than left as an
// unhandled rejection: this runs every time the service worker (re)starts,
// so a failure here would make the toolbar icon do nothing on every tab,
// silently, which is worse than the same failure anywhere else in this file.
Promise.resolve(chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }))
  .catch((error) => console.warn("plan B: could not set the toolbar icon's panel behaviour -",
                                 error && error.message));

async function autocaptureOn() {
  const got = await chrome.storage.local.get("autocapture");
  return got.autocapture === undefined ? PLANB_AUTOCAPTURE_DEFAULT : !!got.autocapture;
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

// the badge is a static content script, so chrome only injects it into a
// moengage tab on that tab's *next* navigation. a tab already open when the
// extension loads or reloads would otherwise sit without one until refreshed.
async function backfillBadge() {
  let tabs = [];
  try {
    tabs = await chrome.tabs.query({ url: "*://*.moengage.com/*" });
  } catch (e) { return; }
  for (const tab of tabs) {
    if (tab.id == null || !MOENGAGE_TAB.test(tab.url || "")) continue;
    chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["badge.js"] })
      .catch(() => {});
  }
}

chrome.runtime.onStartup.addListener(() => { reconcile(); backfillBadge(); });
chrome.runtime.onInstalled.addListener(() => { reconcile(); backfillBadge(); });

async function bump(tabId, patch) {
  const key = "meta_" + tabId;
  const got = await chrome.storage.session.get(key);
  const meta = got[key] || { ready: false, seen: 0 };
  Object.assign(meta, patch(meta));
  await chrome.storage.session.set({ [key]: meta });
}

// every write here is a read, a change and a write back, and the messages that
// do it arrive independently: a seen ping and a capture can land while the other
// is mid-flight, and the later one would write back a stale copy. one queue, so
// they take turns. this is not polling: it holds no timer and does nothing at
// all until a message arrives.
let writes = Promise.resolve();

function queue(work) {
  writes = writes.then(work).catch(() => {});
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || !sender.tab || sender.tab.id == null) return;
  // the observer is registered for moengage only, so this is belt and braces -
  // and belt and braces is the right amount for something that reloads a page.
  if (!MOENGAGE_TAB.test(sender.tab.url || "")) return;
  const tabId = sender.tab.id;

  // the badge asks this on load so a fresh page does not sit dim for a tab
  // that was already armed before it loaded - a real read of arm state, not
  // an assumption. async, so the listener must stay open for the answer.
  // it also enables the side panel for this tab right here, once, well
  // before anyone clicks the badge - opening it later needs a user gesture
  // at the moment it is asked for, so that enable call must not still be
  // in flight when the click arrives.
  if (msg.type === "planb_badge_state") {
    chrome.sidePanel.setOptions({ tabId, enabled: true, path: "panel.html" }).catch(() => {});
    isArmed().then((armed) => sendResponse({ armed })).catch(() => sendResponse({ armed: false }));
    return true;
  }

  if (msg.type === "planb_ready") queue(() => bump(tabId, () => ({ ready: true })));
  if (msg.type === "planb_seen") {
    queue(() => bump(tabId, (m) => ({ seen: (m.seen || 0) + 1 })));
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
      // badge = captured count, so the state is visible without opening the panel
      chrome.action.setBadgeBackgroundColor({ color: "#028090" });
      chrome.action.setBadgeText({ tabId, text: String(list.length) });
      // the on-page badge's "campaign detected" pill rides this exact signal -
      // never a read of its own - so it stays true to the same trust story.
      chrome.tabs.sendMessage(tabId, { type: "planb_badge_capture" }).catch(() => {});
    });
  }

  // the on-page badge cannot call chrome.sidePanel itself; content scripts
  // don't have it. routed through here, gated by the same moengage-tab check
  // as everything else this listener accepts, on the click a human just made.
  // logged rather than swallowed: a side panel that silently fails to open
  // looks identical to a click that did nothing, and there would be no way
  // to tell the two apart without this.
  if (msg.type === "planb_open_panel") {
    chrome.sidePanel.open({ tabId }).catch((error) => {
      console.warn("plan B: could not open the side panel -", error && error.message);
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
