// the on-page presence: a shadow-dom isolated icon, declared as a static
// content script (manifest.json) so it is on every moengage tab whether or
// not that tab's observer is armed. this is the one exception to "no
// injected ui, no reading rendered content" (CLAUDE.md, 27 aug 2026), and it
// is written to stay exactly as narrow as that exception: it renders its own
// overlay and nothing else. it never reads the host page - no innerText, no
// querying page-owned elements, no cookies or storage - never issues a
// request, and never navigates.
//
// being visible is not being armed. the badge cannot arm capture and cannot
// itself observe anything - a click only ever opens the panel, where the
// capture controls can pause or resume the automatic V1 observer.
// what it may honestly do is say, in colour, whether that tab is being
// watched right now, and, on a capture, that "campaign detected" is never a
// new read: it rides the same signal that already drives the toolbar badge
// count, from inside background.js's real capture handler.

(() => {
  if (window.__planbBadge) return;
  window.__planbBadge = true;

  const HOST_ID = "planb-badge-host";
  // An extension update invalidates its old content script but leaves its own
  // DOM host behind. Replace that inert badge when Chrome injects the new one.
  const existing = document.getElementById(HOST_ID);
  if (existing) existing.remove();

  const host = document.createElement("div");
  host.id = HOST_ID;
  // closed: page script cannot reach in via host.shadowRoot either
  const shadow = host.attachShadow({ mode: "closed" });

  const style = document.createElement("style");
  style.textContent = `
    :host, .wrap, .wrap * { all: initial; box-sizing: border-box;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
    .wrap { position: fixed; right: 20px; bottom: 20px; z-index: 2147483647;
      display: flex; align-items: center; cursor: pointer; user-select: none; }
    .icon { width: 40px; height: 40px; border-radius: 12px; background: #923c68;
      box-shadow: 0 2px 8px rgba(0,0,0,.25); display: flex; align-items: center;
      justify-content: center; flex: none; opacity: .45;
      transition: opacity .2s ease, transform .15s ease; }
    .wrap.armed .icon { opacity: 1; }
    .icon img { width: 40px; height: 40px; border-radius: 12px; display: block; }
    .wrap:hover .icon { transform: scale(1.08); }
    .pill { max-width: 0; overflow: hidden; white-space: nowrap; background: #923c68;
      color: #fff; font-size: 13px; line-height: 1; padding: 0; border-radius: 16px;
      margin-right: 0; opacity: 0;
      transition: max-width .25s ease, padding .25s ease, margin-right .25s ease,
                  opacity .2s ease; }
    .wrap.detected .pill { max-width: 260px; padding: 10px 14px; margin-right: 8px;
      opacity: 1; }
  `;

  const wrap = document.createElement("div");
  wrap.className = "wrap";
  wrap.innerHTML = '<div class="pill"></div><div class="icon"><img alt="waffled"></div>';
  shadow.appendChild(style);
  shadow.appendChild(wrap);

  wrap.querySelector("img").src = chrome.runtime.getURL("icons/badge.png");
  const pill = wrap.querySelector(".pill");

  // never claims a state it has not been told about. off (dim) until either
  // the load-time query or a live message says otherwise - never assumed on.
  let armed = false;
  const setArmed = (value) => {
    armed = value;
    wrap.classList.toggle("armed", armed);
    wrap.title = armed ? "waffled - watching this tab. click for insights"
                        : "waffled - not watching. click to start a capture";
  };
  setArmed(false);

  // idle -> detected -> idle. no polling: this only ever fires off a message.
  let collapseTimer = null;
  const detect = () => {
    pill.textContent = "campaign detected - click for insights";
    wrap.classList.add("detected");
    clearTimeout(collapseTimer);
    collapseTimer = setTimeout(() => wrap.classList.remove("detected"), 6000);
  };

  // content scripts cannot open the side panel directly; the worker does it,
  // gated the same as everything else it accepts, on a click a human made.
  // this never arms capture - it only ever opens the panel a human then acts in.
  wrap.addEventListener("click", () => {
    // the extension was reloaded (common while it is being worked on) is the
    // one way this can fail silently: the tab still has the old content
    // script, whose connection to the worker is gone, and nothing on screen
    // says so unless this is logged. never claims the click did nothing when
    // it might just be unreachable - the console says which.
    chrome.runtime.sendMessage({ type: "planb_open_panel" }).catch((error) => {
      console.warn("waffled: could not reach the extension -",
                   error && error.message,
                   "- if the extension was just reloaded, reload this page once.");
    });
  });

  chrome.runtime.onMessage.addListener((msg) => {
    if (!msg) return;
    if (msg.type === "planb_badge_capture") detect();
    if (msg.type === "planb_badge_reset") wrap.classList.remove("detected");
    if (msg.type === "planb_badge_armed") setArmed(true);
    if (msg.type === "planb_badge_disarmed") {
      setArmed(false);
      wrap.classList.remove("detected");
      clearTimeout(collapseTimer);
    }
  });

  // ask what this tab's real state already is - a fresh page load must not
  // sit dim for a tab that was armed before it loaded.
  chrome.runtime.sendMessage({ type: "planb_badge_state" })
    .then((resp) => { if (resp && resp.armed) setArmed(true); })
    .catch(() => {});

  (document.body || document.documentElement).appendChild(host);
})();
