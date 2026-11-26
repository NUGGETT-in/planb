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
//
// since 26 nov 2026 (canon v3.3) it may also show one line about a check: the
// one-time "check automatically?" question, "checking", or the answer the
// waffled server returned for the drafts the tap already captured. still never
// a read of the page: every word comes from the worker.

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
    .wrap { position: fixed; right: 20px; bottom: 88px; z-index: 2147483647;
      display: flex; align-items: center; cursor: pointer; user-select: none;
      touch-action: none; }
    .wrap.left { right: auto; left: 20px; flex-direction: row-reverse; }
    .wrap.left .pill { margin-right: 0; }
    .wrap.left.detected .pill { margin-left: 8px; }
    .wrap.dragging { cursor: grabbing; }
    .wrap.dragging .icon { transform: scale(1.08); }
    .icon { width: 40px; height: 40px; border-radius: 12px; background: #ea580c;
      box-shadow: 0 2px 8px rgba(0,0,0,.25); display: flex; align-items: center;
      justify-content: center; flex: none; opacity: .45;
      transition: opacity .2s ease, transform .15s ease; }
    .wrap.armed .icon { opacity: 1; }
    .icon img { width: 40px; height: 40px; border-radius: 12px; display: block; }
    .wrap:hover .icon { transform: scale(1.08); }
    .pill { max-width: 0; overflow: hidden; white-space: nowrap; background: #fff;
      color: #1f1d1a; font-size: 13px; font-weight: 500; line-height: 1; padding: 0;
      border-radius: 999px; margin-right: 0; opacity: 0; display: flex; align-items: center;
      gap: 8px; box-shadow: 0 1px 2px rgba(0,0,0,.06), 0 4px 14px rgba(0,0,0,.12);
      border: 1px solid #ebe8e3;
      transition: max-width .25s ease, padding .25s ease, margin-right .25s ease,
                  opacity .2s ease; }
    .wrap.detected .pill { max-width: 380px; padding: 10px 14px 10px 12px; margin-right: 8px;
      opacity: 1; }
    .dot { width: 8px; height: 8px; border-radius: 50%; flex: none; background: #c2410c; }
    .text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .wrap.tone-good .dot { background: #2f9e6b; }
    .wrap.tone-fix .dot { background: #d92d20; }
    .wrap.tone-wait .dot { background: #e0a100; }
    .wrap.tone-quiet .dot { background: #a8a29e; }
    .wrap.tone-ask .dot { background: #2f6fde; }
    .wrap.tone-busy .dot { background: transparent; border: 2px solid #e7e5e4;
      border-top-color: #78716c; width: 10px; height: 10px;
      animation: planb-spin .8s linear infinite; }
    @keyframes planb-spin { to { transform: rotate(360deg); } }
    @media (prefers-reduced-motion: reduce) { .wrap.tone-busy .dot { animation: none; } }
  `;

  const wrap = document.createElement("div");
  wrap.className = "wrap";
  wrap.innerHTML = '<div class="pill"><span class="dot"></span><span class="text"></span></div>'
    + '<div class="icon"><img alt="waffled"></div>';
  shadow.appendChild(style);
  shadow.appendChild(wrap);

  wrap.querySelector("img").src = chrome.runtime.getURL("icons/badge.png");
  const pill = wrap.querySelector(".pill");
  const line = wrap.querySelector(".text");

  // never claims a state it has not been told about. off (dim) until either
  // the load-time query or a live message says otherwise - never assumed on.
  let armed = false;
  const setArmed = (value) => {
    armed = value;
    wrap.classList.toggle("armed", armed);
    wrap.title = armed ? "Waffled is watching this tab. Click for details, drag to move"
                        : "Waffled is not watching. Click to open, drag to move";
  };
  setArmed(false);

  // idle -> detected -> idle. no polling: this only ever fires off a message.
  let collapseTimer = null;
  const TONES = ["tone-good", "tone-fix", "tone-wait", "tone-quiet", "tone-busy", "tone-ask"];
  const clearDetected = () => {
    clearTimeout(collapseTimer);
    wrap.classList.remove("detected", ...TONES);
  };
  const detect = () => {
    clearDetected();
    line.textContent = "Campaign found. Click to check it";
    wrap.classList.add("detected");
    collapseTimer = setTimeout(() => wrap.classList.remove("detected"), 6000);
  };
  // a check's line stays up until the next capture, reset or answer replaces it
  const showLine = (tone, text) => {
    if (typeof text !== "string" || !text) return;
    clearDetected();
    line.textContent = text.slice(0, 80);
    if (TONES.includes("tone-" + tone)) wrap.classList.add("tone-" + tone);
    wrap.classList.add("detected");
  };

  // where the badge sits. the marketer can drag it anywhere up or down either
  // edge, so it never covers a button they need (pavan, 26 nov 2026: it sat on
  // MoEngage's own "Next"). the spot is remembered by the worker, never in the
  // page's storage. the default sits above MoEngage's sticky footer.
  let place = { side: "right", bottom: 88 };
  const clampBottom = (value) => Math.max(8, Math.min(window.innerHeight - 56, Math.round(value)));
  const applyPlace = () => {
    wrap.classList.toggle("left", place.side === "left");
    wrap.style.bottom = clampBottom(place.bottom) + "px";
  };
  applyPlace();
  let drag = null;
  let suppressClick = false;
  wrap.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    drag = { x: event.clientX, y: event.clientY, bottom: clampBottom(place.bottom), moved: false };
    wrap.setPointerCapture(event.pointerId);
  });
  wrap.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 5) return;
    drag.moved = true;
    wrap.classList.add("dragging");
    wrap.style.bottom = clampBottom(drag.bottom - dy) + "px";
    wrap.classList.toggle("left", event.clientX < window.innerWidth / 2);
  });
  const endDrag = (event) => {
    if (!drag) return;
    const moved = drag.moved;
    if (moved) {
      place = { side: event.clientX < window.innerWidth / 2 ? "left" : "right",
                bottom: clampBottom(drag.bottom - (event.clientY - drag.y)) };
      applyPlace();
      suppressClick = true;
      Promise.resolve().then(() => chrome.runtime.sendMessage({ type: "planb_badge_place", place }))
        .catch(() => {});
    }
    wrap.classList.remove("dragging");
    drag = null;
  };
  wrap.addEventListener("pointerup", endDrag);
  wrap.addEventListener("pointercancel", endDrag);

  // content scripts cannot open the side panel directly; the worker does it,
  // gated the same as everything else it accepts, on a click a human made.
  // this never arms capture - it only ever opens the panel a human then acts in.
  wrap.addEventListener("click", async () => {
    if (suppressClick) { suppressClick = false; return; } // that was a drag
    try {
      await chrome.runtime.sendMessage({ type: "planb_open_panel" });
    } catch (_) {
      setArmed(false);
      clearTimeout(collapseTimer);
      line.textContent = "Save your draft, then reload this tab";
      wrap.title = "waffled could not connect. save your draft, then reload this tab once";
      wrap.classList.add("detected");
    }
  });

  chrome.runtime.onMessage.addListener((msg) => {
    if (!msg) return;
    if (msg.type === "planb_badge_capture") detect();
    if (msg.type === "planb_badge_verdict") showLine(msg.tone, msg.text);
    if (msg.type === "planb_badge_reset") clearDetected();
    if (msg.type === "planb_badge_armed") setArmed(true);
    if (msg.type === "planb_badge_disarmed") {
      setArmed(false);
      clearTimeout(collapseTimer);
      wrap.classList.remove("detected", ...TONES);
    }
  });

  // ask what this tab's real state already is - a fresh page load must not
  // sit dim for a tab that was armed before it loaded.
  Promise.resolve().then(() => chrome.runtime.sendMessage({ type: "planb_badge_state" }))
    .then((resp) => {
      if (resp && resp.armed) setArmed(true);
      if (resp && resp.place) { place = resp.place; applyPlace(); }
    })
    .catch(() => {});

  (document.body || document.documentElement).appendChild(host);
})();
