// MoEngage panel. Capture is automatic and local; checking is a user click.
const el = (id) => document.getElementById(id);

// finding field -> where to fix it in the dashboard. heuristic, additive.
const WHERE = [
  [/template/i, "fix in: the whatsapp template picker (content step)"],
  [/subject|title|body|message|content|subtitle/i, "fix in: the content step"],
  [/segment|audience|filters/i, "fix in: step 1, the audience selection"],
  [/bypass|dnd|frequency|ignore_fc|opt_in/i, "fix in: delivery controls on the last step"],
  [/link|url/i, "fix in: the links inside your content"],
];

// PLANB_SCRIPTS, PLANB_SCRIPT_IDS, MOENGAGE_TAB, the buffer rule and the
// freshness test all come from shared.js

// the brief checks. with no sheet attached all six report could_not_verify for
// the same one reason, so the panel said nothing six times over and the useful
// lines underneath scrolled away. counted into one line here, spelled out in
// full in the console.
const BRIEF_RULE = /^brief_/;

let tabId = null;
let signedIn = false;
let accountIdentity = "";
let authVersion = 0;
let lastCaptureStamp = 0;
let resultStamp = 0;
let autocapture = PLANB_AUTOCAPTURE_DEFAULT;
let autoreload = PLANB_AUTORELOAD_DEFAULT;
// a check in flight. the refresh waits on a storage write, and that same write
// redraws the panel - which would hand the button back mid-reload and let a
// second click start a second one.
let checking = false;
// the verdict of the check on screen. acknowledging redraws the outstanding
// line, and that line reads differently when there was nothing to tick.
let lastVerdict = "";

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

  el("start").textContent = on ? "pause capture" : "resume capture";
  // capturing is capturing regardless of which control armed it, so this
  // button always reflects and can end it - it never sits disabled while
  // active. stopping it also turns the checkbox off (see the click handler),
  // so the two controls never disagree about whether capture is running.
  el("start").disabled = false;
  el("start").title = "";

  let status, dotState;
  if (!on) {
    status = "capture paused. resume whenever you are ready.";
    dotState = "";
  } else if (!meta.ready) {
    status = autocapture
      ? "automatic capture is on. open or reload a campaign screen and it captures itself."
      : "armed. reload the campaign page (ctrl+r) so the observer loads with it.";
    dotState = "armed";
  } else {
    const at = planbNewestDraft(list);
    status = at ? "draft captured at " + new Date(at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
      : "watching this tab. open a saved campaign to capture its draft.";
    dotState = "active";
  }
  el("capcount").textContent = meta.error || status;
  el("dot").className = "dot" + (dotState ? " " + dotState : "");
  el("run").textContent = autoreload ? "refresh and run the checks" : "run the checks";
  // with autoreload on, clicking run is how a fresh capture gets made at all -
  // armed but nothing has matched yet (e.g. capture started mid-wizard, after
  // the draft already loaded once) is exactly the case the reload is for. gating
  // on list.length here locked that case out: nothing to check, no way to make
  // there be something to check, and the button stayed off the whole time.
  const canReloadIntoOne = on && autoreload;
  const stamp = planbNewestCapture(list);
  if (resultStamp && stamp !== resultStamp && stamp !== lastCaptureStamp) {
    clearResult();
    sayFreshness(stamp ? "a newer draft or template was captured. run the checks for an updated verdict." : "waiting for this campaign's draft.");
  }
  lastCaptureStamp = stamp;
  el("run").disabled = !signedIn || checking || (!planbNewestDraft(list) && !canReloadIntoOne);
  el("clear").disabled = checking || !list.length;
}

// what the last check was told about its own freshness. a refresh that did not
// land must never be silent: the verdict would describe the campaign as it was
// when the screen opened, and nobody would know.
function sayFreshness(text) {
  const line = el("step");
  line.textContent = text || "";
  line.hidden = !text;
  line.className = "step" + (text && text.indexOf("could not") === 0 ? " stale" : "");
}

// reload the campaign tab and wait for the dashboard to re-fetch its own draft.
// -> {ok, why}. never throws, never waits forever, and never claims a refresh
// it did not observe.
async function refreshCampaign() {
  const tab = await activeTab();
  if (!tab || tab.id !== tabId || !MOENGAGE_TAB.test(tab.url || "")) {
    return { ok: false, why: "the tab in front is not a moengage campaign screen" };
  }
  if (!(await armed())) {
    return { ok: false, why: "capture is off, so a reload would have been observed by nobody" };
  }
  tabId = tab.id;
  const key = "cap_" + tabId;
  const since = planbNewestDraft(await captures());

  return new Promise((resolve) => {
    let settled = false;
    const finish = (result) => {
      if (settled) return;
      settled = true;
      chrome.storage.session.onChanged.removeListener(watch);
      clearTimeout(timer);
      resolve(result);
    };
    // event-driven: the worker writes the capture, and that write wakes us.
    // nothing here polls the page or the dashboard.
    const watch = (changes) => {
      const list = changes[key] && changes[key].newValue;
      if (list && planbNewestDraft(list) > since) finish({ ok: true, why: "" });
    };
    const timer = setTimeout(
      () => finish({ ok: false, why: "the campaign screen did not load its draft again in time" }),
      PLANB_REFRESH_WAIT_MS);
    chrome.storage.session.onChanged.addListener(watch);
    chrome.tabs.reload(tabId).catch((error) => finish({ ok: false, why: error.message }));
  });
}

function toHar(list) {
  return {
    log: {
      version: "1.2",
      creator: { name: "plan B extension", version: "0.2.1" },
      entries: list.map((e) => ({
        request: { method: "GET", url: e.url, headers: [] },
        response: {
          status: 200, headers: [],
          content: { mimeType: "application/json", text: e.body, size: e.body.length },
        },
      })),
    },
  };
}

function whereFor(finding) {
  const field = (finding.evidence && finding.evidence.field) || "";
  for (const [pattern, hint] of WHERE) if (pattern.test(field)) return hint;
  return "";
}

// one finding as a checklist row. ticked means still to fix; unticking says the
// finding is deliberate, which sinks it to the bottom and greys it out. nothing
// is removed, and the verdict chip keeps saying what the rules found.
function findingCard(f, runId, server) {
  const div = document.createElement("div");
  div.className = "finding" + (f.acknowledged ? " acknowledged" : "");
  div.dataset.rule = f.rule_id || "";
  const where = whereFor(f);
  div.innerHTML = '<input class="tick" type="checkbox">'
    + '<div class="fbody">'
    + '<div class="findhead"><span class="chip"></span><span class="rulename"></span>'
    + '<span class="intentional">intentional</span></div>'
    + '<div class="msg"></div>' + (where ? '<div class="where"></div>' : "")
    + "</div>";

  const tick = div.querySelector(".tick");
  tick.checked = !f.acknowledged;
  tick.title = "untick if this one is deliberate";

  const chip = div.querySelector(".chip");
  chip.classList.add(f.severity || "medium");
  chip.textContent = f.determinism === "advisory" ? f.severity + " · advisory" : f.severity;
  div.querySelector(".rulename").textContent = f.display_name || (f.rule_id || "").replace(/_/g, " ");
  div.querySelector(".msg").textContent = f.message;
  if (where) div.querySelector(".where").textContent = where;

  tick.addEventListener("change", () => acknowledge(div, tick, runId, server));
  return div;
}

function sinkAcknowledged() {
  const list = el("findings");
  [...list.children]
    .filter((card) => card.classList.contains("acknowledged"))
    .forEach((card) => list.appendChild(card));
}

// an empty checklist and a broken one look identical when both draw nothing,
// which is how a panel that had no findings to show got reported as a panel
// whose checklist would not render. say which it is, always.
function sayOutstanding(outstanding, total, verdict) {
  const line = el("outstanding");
  line.hidden = false;
  if (!total) {
    line.textContent = verdict === "incomplete"
      ? "nothing to tick: not enough was captured to judge this campaign."
      : "nothing to tick: no rule found a problem with this campaign.";
    return;
  }
  const marked = (outstanding && outstanding.acknowledged_count) || 0;
  const live = outstanding ? outstanding.live_count : total;
  if (!marked) {
    line.textContent = total + (total === 1 ? " finding" : " findings") + " to fix.";
  } else if (!live) {
    line.textContent = "all " + marked + " marked intentional. nothing outstanding.";
  } else {
    line.textContent = live + " still to fix, " + marked + " marked intentional.";
  }
}

async function acknowledge(card, tick, runId, server) {
  if (!runId || !server) return;
  const acknowledged = !tick.checked;
  tick.disabled = true;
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
    sinkAcknowledged();
    sayOutstanding(result.outstanding, el("findings").children.length, lastVerdict);
  } catch (problem) {
    // never show a state that was not saved
    tick.checked = !tick.checked;
    el("error").textContent = "could not save that: " + problem.message;
  }
  tick.disabled = false;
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
  const verdict = el("verdict");
  const labels = {
    blocked_findings: ["blocked", "do not send - findings below"],
    advisory_only: ["advisory", "sendable, but read the notes below"],
    clean: ["clean", (result.not_verified || []).length ? "no findings in completed checks; review coverage below" : "all completed checks passed"],
    incomplete: ["incomplete", "not enough captured to judge - reload the campaign screen"],
  };
  lastVerdict = result.verdict;
  logResult(result);
  const [cls, text] = labels[result.verdict] || ["incomplete", result.verdict];
  const channel = (result.capture && result.capture.channel) || "";
  const name = (result.capture && result.capture.campaign_name) || "";
  verdict.className = "verdict " + cls;
  verdict.textContent = (channel ? channel + " campaign · " : "")
    + `${text} (${result.checks_run} check${result.checks_run === 1 ? "" : "s"}, `
    + `${result.duration_ms} ms)`;
  // with capture running unattended, say which campaign this verdict is about:
  // it is the one line that catches a stale buffer before anyone acts on it
  const which = el("which");
  which.textContent = name ? "checked: " + name : "";
  which.hidden = !name;

  el("findings").innerHTML = "";
  for (const f of result.findings || []) {
    const custom = (result.context?.custom_checks || []).find((check) => check.rule_id === f.rule_id);
    el("findings").appendChild(findingCard({ ...f, display_name: custom?.name }, result.run_id, server));
  }
  sinkAcknowledged();
  sayOutstanding(result.outstanding, (result.findings || []).length, result.verdict);

  // the review list: everything captured, grouped by dashboard step, read-only.
  // the marketer eyeballs the whole campaign here and knows where to change what.
  const summary = el("summary");
  summary.innerHTML = "";
  if ((result.summary || []).length) {
    // collapsed by default: this is the whole captured campaign, read-only and
    // often long, sitting under the verdict and findings that actually need
    // acting on. a native disclosure keeps it one click away without
    // competing with them for space every time the panel renders.
    const details = document.createElement("details");
    details.className = "sumdetails";
    const head = document.createElement("summary");
    head.className = "sumhead";
    head.textContent = "campaign review - what we captured, and where to change it";
    details.appendChild(head);
    for (const g of result.summary) {
      const box = document.createElement("div");
      box.className = "sumgroup";
      const title = document.createElement("div");
      title.className = "sumtitle";
      title.innerHTML = "<b></b><span></span>";
      title.querySelector("b").textContent = g.title;
      title.querySelector("span").textContent = g.where;
      box.appendChild(title);
      for (const r of g.rows) {
        const rowEl = document.createElement("div");
        rowEl.className = "sumrow" + (r.warn ? " warn" : "");
        rowEl.innerHTML = '<span class="k"></span><span class="v"></span>';
        rowEl.querySelector(".k").textContent = r.label;
        rowEl.querySelector(".v").textContent = r.value;
        box.appendChild(rowEl);
      }
      details.appendChild(box);
    }
    summary.appendChild(details);
  }

  renderNotVerified(result.not_verified || []);
  const context = result.context || {};
  const custom = context.custom_checks || [];
  el("coverage").textContent = (context.brief_matched ? "matched sheet: " + (context.brief_filename || "campaign brief")
    : "no matching brief yet; connect or select the sheet on the website")
    + (custom.length ? " · " + custom.filter((c) => c.status === "passed").length + "/" + custom.length + " custom checks passed" : "");
  el("coverage").hidden = false;
}

// the checks that could not run.
//
// the six brief checks all report the same one reason when no sheet is
// attached, so the panel repeated a single sentence six times and pushed
// everything else out of a strip 320px wide. they are counted into one line
// here and printed in full to the console.
//
// counted, not dropped: a check that could not run may get quieter, never
// silent. the number stays on screen, the run page still lists every one, and
// the console carries the detail for anyone who wants it.
function renderNotVerified(list) {
  const nv = el("notverified");
  nv.innerHTML = "";
  if (!list.length) return;

  const head = document.createElement("div");
  head.className = "nv-head";
  head.textContent = "could not verify";
  nv.appendChild(head);

  const say = (text) => {
    const line = document.createElement("div");
    line.className = "nv";
    line.textContent = text;
    nv.appendChild(line);
  };

  const briefs = list.filter((item) => BRIEF_RULE.test(item.rule_id || ""));
  for (const item of list) {
    if (!BRIEF_RULE.test(item.rule_id || "")) {
      say((item.rule_id || "").startsWith("custom_") ? item.reason : `${item.rule_id}: ${item.reason}`);
    }
  }
  const reasons = new Map();
  for (const brief of briefs) reasons.set(brief.reason, (reasons.get(brief.reason) || 0) + 1);
  for (const [reason, count] of reasons) {
    const label = reason.startsWith("no brief is attached") ? "no matching brief is attached. open the full report to select one." : reason;
    say(`${count} brief check${count === 1 ? "" : "s"}: ${label}`);
  }
}

// the panel is a narrow strip and every line competes for it. the whole answer
// goes to the console, where it costs no room: right-click the panel and pick
// inspect to read it.
function logResult(result) {
  const findings = result.findings || [];
  const notVerified = result.not_verified || [];
  console.groupCollapsed(
    `plan B: ${result.verdict} · ${result.checks_run} check(s) · `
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
  el("verdict").className = "verdict";
  el("which").hidden = true;
  el("which").textContent = "";
  el("viewrun").hidden = true;
  delete el("viewrun").dataset.url;
  el("findings").innerHTML = "";
  el("outstanding").hidden = true;
  el("notverified").innerHTML = "";
  el("summary").innerHTML = "";
  el("coverage").hidden = true;
}

el("start").addEventListener("click", async () => {
  el("error").textContent = "";
  el("start").disabled = true;
  try { await setCaptureState(!(await armed())); }
  catch (e) { el("error").textContent = "could not change capture: " + e.message; }
  await refresh();
});

el("clear").addEventListener("click", async () => {
  if (tabId != null) await chrome.storage.session.remove(["cap_" + tabId]);
  clearResult();
  sayFreshness("");
  await refresh();
});

el("run").addEventListener("click", async () => {
  if (checking || !signedIn) return;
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
    if (autoreload) {
      sayFreshness("reloading your saved campaign draft...");
      const outcome = await refreshCampaign();
      if (!outcome.ok) {
        sayFreshness("could not refresh - " + outcome.why + ". no check was submitted.");
        return;
      }
      sayFreshness("refreshed: the dashboard loaded its saved draft just now.");
    } else {
      sayFreshness("checking the captured draft. save changes in MoEngage and reload there before checking edits.");
    }
    const list = await captures();
    const stamp = planbNewestCapture(list);
    if (!planbNewestDraft(list)) throw new Error("no campaign draft captured yet. open a saved campaign first");
    const server = currentServer();
    const body = new FormData();
    body.append("file", new Blob([JSON.stringify(toHar(list))], { type: "application/json" }), "extension-capture.har");
    body.append("vendor", "moengage");
    if (el("livelinks").checked) body.append("network", "1");
    const response = await planbAuthedFetch(server, "/api/check", { method: "POST", body }, identity);
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(typeof detail.detail === "string" ? detail.detail : "server answered http " + response.status);
    }
    const result = await response.json();
    if (identity !== accountIdentity || !signedIn) return;
    if (stamp !== planbNewestCapture(await captures())) {
      sayFreshness("the draft changed while checking. that run is saved in history; check the latest capture now.");
      return;
    }
    resultStamp = stamp;
    render(result, server);
  } catch (e) {
    el("error").textContent = "check failed: " + e.message;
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

el("autocapture").addEventListener("change", async () => {
  el("error").textContent = "";
  try { await setCaptureState(el("autocapture").checked); }
  catch (e) { el("error").textContent = "could not change capture: " + e.message; }
  await refresh();
});

el("autoreload").addEventListener("change", async () => {
  autoreload = el("autoreload").checked;
  await chrome.storage.local.set({ autoreload });
  sayFreshness("");
  await refresh();
});

function setSignedOut(message) {
  signedIn = false;
  accountIdentity = "";
  clearResult();
  el("loginview").hidden = false;
  el("sessionview").hidden = true;
  el("login-error").textContent = message || "sign in on the planB website in this Chrome profile. this panel will connect automatically.";
  el("run").disabled = true;
}

function setSignedIn(me) {
  const identity = me.email + ":" + me.org_id;
  if (identity !== accountIdentity) clearResult();
  accountIdentity = identity;
  signedIn = true;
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
  return el("server").value.trim().replace(/\/+$/, "");
}

async function bootAuth() {
  const version = ++authVersion;
  try {
    const session = await planbGetSession();
    if (version !== authVersion) return;
    if (!session) { setSignedOut(); return; }
    el("server").value = session.server;
    if (!session.me.org_id) {
      setSignedOut("finish creating or joining a workspace on the planB website. then return here; no second login is needed.");
      return;
    }
    setSignedIn(session.me);
  } catch (error) {
    if (version === authVersion) setSignedOut("could not connect: " + error.message + ". check that the planB server is running.");
  } finally {
    if (version === authVersion) await refresh();
  }
}

// Website links are opened only on a click; the extension panel stays on MoEngage.
el("openweb").addEventListener("click", (event) => {
  event.preventDefault();
  chrome.tabs.create({ url: currentServer() + "/" });
});
el("reconnect").addEventListener("click", bootAuth);
el("org-select").addEventListener("change", async () => {
  try {
    const reply = await chrome.runtime.sendMessage({ type: "planb_select_org", orgId: el("org-select").value });
    if (reply?.error) throw new Error(reply.error);
    await bootAuth();
  } catch (error) { el("error").textContent = error.message; }
});
el("server").addEventListener("change", async () => {
  await chrome.storage.local.set({ server: currentServer() });
  setSignedOut();
  await bootAuth();
});
el("livelinks").addEventListener("change", () =>
  chrome.storage.local.set({ livelinks: el("livelinks").checked }));

let cookieTimer;
chrome.cookies.onChanged.addListener(({ cookie, cause }) => {
  if (!["sb-access-token", "sb-refresh-token", "sb-active-org"].includes(cookie.name) || cause === "overwrite") return;
  if (!["localhost", "127.0.0.1"].includes(cookie.domain.replace(/^\./, ""))) return;
  clearTimeout(cookieTimer);
  cookieTimer = setTimeout(bootAuth, 200);
});
chrome.storage.session.onChanged.addListener((changes) => {
  if (changes["cap_" + tabId] || changes["meta_" + tabId]) refresh();
});
chrome.storage.local.onChanged.addListener((changes) => {
  if (changes.autocapture) {
    autocapture = changes.autocapture.newValue;
    el("autocapture").checked = autocapture;
    refresh();
  }
});
chrome.tabs.onActivated.addListener((info) => {
  if (info.tabId === tabId) { refresh(); bootAuth(); }
});

(async () => {
  const got = await chrome.storage.local.get(["server", "livelinks", "autocapture", "autoreload"]);
  if (got.server) el("server").value = got.server;
  el("livelinks").checked = !!got.livelinks;
  autocapture = got.autocapture === undefined ? PLANB_AUTOCAPTURE_DEFAULT : !!got.autocapture;
  el("autocapture").checked = autocapture;
  autoreload = got.autoreload === undefined ? PLANB_AUTORELOAD_DEFAULT : !!got.autoreload;
  el("autoreload").checked = autoreload;
  const bound = new URLSearchParams(window.location.search).get("tab");
  const tab = bound ? await chrome.tabs.get(Number(bound)) : await activeTab();
  if (!tab || !MOENGAGE_TAB.test(tab.url || "")) {
    el("mainui").hidden = true;
    setSignedOut("planB is available on MoEngage tabs.");
    return;
  }
  tabId = tab.id;
  await refresh();
  await bootAuth();
})().catch((error) => setSignedOut(error.message));
