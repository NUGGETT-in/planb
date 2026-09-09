// isolated-world bridge: relays events from the page tap to the service
// worker. the page world cannot reach chrome.runtime; this is the only path.

(() => {
if (window.__planbBridge) return;
window.__planbBridge = true;
let enabled = true;
const send = (message) => chrome.runtime.sendMessage(message).catch(() => {});
chrome.runtime.onMessage.addListener((message) => {
  if (message?.type !== "planb_capture_control") return;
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
