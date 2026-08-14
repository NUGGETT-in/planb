// isolated-world bridge: relays captures from the page tap to the service
// worker. the page world cannot reach chrome.runtime; this is the only path.

window.addEventListener("message", (event) => {
  const d = event.data;
  if (event.source !== window || !d || d.source !== "planb-tap") return;
  if (typeof d.url === "string" && typeof d.body === "string") {
    chrome.runtime.sendMessage({ type: "planb_captured", url: d.url, body: d.body });
  }
});
