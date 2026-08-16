// plan B service worker: opens the side panel on toolbar click, and buffers
// captured responses plus tap health per tab in session storage (gone when the
// browser closes). the tap scripts are registered/unregistered by the panel on
// the user's click - this worker never injects anything on its own.

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });

async function bump(tabId, patch) {
  const key = "meta_" + tabId;
  const got = await chrome.storage.session.get(key);
  const meta = got[key] || { ready: false, seen: 0 };
  Object.assign(meta, patch(meta));
  await chrome.storage.session.set({ [key]: meta });
}

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (!msg || !sender.tab || sender.tab.id == null) return;
  const tabId = sender.tab.id;

  if (msg.type === "planb_ready") bump(tabId, () => ({ ready: true }));
  if (msg.type === "planb_seen") bump(tabId, (m) => ({ seen: (m.seen || 0) + 1 }));

  if (msg.type === "planb_captured") {
    const key = "cap_" + tabId;
    chrome.storage.session.get(key).then((got) => {
      const list = got[key] || [];
      // one entry per url, newest wins: re-fetches of the same draft replace it
      const existing = list.findIndex((e) => e.url === msg.url);
      if (existing >= 0) list.splice(existing, 1);
      list.push({ url: msg.url, body: msg.body, at: Date.now() });
      while (list.length > 50) list.shift();
      chrome.storage.session.set({ [key]: list });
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
