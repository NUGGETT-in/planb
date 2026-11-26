// MoEngage panel. Capture is automatic and local. Checking is a user click, or
// automatic once the marketer has said yes (the worker runs it, autocheck.js).
const el = (id) => document.getElementById(id);

// PLANB_SCRIPTS, PLANB_SCRIPT_IDS, MOENGAGE_TAB, the buffer rule and the
// freshness test all come from shared.js

let tabId = null;
let signedIn = false;
let accountIdentity = "";
let authVersion = 0;
let lastCaptureStamp = 0;
let resultStamp = 0;
let autocapture = PLANB_AUTOCAPTURE_DEFAULT;
// a check in flight - guards against a second click starting a second one.
let checking = false;
let selectedBriefId = "";
let selectedBriefName = "";
let sheetBusy = false;
let sheetPage = "";
let sheetVersion = 0;

async function loadSheets(more = false) {
  if (sheetBusy || !signedIn) return;
  const identity = accountIdentity, version = ++sheetVersion;
  el("sheet-status").textContent = "Loading your sheets...";
  try {
    const response = await planbAuthedFetch(currentServer(), "/api/google/sheets" +
      (more && sheetPage ? "?page_token=" + encodeURIComponent(sheetPage) : ""), {}, identity);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "could not load sheets. reconnect Google on the website");
    if (identity !== accountIdentity || version !== sheetVersion) return;
    const select = el("sheet-select");
    if (!more) {
      select.innerHTML = "";
      const empty = document.createElement("option");
      empty.value = ""; empty.textContent = "Choose a sheet"; select.appendChild(empty);
    }
    for (const file of data.files || []) {
      const option = document.createElement("option");
      option.value = file.id; option.textContent = file.name; select.appendChild(option);
    }
    sheetPage = data.next_page_token || "";
    el("sheet-more").hidden = !sheetPage;
    select.disabled = !data.connection?.connected;
    el("sheet-load").disabled = !data.connection?.connected || sheetBusy || checking;
    if (!selectedBriefId && data.snapshot) {
      selectedBriefId = data.snapshot.brief_id; selectedBriefName = data.snapshot.filename;
    }
    el("sheet-status").textContent = selectedBriefId
      ? "Using " + selectedBriefName + ". Pick another sheet to change it."
      : data.connection?.connected ? "Pick the sheet with your approved campaign details."
      : "Connect Google on the website, then come back and refresh.";
  } catch (error) {
    if (identity === accountIdentity && version === sheetVersion) el("sheet-status").textContent = error.message;
  }
}

el("sheet-refresh").addEventListener("click", () => loadSheets());
el("sheet-more").addEventListener("click", () => loadSheets(true));
el("sheet-connect").addEventListener("click", () => chrome.tabs.create({url: currentServer() + "/connections"}));
el("sheet-load").addEventListener("click", async () => {
  if (!signedIn || sheetBusy || checking) return;
  const id = el("sheet-select").value;
  if (!id) { el("sheet-status").textContent = "Choose a sheet first."; return; }
  const identity = accountIdentity, version = ++sheetVersion;
  sheetBusy = true; el("sheet-load").disabled = true;
  el("sheet-status").textContent = "Saving a copy of this sheet...";
  await refresh();
  try {
    const body = new FormData(); body.append("sheet_id", id);
    const response = await planbAuthedFetch(currentServer(), "/api/google/sheets/import", {method:"POST",body}, identity);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "could not import that sheet");
    if (identity !== accountIdentity || version !== sheetVersion) return;
    selectedBriefId = data.brief_id;
    selectedBriefName = data.filename;
    clearResult();
    el("sheet-status").textContent = "Using " + data.filename + " · " + data.campaigns + " campaigns. Check again to compare.";
  } catch (error) {
    if (identity === accountIdentity && version === sheetVersion) el("sheet-status").textContent = error.message;
    } finally {
      sheetBusy = false; el("sheet-load").disabled = !signedIn;
      if (identity !== accountIdentity && signedIn) await loadSheets();
      await refresh();
  }
});

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  return tab || null;
}

async function armed() {
  const scripts = await chrome.scripting.getRegisteredContentScripts();
  return scripts.some((s) => s.id === "planb-tap");
}

async function setCaptureState(enabled) {
  const reply = await chrome.runtime.sendMessage({ type: "planb_capture_setting", enabled });
  if (reply?.error) throw new Error(reply.error);
  autocapture = enabled;
  el("autocapture").checked = enabled;
}

async function captures() {
  if (tabId == null) return [];
  const got = await chrome.storage.session.get("cap_" + tabId);
  return got["cap_" + tabId] || [];
}

async function refresh() {
  const list = await captures();
  const meta = tabId == null ? {} :
    (await chrome.storage.session.get("meta_" + tabId))["meta_" + tabId] || {};
  const on = await armed();

  el("start").textContent = on ? "Pause" : "Resume";
  // capturing is capturing regardless of which control armed it, so this
  // button always reflects and can end it - it never sits disabled while
  // active. stopping it also turns the checkbox off (see the click handler),
  // so the two controls never disagree about whether capture is running.
  el("start").disabled = false;
  el("start").title = "";

  const draftAt = planbNewestDraft(list);
  let status, dotState;
  if (!on) {
    status = "Paused on MoEngage.";
    dotState = "";
  } else if (!meta.ready) {
    status = autocapture ? "Watching. Open or reload a campaign." : "Reload the campaign page so Waffled can see it.";
    dotState = "armed";
  } else {
    status = draftAt ? "Saved draft seen at " + new Date(draftAt).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
      : "Watching this tab.";
    dotState = "active";
  }
  el("capcount").textContent = meta.error || status;
  el("dot").className = "dot" + (dotState ? " " + dotState : "");
  const stamp = planbNewestCapture(list);
  if (resultStamp && stamp !== resultStamp && stamp !== lastCaptureStamp) {
    clearResult();
    sayFreshness("");
  }
  lastCaptureStamp = stamp;

  // no answer on screen: say what is happening instead, in the same shape.
  if (!resultStamp) {
    const auto = tabId == null ? null : (await chrome.storage.session.get("auto_" + tabId))["auto_" + tabId];
    const autoOn = el("autocheck").checked;
    // signed out: the sign-in card above already says it, once
    if (!signedIn) el("idle").hidden = true;
    else if (!on) setIdle("quiet", "Waffled is paused here", "Turn watching back on in settings to check campaigns.");
    else if (!draftAt) setIdle("quiet", "Save as draft to check",
      "Open a saved campaign, or save this one as a draft and reload the page. Waffled only reads saved drafts.");
    else if (checking) setIdle("busy", "Checking...", "Usually a few seconds.");
    else if (auto && auto.stamp === stamp && auto.error) setIdle("quiet", "Couldn't check. Try again", auto.error);
    else if (autoOn) setIdle("busy", "Checking...", "Usually a few seconds.");
    else setIdle("ask", "Ready to check", "Click Check now. Or let Waffled check for you, in settings.");
  }
  el("run").textContent = resultStamp ? "Check again" : "Check now";
  // Keep the CTA actionable when a prerequisite is missing: a click explains
  // what to do instead of leaving a disabled control with no explanation.
  el("run").disabled = checking || sheetBusy;
  el("run").title = !signedIn ? "Sign in on the Waffled website first"
    : !draftAt ? "Open a saved MoEngage campaign first" : "";
  el("clear").disabled = checking || !list.length;
  el("clear").hidden = !resultStamp;
  el("run").hidden = !signedIn;
}

// what the last check was told about its own freshness. a refresh that did not
// land must never be silent: the verdict would describe the campaign as it was
// when the screen opened, and nobody would know.
function sayFreshness(text) {
  const line = el("step");
  line.textContent = text || "";
  line.hidden = !text;
  line.className = "step" + (text && /^(could not|the draft changed)/i.test(text) ? " stale" : "");
}

// the answer on screen, and the view it came from. marking a finding
// intentional changes the view in place and redraws the headline from it.
let currentView = null;
let currentRun = { id: "", server: "" };

const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
const clock = (seconds) => seconds
  ? new Date(seconds * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "";

// what the panel says when there is no answer to show yet. one line, a dot,
// and a sentence under it: the same shape as an answer, so nothing jumps.
function setIdle(tone, text, sub) {
  el("idle").hidden = false;
  el("idle-line").className = "headline tone-" + tone;
  el("idle-text").textContent = text;
  el("idle-sub").textContent = sub || "";
}

function drawHeadline() {
  const head = planbHeadline(currentView);
  el("verdict").className = "headline tone-" + head.tone;
  el("headline-text").textContent = head.text;
  sayOutstanding(currentView);
  return head;
}

// the line under the answer. an empty list and a broken one look identical
// when both draw nothing, so it always says how much ran.
function sayOutstanding(view) {
  const line = el("outstanding");
  line.hidden = false;
  const parts = [];
  const passed = ((view && view.passed) || []).length;
  const marked = ((view && view.problems) || []).filter((p) => p.acknowledged).length;
  if (view && view.read && view.read.ok) {
    parts.push(passed ? plural(passed, "check", "checks") + " passed" : "No check passed");
  }
  if (marked) parts.push(marked + " marked intentional");
  const at = clock(view && view.checked_at);
  if (at) parts.push("checked " + at);
  line.textContent = parts.join(" · ");
}

// one problem: what is wrong, why it matters, where to fix it, and when it
// was checked. marking it intentional dims it and sinks it, never removes it.
function findingCard(f, problem, runId, server) {
  const p = problem || { title: f.message, why: "", where: "", strict: f.determinism !== "advisory",
    not_ready: "", acknowledged: !!f.acknowledged };
  const div = document.createElement("div");
  div.className = "finding" + (p.not_ready ? " notready" : !p.strict ? " advisory" : "")
    + (p.acknowledged ? " acknowledged" : "");
  div.dataset.rule = f.rule_id || "";
  const add = (cls, text, tag = "div") => {
    if (!text) return null;
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = text;
    div.appendChild(node);
    return node;
  };
  add("kind", p.not_ready ? "Not ready yet" : p.strict ? "To fix" : "Worth a look");
  add("ftitle", p.title || f.message);
  add("msg", p.why);
  add("where", p.where);
  const meta = document.createElement("div");
  meta.className = "fmeta";
  const when = document.createElement("span");
  when.textContent = clock(currentView && currentView.checked_at) ? "Checked " + clock(currentView.checked_at) : "";
  const mark = document.createElement("button");
  mark.className = "link mark";
  mark.textContent = p.acknowledged ? "Undo intentional" : "Mark as intentional";
  meta.appendChild(when);
  if (when.textContent) meta.appendChild(document.createTextNode("·"));
  meta.appendChild(mark);
  div.appendChild(meta);
  mark.addEventListener("click", () => acknowledge(div, mark, runId, server));
  return div;
}

function sinkAcknowledged() {
  const list = el("findings");
  [...list.children]
    .filter((card) => card.classList.contains("acknowledged"))
    .forEach((card) => list.appendChild(card));
}

async function acknowledge(card, button, runId, server) {
  if (!runId || !server) return;
  const acknowledged = !card.classList.contains("acknowledged");
  button.disabled = true;
  el("error").textContent = "";
  try {
    const body = new FormData();
    body.append("run_id", runId);
    body.append("rule_id", card.dataset.rule);
    body.append("acknowledged", acknowledged ? "1" : "0");
    const resp = await planbAuthedFetch(server, "/api/acknowledge", { method: "POST", body });
    if (!resp.ok) throw new Error("the server answered http " + resp.status);
    const result = await resp.json();
    card.classList.toggle("acknowledged", result.acknowledged);
    button.textContent = result.acknowledged ? "Undo intentional" : "Mark as intentional";
    for (const p of (currentView && currentView.problems) || []) {
      if (p.rule_id === card.dataset.rule) p.acknowledged = result.acknowledged;
    }
    sinkAcknowledged();
    drawHeadline();
    // the badge says the same thing as the panel. the worker writes it.
    chrome.runtime.sendMessage({ type: "planb_badge_refresh", tabId, view: currentView }).catch(() => {});
  } catch (problem) {
    // never show a state that was not saved
    el("error").textContent = "Could not save that: " + problem.message;
  }
  button.disabled = false;
}

function render(result, server) {
  // every run is already stored server-side; this link is the way back to it
  const link = el("viewrun");
  if (result.run_id && server) {
    link.dataset.url = server + "/runs/" + result.run_id;
    link.hidden = false;
  } else {
    link.hidden = true;
    delete link.dataset.url;
  }
  logResult(result);
  currentRun = { id: result.run_id || "", server };
  currentView = result.view || null;
  el("answer").hidden = false;
  el("idle").hidden = true;

  // with capture running unattended, say which campaign this answer is about:
  // it is the one line that catches a stale buffer before anyone acts on it
  const view = currentView || {};
  const name = view.campaign_name || (result.capture && result.capture.campaign_name) || "";
  const channel = view.channel || (result.capture && result.capture.channel) || "";
  el("which").textContent = [channel, name].filter(Boolean).join(" · ");
  el("which").hidden = false;
  drawHeadline();

  const read = view.read || { ok: false, why: "This server sent no readable answer.", todo: "Open the full report." };
  el("unread").hidden = read.ok;
  el("unread-why").textContent = read.why || "";
  el("unread-todo").textContent = read.todo || "";

  const problems = view.problems || [];
  el("findings").innerHTML = "";
  for (const f of result.findings || []) {
    const problem = problems.find((p) => p.rule_id === f.rule_id);
    el("findings").appendChild(findingCard(f, problem, result.run_id, server));
  }
  sinkAcknowledged();

  renderNotVerified(view);
  renderSummary(result.summary || []);
  // the answer is about the draft as last saved, never half-typed edits
  sayFreshness("This is your last saved draft. To check new edits, save them in MoEngage and reload the page.");

  const context = result.context || {};
  el("coverage").textContent = context.brief_matched
    ? "Compared with your sheet: " + (context.brief_filename || "campaign sheet") : "";
  el("coverage").hidden = !context.brief_matched;
}

// the three lists under the problems. couldn't check is open, because it is
// the one that keeps the answer from being a plain "good to go". passed and
// didn't apply are folded: true, quiet, one click away. nothing that could
// not run is ever dropped: every row the server sorted is drawn here.
function renderNotVerified(view) {
  const nv = el("notverified");
  nv.innerHTML = "";
  const group = (label, dot, rows, open) => {
    if (!rows.length) return;
    const details = document.createElement("details");
    details.className = "group";
    details.open = !!open;
    const head = document.createElement("summary");
    const mark = document.createElement("span");
    mark.className = "gdot " + dot;
    const title = document.createElement("span");
    title.textContent = label;
    const count = document.createElement("span");
    count.className = "count";
    count.textContent = String(rows.length);
    head.appendChild(mark); head.appendChild(title); head.appendChild(count);
    details.appendChild(head);
    for (const row of rows) {
      const item = document.createElement("div");
      item.className = "item";
      const name = document.createElement("span");
      name.className = "name";
      name.textContent = row.name;
      if (row.reason) {
        const why = document.createElement("span");
        why.className = "why";
        why.textContent = row.reason;
        name.appendChild(why);
      }
      item.appendChild(name);
      const action = ACTIONS[row.action];
      if (action) {
        const button = document.createElement("button");
        button.className = "link";
        button.textContent = action[0];
        button.addEventListener("click", action[1]);
        item.appendChild(button);
      }
      details.appendChild(item);
    }
    nv.appendChild(details);
  };
  if (!view) return;
  group("Couldn't check", "amber", view.couldnt_check || [], true);
  group(view.read && view.read.ok ? "Passed" : "What it could check", "green", view.passed || [], false);
  group("Didn't apply", "grey", view.didnt_apply || [], false);
}

// the fixes a "didn't apply" row can point at. each only opens something.
const ACTIONS = {
  connect_sheet: ["Connect a sheet", () => openSettings()],
  open_sheet: ["Open sheets", () => chrome.tabs.create({ url: currentServer() + "/connections" })],
  livelinks: ["Turn on", () => openSettings()],
  settings: ["Settings", () => chrome.tabs.create({ url: currentServer() + "/checks" })],
};

// the review list: everything captured, grouped by dashboard step, read-only.
function renderSummary(groups) {
  const summary = el("summary");
  summary.innerHTML = "";
  if (!groups.length) return;
  const details = document.createElement("details");
  details.className = "sumdetails";
  const head = document.createElement("summary");
  head.textContent = "What Waffled read from this campaign";
  details.appendChild(head);
  for (const g of groups) {
    const box = document.createElement("div");
    box.className = "sumgroup";
    const title = document.createElement("div");
    title.className = "sumtitle";
    const b = document.createElement("b");
    b.textContent = g.title;
    const where = document.createElement("span");
    where.textContent = g.where;
    title.appendChild(b); title.appendChild(where);
    box.appendChild(title);
    for (const r of g.rows) {
      const rowEl = document.createElement("div");
      rowEl.className = "sumrow" + (r.warn ? " warn" : "");
      const k = document.createElement("span"); k.className = "k"; k.textContent = r.label;
      const v = document.createElement("span"); v.className = "v"; v.textContent = r.value;
      rowEl.appendChild(k); rowEl.appendChild(v);
      box.appendChild(rowEl);
    }
    details.appendChild(box);
  }
  summary.appendChild(details);
}

// the whole answer also goes to the console, where it costs no room:
// right-click the panel and pick inspect to read it.
function logResult(result) {
  const findings = result.findings || [];
  const notVerified = result.not_verified || [];
  console.groupCollapsed(
    `waffled: ${result.verdict} · ${result.checks_run} check(s) · `
    + `${findings.length} finding(s) · ${notVerified.length} could not verify`);
  console.log("run", result.run_id || "(unsaved)", result.capture || {});
  if (findings.length) {
    console.log("findings");
    console.table(findings.map((f) => ({
      rule: f.rule_id, severity: f.severity, determinism: f.determinism,
      acknowledged: !!f.acknowledged, message: f.message,
    })));
  } else {
    console.log("findings: none. nothing to tick is not the same as nothing rendered.");
  }
  if (notVerified.length) {
    console.log("could not verify");
    console.table(notVerified.map((n) => ({ rule: n.rule_id, reason: n.reason })));
  }
  console.groupEnd();
}

function clearResult() {
  resultStamp = 0;
  currentView = null;
  currentRun = { id: "", server: "" };
  el("answer").hidden = true;
  el("which").textContent = "";
  el("viewrun").hidden = true;
  delete el("viewrun").dataset.url;
  el("findings").innerHTML = "";
  el("outstanding").textContent = "";
  el("notverified").innerHTML = "";
  el("summary").innerHTML = "";
  el("coverage").hidden = true;
}

function openSettings(open = true) {
  el("settings").hidden = !open;
  el("settings-toggle").setAttribute("aria-expanded", String(open));
  el("settings-toggle").textContent = open ? "Done" : "Settings";
}
el("settings-toggle").addEventListener("click", () => openSettings(el("settings").hidden));

el("start").addEventListener("click", async () => {
  el("error").textContent = "";
  el("start").disabled = true;
  try { await setCaptureState(!(await armed())); }
  catch (e) { el("error").textContent = "Could not change that: " + e.message; }
  await refresh();
});

el("clear").addEventListener("click", async () => {
  if (tabId != null) await chrome.storage.session.remove(["cap_" + tabId]);
  clearResult();
  sayFreshness("");
  await refresh();
});

el("run").addEventListener("click", async () => {
  if (checking || sheetBusy) return;
  if (!signedIn) {
    el("error").textContent = "Sign in on the Waffled website in this Chrome profile, then come back here.";
    return;
  }
  if (!planbNewestDraft(await captures())) {
    sayFreshness("Open a saved campaign first. New campaigns can be checked once saved as a draft.");
    return;
  }
  checking = true;
  el("run").disabled = true;
  el("error").textContent = "";
  clearResult();
  const checkingTab = tabId;
  const identity = accountIdentity;
  try {
    const tab = await activeTab();
    if (!tab || tab.id !== checkingTab || !MOENGAGE_TAB.test(tab.url || "")) {
      throw new Error("open this panel on the MoEngage tab you want to check");
    }
    sayFreshness("");
    await refresh();
    const list = await captures();
    const stamp = planbNewestCapture(list);
    if (!planbNewestDraft(list)) throw new Error("no campaign draft captured yet. open a saved campaign first");
    const server = currentServer();
    const body = new FormData();
    body.append("file", new Blob([JSON.stringify(planbToHar(list))], { type: "application/json" }), "extension-capture.har");
    body.append("vendor", "moengage");
    if (selectedBriefId) body.append("brief_id", selectedBriefId);
    if (el("livelinks").checked) body.append("network", "1");
    const response = await planbAuthedFetch(server, "/api/check", { method: "POST", body }, identity);
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(typeof detail.detail === "string" ? detail.detail : "server answered http " + response.status);
    }
    const result = await response.json();
    if (identity !== accountIdentity || !signedIn) return;
    if (stamp !== planbNewestCapture(await captures())) {
      sayFreshness("The draft changed while checking. Check again for the latest version.");
      return;
    }
    resultStamp = stamp;
    render(result, server);
  } catch (e) {
    el("error").textContent = "Couldn't check: " + e.message;
  } finally {
    checking = false;
    await refresh();
  }
});

// side panels don't reliably honour target="_blank"; open through the tabs api
el("viewrun").addEventListener("click", (event) => {
  event.preventDefault();
  const url = el("viewrun").dataset.url;
  if (url) chrome.tabs.create({ url });
});

// the one-time question and the switch. the worker owns the setting and
// the checking; the panel only records the marketer's answer.
async function setAutocheck(enabled) {
  const reply = await chrome.runtime.sendMessage({ type: "planb_autocheck_setting", enabled, tabId });
  if (reply?.error) throw new Error(reply.error);
}

function showAutocheck(value) {
  el("autocheck").checked = value === true;
  el("autocheck-ask").hidden = value === true || value === false;
}

for (const [id, enabled] of [["autocheck-yes", true], ["autocheck-no", false]]) {
  el(id).addEventListener("click", async () => {
    el("error").textContent = "";
    try { await setAutocheck(enabled); }
    catch (e) { el("error").textContent = "Could not save that: " + e.message; }
  });
}

el("autocheck").addEventListener("change", async () => {
  el("error").textContent = "";
  try { await setAutocheck(el("autocheck").checked); }
  catch (e) {
    el("error").textContent = "Could not save that: " + e.message;
    el("autocheck").checked = !el("autocheck").checked;
  }
});

// an automatic check's answer, drawn when it belongs to the newest capture and
// to the account this panel is signed in as. never drawn over a manual run.
let shownAutoAt = 0;
async function showAutoResult() {
  if (tabId == null || checking) return;
  const auto = (await chrome.storage.session.get("auto_" + tabId))["auto_" + tabId];
  if (!auto || auto.stamp !== planbNewestCapture(await captures())) return;
  if (auto.error) {
    await refresh(); // the idle line says it could not check, and why
    return;
  }
  if (!signedIn || auto.identity !== accountIdentity || auto.at === shownAutoAt) return;
  shownAutoAt = auto.at;
  el("error").textContent = "";
  sayFreshness("");
  resultStamp = auto.stamp;
  render(auto.result, auto.server);
}

el("autocapture").addEventListener("change", async () => {
  el("error").textContent = "";
  try { await setCaptureState(el("autocapture").checked); }
  catch (e) { el("error").textContent = "Could not change that: " + e.message; }
  await refresh();
});

function setSignedOut(message) {
  signedIn = false;
  accountIdentity = "";
  selectedBriefId = ""; selectedBriefName = ""; sheetPage = ""; ++sheetVersion;
  el("sheet-select").innerHTML = "";
  el("sheet-select").disabled = true; el("sheet-load").disabled = true;
  el("sheet-status").textContent = "Sign in to choose a sheet.";
  clearResult();
  el("loginview").hidden = false;
  el("sessionview").hidden = true;
  el("login-error").textContent = message || "Sign in on the Waffled website in this Chrome profile. Waffled uses that sign-in, so there is no second login.";
  el("run").disabled = checking || sheetBusy;
}

function setSignedIn(me) {
  const identity = me.email + ":" + me.org_id;
  const changed = identity !== accountIdentity;
    if (changed) {
      clearResult(); selectedBriefId = ""; selectedBriefName = ""; sheetPage = ""; ++sheetVersion;
      el("sheet-select").innerHTML = "";
      el("sheet-select").disabled = true; el("sheet-load").disabled = true;
      el("sheet-more").hidden = true;
      el("sheet-status").textContent = "Loading your sheets...";
    }
  accountIdentity = identity;
  signedIn = true;
  if (changed) loadSheets();
  el("loginview").hidden = true;
  el("sessionview").hidden = false;
  el("who-email").textContent = me.email;
  el("workspace-name").textContent = (me.orgs || []).find((org) => org.id === me.org_id)?.name || "";
  const select = el("org-select");
  select.innerHTML = "";
  for (const org of me.orgs || []) {
    const option = document.createElement("option");
    option.value = org.id;
    option.textContent = org.name;
    option.selected = org.id === me.org_id;
    select.appendChild(option);
  }
  select.hidden = (me.orgs || []).length < 2;
}

function currentServer() {
  return planbConfiguredServer(el("server").value.trim().replace(/\/+$/, ""));
}

async function bootAuth() {
  const version = ++authVersion;
  try {
    const session = await planbGetSession();
    if (version !== authVersion) return;
    if (!session) { setSignedOut(); return; }
    el("server").value = session.server;
    if (!session.me.org_id) {
      setSignedOut("Finish creating or joining a workspace on the Waffled website, then come back here.");
      return;
    }
    setSignedIn(session.me);
  } catch (error) {
    if (version === authVersion) setSignedOut("Could not connect: " + error.message + ". Check that the Waffled server is running.");
  } finally {
    if (version === authVersion) await refresh();
  }
}

// Website links are opened only on a click; the extension panel stays on MoEngage.
el("openweb").addEventListener("click", (event) => {
  event.preventDefault();
  chrome.tabs.create({ url: currentServer() + "/" });
});
el("reconnect").addEventListener("click", async () => {
  try {
    await bootAuth();
    if (signedIn) return;
    await chrome.tabs.create({ url: currentServer() + "/login" });
  } catch (error) {
    el("login-error").textContent = "Could not open sign-in: " + error.message;
  }
});
el("org-select").addEventListener("change", async () => {
  try {
    const reply = await chrome.runtime.sendMessage({ type: "planb_select_org", orgId: el("org-select").value });
    if (reply?.error) throw new Error(reply.error);
    await bootAuth();
  } catch (error) { el("error").textContent = error.message; }
});
el("server").addEventListener("change", async () => {
  try {
    await chrome.storage.local.set({ server: currentServer() });
    setSignedOut();
    await bootAuth();
  } catch (error) { setSignedOut(error.message); }
});
el("livelinks").addEventListener("change", () =>
  chrome.storage.local.set({ livelinks: el("livelinks").checked }));

let cookieTimer;
chrome.cookies.onChanged.addListener(({ cookie, cause }) => {
  if (!["sb-access-token", "sb-refresh-token", "sb-active-org"].includes(cookie.name) || cause === "overwrite") return;
  if (!PLANB_CONFIG.origins.some((origin) => new URL(origin).hostname === cookie.domain.replace(/^\./, ""))) return;
  clearTimeout(cookieTimer);
  cookieTimer = setTimeout(bootAuth, 200);
});
chrome.storage.session.onChanged.addListener((changes) => {
  if (changes["cap_" + tabId] || changes["meta_" + tabId]) refresh();
  if (changes["auto_" + tabId]?.newValue) showAutoResult();
});
chrome.storage.local.onChanged.addListener((changes) => {
  if (changes.autocheck) showAutocheck(changes.autocheck.newValue);
  if (changes.autocapture) {
    autocapture = changes.autocapture.newValue;
    el("autocapture").checked = autocapture;
    refresh();
  }
});
chrome.tabs.onActivated.addListener(async (info) => {
  if (info.tabId === tabId) { await refresh(); await bootAuth(); await loadSheets(); }
});

(async () => {
  const got = await chrome.storage.local.get(["server", "livelinks", "autocapture", "autocheck"]);
  showAutocheck(got.autocheck);
  try { el("server").value = planbConfiguredServer(got.server || PLANB_CONFIG.defaultServer); }
  catch (_) { el("server").value = PLANB_CONFIG.defaultServer; }
  el("server").readOnly = PLANB_CONFIG.origins.length === 1;
  // on by default since v0.2.6: most real campaigns had their link checks
  // "not verified" only because this box was off and tucked away. someone who
  // turned it off keeps it off. action links (unsubscribe, logout) are never
  // opened either way - see app/deeplinks.py.
  el("livelinks").checked = got.livelinks === undefined ? true : !!got.livelinks;
  const networkChecksEnabled = PLANB_CONFIG.networkChecksEnabled !== false;
  el("livelinks").disabled = !networkChecksEnabled;
  el("livelinks-status").hidden = networkChecksEnabled;
  if (!networkChecksEnabled) el("livelinks").checked = false;
  autocapture = got.autocapture === undefined ? PLANB_AUTOCAPTURE_DEFAULT : !!got.autocapture;
  el("autocapture").checked = autocapture;
  const bound = new URLSearchParams(window.location.search).get("tab");
  const tab = bound ? await chrome.tabs.get(Number(bound)) : await activeTab();
  if (!tab || !MOENGAGE_TAB.test(tab.url || "")) {
    el("mainui").hidden = true;
    setSignedOut("Waffled works on MoEngage tabs.");
    return;
  }
  tabId = tab.id;
  await refresh();
  await bootAuth();
  await showAutoResult();
})().catch((error) => setSignedOut(error.message));
