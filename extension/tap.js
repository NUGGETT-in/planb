// runs in the page's own world at document_start, registered only after the
// user clicks "start capture" (and unregistered on stop). it observes responses
// the dashboard itself requested - it never makes a request of its own, never
// modifies one, and never touches the dom. the url filter mirrors
// rulesets/moengage.json: the draft fetch and the whatsapp template metadata.

(() => {
  if (window.__planbTap) return;
  window.__planbTap = true;

  // the dashboard fetches with relative urls; the server's extraction filters by
  // host, so every captured url must be made absolute against the page.
  const absolute = (url) => { try { return new URL(url, location.href).href; } catch (e) { return String(url); } };
  const interesting = (url) =>
    /\/draft\/campaigns\/get\/|\/template_meta\/|\/campaigns\/inapp\/draft\//.test(String(url));
  const looksLikeApi = (url) => /moengage|\/v\d\//.test(String(url));
  const post = (msg) => window.postMessage(Object.assign({ source: "planb-tap" }, msg), "*");
  const capture = (url, body) => {
    if (typeof body === "string" && body.length > 0 && body.length < 2000000) {
      post({ url: absolute(url), body });
    }
  };
  const seen = (url) => { if (looksLikeApi(url)) post({ stat: "seen" }); };

  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const resp = await origFetch.apply(this, args);
    try {
      const url = typeof args[0] === "string" ? args[0] : (args[0] && args[0].url) || "";
      seen(url);
      if (interesting(url)) resp.clone().text().then((t) => capture(url, t)).catch(() => {});
    } catch (e) { /* observation must never break the page */ }
    return resp;
  };

  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    this.addEventListener("load", () => {
      try {
        seen(url);
        if (!interesting(url)) return;
        // responseType "json" forbids reading responseText - re-serialise instead
        if (this.responseType === "" || this.responseType === "text") {
          capture(String(url), this.responseText);
        } else if (this.responseType === "json" && this.response != null) {
          capture(String(url), JSON.stringify(this.response));
        }
      } catch (e) { /* never break the page */ }
    });
    return origOpen.call(this, method, url, ...rest);
  };

  post({ ready: true });
})();
