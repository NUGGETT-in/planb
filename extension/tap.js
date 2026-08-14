// runs in the page's own world, injected only after the user clicks "start
// capture". it observes responses the dashboard itself requested - it never
// makes a request of its own, never modifies one, and never touches the dom.
// the url filter mirrors rulesets/moengage.json: the draft fetch and the
// whatsapp template metadata.

(() => {
  if (window.__planbTap) return;
  window.__planbTap = true;

  const interesting = (url) => /\/draft\/campaigns\/get\/|\/template_meta\//.test(String(url));
  const post = (url, body) => {
    if (typeof body === "string" && body.length > 0 && body.length < 2000000) {
      window.postMessage({ source: "planb-tap", url: String(url), body }, "*");
    }
  };

  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const resp = await origFetch.apply(this, args);
    try {
      const url = typeof args[0] === "string" ? args[0] : (args[0] && args[0].url) || "";
      if (interesting(url)) resp.clone().text().then((t) => post(url, t)).catch(() => {});
    } catch (e) { /* observation must never break the page */ }
    return resp;
  };

  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    if (interesting(url)) {
      this.addEventListener("load", () => {
        try {
          if (typeof this.responseText === "string") post(String(url), this.responseText);
        } catch (e) { /* cross-type responses: ignore */ }
      });
    }
    return origOpen.call(this, method, url, ...rest);
  };

  window.postMessage({ source: "planb-tap", ready: true }, "*");
})();
