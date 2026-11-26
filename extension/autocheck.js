// Automatic checks (pavan, 26 nov 2026, canon v3.3). The per-run click is
// replaced by the marketer's standing yes, asked once in the panel. Until they
// answer yes, nothing here sends anything: planbAutocheckOn() is the gate, and
// it reads an explicit true, never a default.
//
// What is sent is exactly what the run button sends: the drafts and templates
// this tab's own MoEngage dashboard already fetched. The check never reads the
// page, never calls MoEngage and never acts in it. Service-worker only; uses
// queue(), planbWebsiteSession() and the shared.js helpers from background.js.

const PLANB_AUTOCHECK_DELAY_MS = 2000; // let a draft's template responses land first
const autoTimers = new Map();
const autoRunning = new Set();
const autoPending = new Set();

async function planbAutocheckOn() {
  const got = await chrome.storage.local.get("autocheck");
  return got.autocheck === true;
}

async function planbAutocheckAsked() {
  const got = await chrome.storage.local.get("autocheck");
  return got.autocheck === true || got.autocheck === false;
}

function planbBadgeLine(tabId, line) {
  return chrome.tabs.sendMessage(tabId, { type: "planb_badge_verdict", tone: line.tone, text: line.text })
    .catch(() => {});
}

// Called after every draft or template capture. Re-arms a short timer, so a
// burst of responses from one page load is checked once, when it settles.
function planbScheduleAutocheck(tabId) {
  clearTimeout(autoTimers.get(tabId));
  autoTimers.set(tabId, setTimeout(() => {
    autoTimers.delete(tabId);
    planbAutocheck(tabId).catch((error) => console.warn("waffled autocheck:", error.message));
  }, PLANB_AUTOCHECK_DELAY_MS));
}

function planbCancelAutocheck(tabId) {
  clearTimeout(autoTimers.get(tabId));
  autoTimers.delete(tabId);
  autoPending.delete(tabId);
}

async function planbAutocheck(tabId) {
  if (!(await planbAutocheckOn())) return; // the consent gate. nothing above sends.
  if (autoRunning.has(tabId)) { autoPending.add(tabId); return; }
  const capKey = "cap_" + tabId, autoKey = "auto_" + tabId;
  const got = await chrome.storage.session.get([capKey, autoKey]);
  const list = got[capKey] || [];
  if (!planbNewestDraft(list)) return;
  const stamp = planbNewestCapture(list);
  if (got[autoKey] && got[autoKey].stamp === stamp) return; // already checked
  autoRunning.add(tabId);
  try {
    await planbBadgeLine(tabId, { tone: "busy", text: "Checking this campaign" });
    let session = await planbWebsiteSession();
    if (!session || !session.me.org_id) {
      await chrome.storage.session.set({ [autoKey]: { stamp, error: "sign in on the waffled website in this Chrome profile to check automatically" } });
      await planbBadgeLine(tabId, { tone: "note", text: "Sign in to Waffled to check" });
      return;
    }
    const settings = await chrome.storage.local.get("livelinks");
    const network = PLANB_CONFIG.networkChecksEnabled !== false && settings.livelinks !== false;
    const post = (current) => {
      const body = new FormData();
      body.append("file", new Blob([JSON.stringify(planbToHar(list))], { type: "application/json" }), "extension-capture.har");
      body.append("vendor", "moengage");
      if (network) body.append("network", "1");
      const headers = new Headers({ Authorization: "Bearer " + current.access_token, "X-Org-Id": current.me.org_id });
      return fetch(current.server + "/api/check", { method: "POST", body, headers, credentials: "omit",
        redirect: "error", signal: AbortSignal.timeout(90000) });
    };
    let response = await post(session);
    if (response.status === 401) {
      session = await planbWebsiteSession(true, session.access_token);
      if (!session || !session.me.org_id) throw new Error("your website session expired; sign in there to reconnect");
      response = await post(session);
    }
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(typeof detail.detail === "string" ? detail.detail : "server answered http " + response.status);
    }
    const result = await response.json();
    // A newer capture arrived while checking: its own timer will check it.
    // This run is still saved in history on the server.
    const now = (await chrome.storage.session.get(capKey))[capKey] || [];
    if (planbNewestCapture(now) !== stamp) return;
    await chrome.storage.session.set({ [autoKey]: { stamp, result, server: session.server,
      identity: session.me.email + ":" + session.me.org_id, at: Date.now() } });
    await planbBadgeLine(tabId, planbVerdictLine(result));
  } catch (error) {
    await chrome.storage.session.set({ [autoKey]: { stamp, error: error.message } });
    await planbBadgeLine(tabId, { tone: "note", text: "Could not check. Click for details" });
  } finally {
    autoRunning.delete(tabId);
    if (autoPending.delete(tabId)) planbScheduleAutocheck(tabId);
  }
}

// After a capture is buffered: check it, or ask once, or just say it was seen.
async function planbAfterCapture(tabId, isDraft) {
  if (await planbAutocheckOn()) { planbScheduleAutocheck(tabId); return; }
  if (!isDraft) return;
  if (!(await planbAutocheckAsked())) {
    await planbBadgeLine(tabId, { tone: "ask", text: "Check campaigns automatically? Click to choose" });
    return;
  }
  chrome.tabs.sendMessage(tabId, { type: "planb_badge_capture" }).catch(() => {});
}

// The panel's answer to the one-time question, or the on/off switch.
async function planbSetAutocheck(enabled, tabId) {
  await chrome.storage.local.set({ autocheck: enabled });
  if (enabled && Number.isInteger(tabId)) planbScheduleAutocheck(tabId);
  if (!enabled) {
    for (const id of autoTimers.keys()) planbCancelAutocheck(id);
    for (const tab of await chrome.tabs.query({ url: "*://*.moengage.com/*" })) {
      chrome.tabs.sendMessage(tab.id, { type: "planb_badge_reset" }).catch(() => {});
    }
  }
  return { autocheck: enabled };
}
