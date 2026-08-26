// isolated-world bridge: relays events from the page tap to the service
// worker. the page world cannot reach chrome.runtime; this is the only path.

window.addEventListener("message", (event) => {
  const d = event.data;
  if (event.source !== window || !d || d.source !== "planb-tap") return;
  if (typeof d.url === "string" && typeof d.body === "string") {
    chrome.runtime.sendMessage({ type: "planb_captured", url: d.url, body: d.body });
  } else if (d.ready === true) {
    chrome.runtime.sendMessage({ type: "planb_ready", href: String(d.href || "") });
  } else if (typeof d.nav === "string") {
    chrome.runtime.sendMessage({ type: "planb_nav", href: d.nav });
  } else if (d.stat === "seen") {
    chrome.runtime.sendMessage({ type: "planb_seen" });
  }
});
