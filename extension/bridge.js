// isolated-world bridge: relays events from the page tap to the service
// worker. the page world cannot reach chrome.runtime; this is the only path.

(() => {
if (window.__planbBridge) return;
window.__planbBridge = true;
let enabled = true;
let disconnected = false;
const send = async (message) => {
  if (disconnected) return;
  try {
    await chrome.runtime.sendMessage(message);
  } catch (error) {
    // Reloading/updating an extension invalidates scripts in existing tabs.
    // sendMessage can throw before returning a promise. Retire this old bridge;
    // a user reload installs the current one without touching unsaved edits.
    if (/extension context invalidated/i.test(error?.message || "")) {
      disconnected = true;
      enabled = false;
    }
  }
};
chrome.runtime.onMessage.addListener((message) => {
  if (disconnected || message?.type !== "planb_capture_control") return;
  enabled = message.enabled === true;
  window.postMessage({ source: "planb-control", enabled }, location.origin);
  if (enabled) send({ type: "planb_ready" });
});
window.addEventListener("message", (event) => {
  const d = event.data;
  if (!enabled || event.source !== window || event.origin !== location.origin || !d || d.source !== "planb-tap") return;
  if (typeof d.url === "string" && typeof d.body === "string") {
    send({ type: "planb_captured", url: d.url, body: d.body, startedAt: d.startedAt });
  } else if (d.ready === true) {
    send({ type: "planb_ready" });
  } else if (d.stat === "seen") {
    send({ type: "planb_seen" });
  }
});
})();
