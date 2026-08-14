// plan B service worker: opens the side panel on toolbar click and buffers
// captured responses per tab in session storage (gone when the browser closes).
// capture only ever starts from a human click in the panel - this worker never
// injects anything on its own.

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (!msg || msg.type !== "planb_captured" || !sender.tab || sender.tab.id == null) return;
  const key = "cap_" + sender.tab.id;
  chrome.storage.session.get(key).then((got) => {
    const list = got[key] || [];
    // one entry per url, newest wins: re-fetches of the same draft replace it
    const existing = list.findIndex((e) => e.url === msg.url);
    if (existing >= 0) list.splice(existing, 1);
    list.push({ url: msg.url, body: msg.body, at: Date.now() });
    while (list.length > 50) list.shift();
    chrome.storage.session.set({ [key]: list });
  });
});
