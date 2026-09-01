// the panel: arm capture as content scripts on moengage tabs so the observer
// survives reloads - the draft json loads while the page boots, so
// document_start registration is the only timing that works. captures are
// packaged as a synthetic HAR and sent to the plan B server's existing
// /api/check - the same pipeline the manual upload uses, byte for byte.
//
// arming happens two ways, both starting with a human. "start capture" arms
// this browser session only. the automatic-capture toggle arms until it is
// turned off, so opening a campaign screen is enough and there is nothing to
// click first. running the checks is still a click either way: nothing leaves
// the browser on its own.
//
// the on-page badge (badge.js) is visible on every moengage tab regardless of
// arming - see CLAUDE.md's 27 aug 2026 entries for the exception that permits
// it - so arming here does not inject or remove it. what changes on arm/disarm
// is only its colour: broadcastArmState() below tells every open moengage tab
// live, and background.js answers the same question for a tab that loads
// later. it turns "campaign detected" when a capture lands and opens this
// panel on a click, but it never arms capture itself.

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

async function disarm() {
  await chrome.scripting.unregisterContentScripts({ ids: PLANB_SCRIPT_IDS }).catch(() => {});
}

// persist = survive a browser restart, which is what automatic capture means.
// a hand-armed session stays session-only, exactly as it always did.
async function arm(persist) {
  if (await armed()) await disarm();
  await chrome.scripting.registerContentScripts(
    PLANB_SCRIPTS.map((s) => Object.assign({}, s, { persistAcrossSessions: persist })));
}

// the observer loads with a page, so pages already open when capture is armed
// would otherwise need a reload. inject into them once, now.
//
// the url filter in the query below is a convenience, not the guard: chrome
// documents it as ignored when the permissions do not back it, which would hand
// us every tab. we also hold localhost host permission, so an unchecked loop
// could tap the plan B site itself. MOENGAGE_TAB, from shared.js, is the test
// that actually keeps us on moengage - the worker applies the same one.
async function injectOpenTabs() {
  let tabs = [];
  try {
    tabs = await chrome.tabs.query({ url: "*://*.moengage.com/*" });
  } catch (e) { return; }
  for (const tab of tabs) {
    if (tab.id == null || !MOENGAGE_TAB.test(tab.url || "")) continue;
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["bridge.js"] })
      .catch(() => {});
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["tap.js"],
                                           world: "MAIN" }).catch(() => {});
  }
}

// the badge is on every moengage tab regardless of arming (CLAUDE.md, 27 aug
// 2026), so arm()/disarm() cannot turn it on or off - only tell it what
// colour to be. every open moengage tab hears this live; a tab that loads
// later asks background.js itself (planb_badge_state) and gets the true
// answer without needing this broadcast at all.
async function broadcastArmState(isArmed) {
  let tabs = [];
  try {
    tabs = await chrome.tabs.query({ url: "*://*.moengage.com/*" });
  } catch (e) { return; }
  const type = isArmed ? "planb_badge_armed" : "planb_badge_disarmed";
  for (const tab of tabs) {
    if (tab.id == null || !MOENGAGE_TAB.test(tab.url || "")) continue;
    chrome.tabs.sendMessage(tab.id, { type }).catch(() => {});
  }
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

  el("start").textContent = on ? "stop capturing" : "start capture";
  // capturing is capturing regardless of which control armed it, so this
  // button always reflects and can end it - it never sits disabled while
  // active. stopping it also turns the checkbox off (see the click handler),
  // so the two controls never disagree about whether capture is running.
  el("start").disabled = false;
  el("start").title = "";

  let status, dotState;
  if (!on) {
    status = "capture is off. click start, then reload the campaign page (ctrl+r).";
    dotState = "";
  } else if (!meta.ready) {
    status = autocapture
      ? "automatic capture is on. open or reload a campaign screen and it captures itself."
      : "armed. reload the campaign page (ctrl+r) so the observer loads with it.";
    dotState = "armed";
  } else {
    status = `observer active · saw ${meta.seen || 0} dashboard call(s) · captured ${list.length}.`;
    if (meta.seen > 0 && !list.length) {
      status += " none matched the draft filter yet - open the campaign's edit screen.";
    }
    dotState = "active";
  }
  el("capcount").textContent = status;
  el("dot").className = "dot" + (dotState ? " " + dotState : "");
  el("run").textContent = autoreload ? "refresh and run the checks" : "run the checks";
  // with autoreload on, clicking run is how a fresh capture gets made at all -
  // armed but nothing has matched yet (e.g. capture started mid-wizard, after
  // the draft already loaded once) is exactly the case the reload is for. gating
  // on list.length here locked that case out: nothing to check, no way to make
  // there be something to check, and the button stayed off the whole time.
  const canReloadIntoOne = on && autoreload;
  el("run").disabled = checking || (!list.length && !canReloadIntoOne);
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
  if (!tab || tab.id == null || !MOENGAGE_TAB.test(tab.url || "")) {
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
    chrome.tabs.reload(tabId);
  });
}

function toHar(list) {
  return {
    log: {
      version: "1.2",
      creator: { name: "plan B extension", version: "0.1.0" },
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
  div.querySelector(".rulename").textContent = (f.rule_id || "").replace(/_/g, " ");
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
    clean: ["clean", "no findings - clear to send"],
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
    el("findings").appendChild(findingCard(f, result.run_id, server));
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
    if (!BRIEF_RULE.test(item.rule_id || "")) say(`${item.rule_id}: ${item.reason}`);
  }
  if (briefs.length) {
    say(`${briefs.length} brief check${briefs.length === 1 ? "" : "s"}: `
        + "no brief is attached to this campaign. the console lists them.");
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

el("start").addEventListener("click", async () => {
  el("error").textContent = "";
  const tab = await activeTab();
  if (tab) tabId = tab.id;
  try {
    if (await armed()) {
      await disarm();
      await broadcastArmState(false);
      // this button now ends capture no matter what armed it. leaving the
      // checkbox checked after a disarm is the exact silent disagreement the
      // old disabled-button rule existed to avoid - so turn it off too.
      if (autocapture) {
        autocapture = false;
        el("autocapture").checked = false;
        await chrome.storage.local.set({ autocapture: false });
      }
    } else {
      await arm(false);
      // arm the current page too, so clicking through steps captures without a reload
      if (tabId != null) {
        await chrome.scripting.executeScript({ target: { tabId }, files: ["bridge.js"] })
          .catch(() => {});
        await chrome.scripting.executeScript({ target: { tabId }, files: ["tap.js"], world: "MAIN" })
          .catch(() => {});
      }
      await broadcastArmState(true);
    }
  } catch (e) {
    el("error").textContent = "could not arm capture: " + e.message;
  }
  refresh();
});

el("clear").addEventListener("click", async () => {
  if (tabId != null) {
    await chrome.storage.session.remove(["cap_" + tabId, "meta_" + tabId]);
  }
  el("verdict").className = "verdict";
  el("which").hidden = true;
  el("which").textContent = "";
  el("viewrun").hidden = true;
  el("findings").innerHTML = "";
  el("outstanding").hidden = true;
  el("notverified").innerHTML = "";
  el("summary").innerHTML = "";
  sayFreshness("");
  refresh();
});

el("run").addEventListener("click", async () => {
  el("error").textContent = "";
  checking = true;
  el("run").disabled = true;

  // with the switch on, the campaign is reloaded first so the dashboard fetches
  // its draft again and the checks read what is on screen now. if that does not
  // land we still check, and say plainly that the capture is the older one: a
  // check that quietly grades a stale draft is the failure this feature exists
  // to prevent, and it would be invisible.
  if (autoreload) {
    sayFreshness("reloading the campaign so the checks read what is on screen now...");
    const outcome = await refreshCampaign();
    sayFreshness(outcome.ok
      ? "refreshed: the dashboard reloaded its draft just now."
      : "could not refresh - " + outcome.why + ". checked the capture already held, "
        + "which may describe the campaign as it was earlier.");
  } else {
    sayFreshness("");
  }

  const list = await captures();
  if (!list.length) {
    el("error").textContent = "nothing captured for this tab yet.";
    checking = false;
    refresh();
    return;
  }
  const server = el("server").value.trim().replace(/\/+$/, "");
  const body = new FormData();
  body.append("file", new Blob([JSON.stringify(toHar(list))], { type: "application/json" }),
              "extension-capture.har");
  body.append("vendor", "moengage");
  if (el("livelinks").checked) body.append("network", "1");
  try {
    const resp = await planbAuthedFetch(server, "/api/check", { method: "POST", body });
    if (!resp.ok) {
      const detail = await resp.json().catch(() => ({}));
      throw new Error(detail.detail || `server answered http ${resp.status}`);
    }
    render(await resp.json(), server);
  } catch (e) {
    el("error").textContent = "check failed: " + e.message +
      " - is the plan B server running at " + server + "?";
  }
  checking = false;
  el("run").disabled = false;
});

// side panels don't reliably honour target="_blank"; open through the tabs api
el("viewrun").addEventListener("click", (event) => {
  event.preventDefault();
  const url = el("viewrun").dataset.url;
  if (url) chrome.tabs.create({ url });
});

// the consent switch. on: arm persistently and cover pages already open, so
// the next campaign screen captures itself. off: stop observing outright.
el("autocapture").addEventListener("change", async () => {
  el("error").textContent = "";
  autocapture = el("autocapture").checked;
  await chrome.storage.local.set({ autocapture });
  try {
    if (autocapture) {
      await arm(true);
      await injectOpenTabs();
      await broadcastArmState(true);
    } else {
      await disarm();
      await broadcastArmState(false);
    }
  } catch (e) {
    el("error").textContent = "could not change automatic capture: " + e.message;
  }
  refresh();
});

// the second consent switch. capture watches; this one reloads the page the
// marketer is looking at, so it is opt-in separately and is never implied by
// turning capture on.
el("autoreload").addEventListener("change", async () => {
  autoreload = el("autoreload").checked;
  await chrome.storage.local.set({ autoreload });
  sayFreshness("");
  refresh();
});

// -------------------------------------------------------------------- auth
//
// the main UI (capture, run, findings) stays hidden until a session resolves
// to a real organisation. capture and arming touch no server at all, so they
// would work signed out too, but hiding the whole thing keeps the panel
// honest about what "run the checks" is about to need.

function setSignedOut(message) {
  el("loginview").hidden = false;
  el("sessionview").hidden = true;
  el("mainui").hidden = true;
  el("login-error").textContent = message || "";
}

function setSignedIn(me) {
  el("loginview").hidden = true;
  el("sessionview").hidden = false;
  el("mainui").hidden = false;
  el("who-email").textContent = me.email;
  const select = el("org-select");
  select.innerHTML = "";
  if (me.orgs && me.orgs.length > 1) {
    for (const org of me.orgs) {
      const opt = document.createElement("option");
      opt.value = org.id;
      opt.textContent = org.name;
      if (org.id === me.org_id) opt.selected = true;
      select.appendChild(opt);
    }
    select.hidden = false;
  } else {
    select.hidden = true;
  }
}

function currentServer() {
  return el("server").value.trim().replace(/\/+$/, "");
}

// resolves a session down to one org and shows the right screen. called on
// every panel open and right after sign-in, so a stale org list - someone
// removed from an org since the last time this panel was open - is never
// trusted past a reload.
async function bootAuth() {
  const session = await planbGetSession();
  if (!session) {
    setSignedOut();
    return;
  }
  const server = currentServer();
  try {
    const me = await planbLoadMe(server);
    if (!me.orgs || !me.orgs.length) {
      setSignedOut("your account has no organisation yet - finish setup at "
        + server + "/onboarding, then sign in here again.");
      return;
    }
    const stillMember = me.orgs.some((o) => o.id === session.sb_org_id);
    const orgId = stillMember ? session.sb_org_id : me.org_id;
    if (orgId !== session.sb_org_id) {
      await planbSaveSession({ access_token: session.sb_access_token,
                               refresh_token: session.sb_refresh_token,
                               email: me.email, org_id: orgId });
    }
    setSignedIn(Object.assign({}, me, { org_id: orgId }));
  } catch (e) {
    setSignedOut(e.message);
  }
}

// "sign in" and "create an account" are the same form, the same two doors
// login.html offers - only the supabase endpoint and the button copy differ.
let authMode = "signin";

function setAuthMode(mode) {
  authMode = mode;
  el("login-submit").textContent = mode === "signin" ? "sign in" : "create account";
  el("toggle-mode").textContent = mode === "signin" ? "create an account" : "sign in instead";
  el("auth-toggle").firstChild.textContent = mode === "signin" ? "new here? " : "already have an account? ";
  el("login-error").textContent = "";
}

el("toggle-mode").addEventListener("click", (event) => {
  event.preventDefault();
  setAuthMode(authMode === "signin" ? "signup" : "signin");
});

el("login-submit").addEventListener("click", async (event) => {
  event.preventDefault();
  el("login-error").textContent = "";
  const email = el("login-email").value.trim();
  const password = el("login-password").value;
  if (!email || !password) {
    el("login-error").textContent = "email and password are both required.";
    return;
  }
  el("login-submit").disabled = true;
  try {
    const result = await planbAuthenticate(currentServer(), authMode, email, password);
    el("login-password").value = "";
    if (result.pending) {
      // signup with email confirmation on: no session yet. finishing setup -
      // naming or joining an organisation - needs the web anyway, so send
      // them there once they have confirmed rather than promising a session
      // this panel cannot create.
      el("login-error").textContent = "check your email to confirm the account, "
        + "then come back here (or sign in on the web) to finish setup.";
      setAuthMode("signin");
    } else {
      await bootAuth();
    }
  } catch (e) {
    el("login-error").textContent = e.message;
  }
  el("login-submit").disabled = false;
});

el("signout").addEventListener("click", async (event) => {
  event.preventDefault();
  await planbSignOut();
  setSignedOut();
});

// always reachable, signed in or not: a fresh account needs the web to name
// or join an organisation (there is no onboarding flow in the panel), and an
// existing one may just want the full site - history, briefs, the audit
// report - none of which the panel tries to reproduce.
el("openweb").addEventListener("click", (event) => {
  event.preventDefault();
  chrome.tabs.create({ url: currentServer() + "/" });
});

el("org-select").addEventListener("change", async () => {
  const session = await planbGetSession();
  if (!session) return;
  await planbSaveSession({ access_token: session.sb_access_token,
                           refresh_token: session.sb_refresh_token,
                           email: session.sb_email, org_id: el("org-select").value });
});

el("server").addEventListener("change", () => {
  chrome.storage.local.set({ server: el("server").value.trim() });
  bootAuth();
});
el("livelinks").addEventListener("change", () =>
  chrome.storage.local.set({ livelinks: el("livelinks").checked }));

chrome.storage.session.onChanged.addListener(refresh);
chrome.tabs.onActivated.addListener((info) => { tabId = info.tabId; refresh(); });

(async () => {
  const got = await chrome.storage.local.get(
    ["server", "livelinks", "autocapture", "autoreload"]);
  if (got.server) el("server").value = got.server;
  el("livelinks").checked = !!got.livelinks;
  autocapture = got.autocapture === undefined ? PLANB_AUTOCAPTURE_DEFAULT : !!got.autocapture;
  el("autocapture").checked = autocapture;
  autoreload = got.autoreload === undefined ? PLANB_AUTORELOAD_DEFAULT : !!got.autoreload;
  el("autoreload").checked = autoreload;
  // the worker re-arms at browser start; if that failed, put it right on open
  if (autocapture && !(await armed())) await arm(true).catch(() => {});
  const tab = await activeTab();
  if (tab) tabId = tab.id;
  refresh();
  await bootAuth();
})();
