// MoEngage-only panel and passive capture lifecycle. No dashboard requests,
// navigation, reloads or persistent campaign data. Uploads happen on the run
// click, or automatically only after the marketer's explicit yes (autocheck.js).
importScripts("shared.js");
importScripts("session.js");
importScripts("autocheck.js");

chrome.sidePanel.setOptions({ enabled: false }).catch(console.warn);
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: false }).catch(console.warn);

async function autocaptureOn() {
  const got = await chrome.storage.local.get("autocapture");
  return got.autocapture === undefined ? PLANB_AUTOCAPTURE_DEFAULT : !!got.autocapture;
}

async function isArmed() {
  return (await chrome.scripting.getRegisteredContentScripts()).some((s) => s.id === "planb-tap");
}

async function configureTab(tab) {
  if (tab.id == null) return;
  const enabled = MOENGAGE_TAB.test(tab.url || "");
  await chrome.sidePanel.setOptions({ tabId: tab.id, enabled,
    ...(enabled ? { path: "panel.html?tab=" + tab.id } : {}) });
  if (enabled) await chrome.action.enable(tab.id);
  else await chrome.action.disable(tab.id);
}

async function injectTab(tab, enabled) {
  if (tab.id == null || !MOENGAGE_TAB.test(tab.url || "")) return;
  const target = { tabId: tab.id };
  await chrome.scripting.executeScript({ target, files: ["badge.js"] }).catch(() => {});
  if (enabled) {
    await chrome.scripting.executeScript({ target, files: ["bridge.js"] }).catch(() => {});
    await chrome.scripting.executeScript({ target, files: ["tap.js"], world: "MAIN" }).catch(() => {});
  }
  await chrome.tabs.sendMessage(tab.id, { type: "planb_capture_control", enabled }).catch(() => {});
  await chrome.tabs.sendMessage(tab.id, {
    type: enabled ? "planb_badge_armed" : "planb_badge_disarmed",
  }).catch(() => {});
}

let controls = Promise.resolve();
function setCapture(enabled) {
  controls = controls.catch(() => {}).then(async () => {
    await chrome.storage.local.set({ autocapture: enabled });
    const registered = await chrome.scripting.getRegisteredContentScripts();
    const ids = registered.filter((s) => PLANB_SCRIPT_IDS.includes(s.id)).map((s) => s.id);
    if (ids.length) await chrome.scripting.unregisterContentScripts({ ids });
    if (enabled) await chrome.scripting.registerContentScripts(
      PLANB_SCRIPTS.map((s) => ({ ...s, persistAcrossSessions: true })));
    for (const tab of await chrome.tabs.query({ url: "*://*.moengage.com/*" })) {
      await injectTab(tab, enabled);
    }
    return { enabled };
  });
  return controls;
}

async function reconcile() {
  if (await autocaptureOn()) {
    const registered = await chrome.scripting.getRegisteredContentScripts();
    const missing = PLANB_SCRIPTS.filter((s) => !registered.some((r) => r.id === s.id));
    if (missing.length) await chrome.scripting.registerContentScripts(
      missing.map((s) => ({ ...s, persistAcrossSessions: true })));
  } else {
    const ids = (await chrome.scripting.getRegisteredContentScripts())
      .filter((s) => PLANB_SCRIPT_IDS.includes(s.id)).map((s) => s.id);
    if (ids.length) await chrome.scripting.unregisterContentScripts({ ids });
  }
  const enabled = await isArmed();
  for (const tab of await chrome.tabs.query({})) {
    await configureTab(tab);
    await injectTab(tab, enabled);
  }
}

chrome.runtime.onStartup.addListener(() => reconcile().catch(console.warn));
chrome.runtime.onInstalled.addListener(async (details) => {
  // Remove the old independent extension login on upgrade. The website owns auth.
  await chrome.storage.local.remove(["sb_access_token", "sb_refresh_token", "sb_email", "sb_org_id"]);
  const old = await chrome.storage.local.get("server");
  if (details.previousVersion === "0.1.0" && old.server === "http://localhost:8321") {
    await chrome.storage.local.remove("server");
  }
  await reconcile().catch(console.warn);
});

let writes = Promise.resolve();
function queue(work) {
  writes = writes.then(work).catch((error) => console.warn("waffled capture:", error.message));
  return writes;
}

async function bump(tabId, patch) {
  const key = "meta_" + tabId;
  const meta = (await chrome.storage.session.get(key))[key] || { ready: false, seen: 0 };
  await chrome.storage.session.set({ [key]: { ...meta, ...patch(meta) } });
}

async function clearTab(tabId) {
  planbCancelAutocheck(tabId);
  await chrome.storage.session.remove(["cap_" + tabId, "meta_" + tabId, "auto_" + tabId]);
  await chrome.action.setBadgeText({ tabId, text: "" }).catch(() => {});
  await chrome.tabs.sendMessage(tabId, { type: "planb_badge_reset" }).catch(() => {});
}

chrome.tabs.onUpdated.addListener((tabId, info, tab) => {
  configureTab(tab).catch(console.warn);
  if (info.status === "loading" || info.url) {
    const navigatedAt = Date.now();
    queue(async () => {
      const targetCampaign = info.status !== "loading" && info.url && MOENGAGE_TAB.test(info.url) ? planbEditorCampaign(info.url) : null;
      if (targetCampaign) {
        const key = "cap_" + tabId;
        const got = await chrome.storage.session.get([key, "meta_" + tabId]);
        const list = got[key] || [];
        // Preserve a draft already captured for this route, including a fetch
        // that completed before Chrome reported the SPA URL change.
        if (list.some((e) => planbCampaignOf(e.url) === targetCampaign)) {
          await bump(tabId, () => ({ targetCampaign, navigatedAt: 0 }));
          return;
        }
        await clearTab(tabId);
        await bump(tabId, () => ({ targetCampaign, navigatedAt: 0,
          ready: !!got["meta_" + tabId]?.ready }));
        return;
      }
      await clearTab(tabId);
      if (MOENGAGE_TAB.test(tab.url || "")) await bump(tabId, () => ({ navigatedAt }));
    });
  }
  if (info.status === "complete" && MOENGAGE_TAB.test(tab.url || "")) {
    autocaptureOn().then((enabled) => injectTab(tab, enabled)).catch(console.warn);
  }
});
chrome.tabs.onRemoved.addListener((tabId) => queue(() => clearTab(tabId)));

chrome.action.onClicked.addListener((tab) => {
  // A synchronous guard keeps this open call within Chrome's user gesture.
  if (tab.id != null && MOENGAGE_TAB.test(tab.url || "")) {
    chrome.sidePanel.open({ tabId: tab.id }).catch(console.warn);
  }
});

function validCapture(msg) {
  if (typeof msg.url !== "string" || typeof msg.body !== "string" ||
      !msg.body.length || msg.body.length >= 2000000) return false;
  if (!MOENGAGE_TAB.test(msg.url) ||
      !/\/(?:draft\/campaigns\/get|campaigns\/inapp\/draft|template_meta)\//.test(msg.url)) return false;
  try { const body = JSON.parse(msg.body); return !!body && typeof body === "object"; }
  catch (_) { return false; }
}

async function bufferCapture(tabId, msg) {
  if (!(await isArmed()) || !validCapture(msg)) return;
  const key = "cap_" + tabId;
  const all = await chrome.storage.session.get(null);
  const targetCampaign = all["meta_" + tabId]?.targetCampaign;
  if (targetCampaign && planbCampaignOf(msg.url) && planbCampaignOf(msg.url) !== targetCampaign) {
    const currentTab = await chrome.tabs.get(tabId).catch(() => null);
    if (planbEditorCampaign(currentTab?.url) !== planbCampaignOf(msg.url)) return;
    await bump(tabId, () => ({targetCampaign: planbCampaignOf(msg.url), navigatedAt: 0}));
  }
  const startedAt = Number.isFinite(msg.startedAt) && msg.startedAt > 0 && msg.startedAt <= Date.now()
    ? msg.startedAt : Date.now();
  if (startedAt < (all["meta_" + tabId]?.navigatedAt || 0)) return;
  const at = Math.max(Date.now(), planbNewestCapture(all[key]) + 1);
  const list = planbAbsorb(all[key] || [], { url: msg.url, body: msg.body, at, startedAt }, PLANB_BUFFER_LIMIT);
  // Chrome session storage has a quota. Evict older tabs with an explicit
  // reason instead of silently losing all subsequent captures after it fills.
  let size = JSON.stringify(list).length * 2;
  if (size > 6000000) {
    await bump(tabId, () => ({ error: "capture is too large; clear it and reopen this campaign" }));
    return;
  }
  const others = Object.keys(all).filter((k) => k.startsWith("cap_") && k !== key)
    .sort((a, b) => planbNewestDraft(all[a]) - planbNewestDraft(all[b]));
  size += others.reduce((sum, k) => sum + JSON.stringify(all[k]).length * 2, 0);
  while (size > 6000000 && others.length) {
    const oldest = others.shift();
    size -= JSON.stringify(all[oldest]).length * 2;
    const evictedTab = Number(oldest.slice(4));
    await clearTab(evictedTab);
    await bump(evictedTab, () => ({ error: "older capture cleared to make room; reopen this campaign to capture it again" }));
  }
  await chrome.storage.session.set({ [key]: list });
  await bump(tabId, () => ({ error: "" }));
  await chrome.action.setBadgeBackgroundColor({ color: "#35644e" });
  await chrome.action.setBadgeText({ tabId, text: String(list.length) });
  await planbAfterCapture(tabId, !!planbCampaignOf(msg.url));
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg) return;
  // Only our own panel can obtain a website token or change capture settings.
  // A MoEngage content script/page cannot use these privileged commands.
  const panelUrl = chrome.runtime.getURL("panel.html");
  const fromPanel = !sender.tab && (sender.url === panelUrl || sender.url?.startsWith(panelUrl + "?"));
  if (fromPanel) {
    let task;
    if (msg.type === "planb_session") task = planbWebsiteSession(msg.forceRefresh === true, msg.previousAccess);
    if (msg.type === "planb_select_org") task = planbSelectOrg(msg.orgId);
    if (msg.type === "planb_capture_setting") task = setCapture(msg.enabled === true);
    if (msg.type === "planb_autocheck_setting") task = planbSetAutocheck(msg.enabled === true, msg.tabId);
    // the panel changed the answer on screen (a finding marked intentional).
    // the worker, not the panel, still writes the badge line, from the view.
    if (msg.type === "planb_badge_refresh" && Number.isInteger(msg.tabId) && msg.view) {
      task = planbBadgeLine(msg.tabId, planbVerdictLine({ view: msg.view }));
    }
    if (!task) return;
    task.then((session) => sendResponse({ session }), (error) => sendResponse({ error: error.message }));
    return true;
  }
  if (!sender.tab || sender.tab.id == null || sender.frameId !== 0 ||
      !MOENGAGE_TAB.test(sender.tab.url || "") ||
      (sender.documentLifecycle && sender.documentLifecycle !== "active")) return;
  const tabId = sender.tab.id;
  if (msg.type === "planb_badge_state") {
    Promise.all([isArmed(), chrome.storage.local.get("badgePlace")])
      .then(([armed, got]) => sendResponse({ armed, place: got.badgePlace || null }))
      .catch(() => sendResponse({ armed: false }));
    return true;
  }
  // where the marketer dragged the badge. only a side and a number are kept.
  if (msg.type === "planb_badge_place") {
    const side = msg.place && msg.place.side, bottom = Number(msg.place && msg.place.bottom);
    if ((side === "left" || side === "right") && Number.isFinite(bottom) && bottom >= 0 && bottom <= 10000) {
      chrome.storage.local.set({ badgePlace: { side, bottom: Math.round(bottom) } }).catch(() => {});
    }
  }
  if (msg.type === "planb_open_panel") chrome.sidePanel.open({ tabId }).catch(console.warn);
  if (msg.type === "planb_ready") queue(async () => {
    if (await isArmed()) await bump(tabId, () => ({ ready: true }));
  });
  if (msg.type === "planb_seen") queue(async () => {
    if (await isArmed()) await bump(tabId, (m) => ({ seen: (m.seen || 0) + 1 }));
  });
  if (msg.type === "planb_captured") queue(() => bufferCapture(tabId, msg));
});

chrome.storage.session.onChanged.addListener((changes) => {
  for (const key of Object.keys(changes)) {
    if (key.startsWith("cap_") && !changes[key].newValue) {
      chrome.action.setBadgeText({ tabId: Number(key.slice(4)), text: "" }).catch(() => {});
    }
  }
});
