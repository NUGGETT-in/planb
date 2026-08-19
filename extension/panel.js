// the panel: arm capture (human click) as persistent content scripts on
// moengage tabs so the observer survives reloads - the draft json loads while
// the page boots, so document_start registration is the only timing that works.
// captures are packaged as a synthetic HAR and sent to the plan B server's
// existing /api/check - the same pipeline the manual upload uses, byte for byte.

const el = (id) => document.getElementById(id);

// finding field -> where to fix it in the dashboard. heuristic, additive.
const WHERE = [
  [/template/i, "fix in: the whatsapp template picker (content step)"],
  [/subject|title|body|message|content|subtitle/i, "fix in: the content step"],
  [/segment|audience|filters/i, "fix in: step 1, the audience selection"],
  [/bypass|dnd|frequency|ignore_fc|opt_in/i, "fix in: delivery controls on the last step"],
  [/link|url/i, "fix in: the links inside your content"],
];

const SCRIPTS = [
  { id: "planb-bridge", js: ["bridge.js"], matches: ["*://*.moengage.com/*"],
    runAt: "document_start", persistAcrossSessions: false },
  { id: "planb-tap", js: ["tap.js"], matches: ["*://*.moengage.com/*"],
    runAt: "document_start", world: "MAIN", persistAcrossSessions: false },
];

let tabId = null;

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  return tab || null;
}

async function armed() {
  const scripts = await chrome.scripting.getRegisteredContentScripts();
  return scripts.some((s) => s.id === "planb-tap");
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
  el("reload").disabled = !on;

  let status, dotState;
  if (!on) {
    status = "capture is off. click start, then reload the campaign page.";
    dotState = "";
  } else if (!meta.ready) {
    status = "armed. reload the campaign page so the observer loads with it.";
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
  el("run").disabled = !list.length;
  el("clear").disabled = !list.length;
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
  const [cls, text] = labels[result.verdict] || ["incomplete", result.verdict];
  const channel = (result.capture && result.capture.channel) || "";
  verdict.className = "verdict " + cls;
  verdict.textContent = (channel ? channel + " campaign · " : "")
    + `${text} (${result.checks_run} checks, ${result.duration_ms} ms)`;

  el("findings").innerHTML = "";
  for (const f of result.findings || []) {
    const div = document.createElement("div");
    div.className = "finding";
    const where = whereFor(f);
    div.innerHTML = `<div class="findhead"><span class="chip"></span><span class="rulename"></span></div>`
      + `<div class="msg"></div>` + (where ? `<div class="where"></div>` : "");
    const chip = div.querySelector(".chip");
    chip.classList.add(f.severity || "medium");
    chip.textContent = f.determinism === "advisory" ? f.severity + " · advisory" : f.severity;
    div.querySelector(".rulename").textContent = (f.rule_id || "").replace(/_/g, " ");
    div.querySelector(".msg").textContent = f.message;
    if (where) div.querySelector(".where").textContent = where;
    el("findings").appendChild(div);
  }

  // the review list: everything captured, grouped by dashboard step, read-only.
  // the marketer eyeballs the whole campaign here and knows where to change what.
  const summary = el("summary");
  summary.innerHTML = "";
  if ((result.summary || []).length) {
    const head = document.createElement("div");
    head.className = "sumhead";
    head.textContent = "campaign review - what we captured, and where to change it";
    summary.appendChild(head);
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
      summary.appendChild(box);
    }
  }

  const nv = el("notverified");
  nv.innerHTML = "";
  if ((result.not_verified || []).length) {
    const head = document.createElement("div");
    head.className = "nv-head";
    head.textContent = "could not verify";
    nv.appendChild(head);
    for (const item of result.not_verified) {
      const line = document.createElement("div");
      line.className = "nv";
      line.textContent = `${item.rule_id}: ${item.reason}`;
      nv.appendChild(line);
    }
  }
}

el("start").addEventListener("click", async () => {
  el("error").textContent = "";
  const tab = await activeTab();
  if (tab) tabId = tab.id;
  try {
    if (await armed()) {
      await chrome.scripting.unregisterContentScripts({ ids: ["planb-bridge", "planb-tap"] });
    } else {
      await chrome.scripting.registerContentScripts(SCRIPTS);
      // arm the current page too, so clicking through steps captures without a reload
      if (tabId != null) {
        await chrome.scripting.executeScript({ target: { tabId }, files: ["bridge.js"] })
          .catch(() => {});
        await chrome.scripting.executeScript({ target: { tabId }, files: ["tap.js"], world: "MAIN" })
          .catch(() => {});
      }
    }
  } catch (e) {
    el("error").textContent = "could not arm capture: " + e.message;
  }
  refresh();
});

el("reload").addEventListener("click", async () => {
  const tab = await activeTab();
  if (tab) { tabId = tab.id; chrome.tabs.reload(tab.id); }
  refresh();
});

el("clear").addEventListener("click", async () => {
  if (tabId != null) {
    await chrome.storage.session.remove(["cap_" + tabId, "meta_" + tabId]);
  }
  el("verdict").className = "verdict";
  el("viewrun").hidden = true;
  el("findings").innerHTML = "";
  el("notverified").innerHTML = "";
  el("summary").innerHTML = "";
  refresh();
});

el("run").addEventListener("click", async () => {
  el("error").textContent = "";
  const list = await captures();
  if (!list.length) return;
  const server = el("server").value.trim().replace(/\/+$/, "");
  const body = new FormData();
  body.append("file", new Blob([JSON.stringify(toHar(list))], { type: "application/json" }),
              "extension-capture.har");
  body.append("vendor", "moengage");
  if (el("livelinks").checked) body.append("network", "1");
  el("run").disabled = true;
  try {
    const resp = await fetch(server + "/api/check", { method: "POST", body });
    if (!resp.ok) {
      const detail = await resp.json().catch(() => ({}));
      throw new Error(detail.detail || `server answered http ${resp.status}`);
    }
    render(await resp.json(), server);
  } catch (e) {
    el("error").textContent = "check failed: " + e.message +
      " - is the plan B server running at " + server + "?";
  }
  el("run").disabled = false;
});

// side panels don't reliably honour target="_blank"; open through the tabs api
el("viewrun").addEventListener("click", (event) => {
  event.preventDefault();
  const url = el("viewrun").dataset.url;
  if (url) chrome.tabs.create({ url });
});

el("server").addEventListener("change", () =>
  chrome.storage.local.set({ server: el("server").value.trim() }));
el("livelinks").addEventListener("change", () =>
  chrome.storage.local.set({ livelinks: el("livelinks").checked }));

chrome.storage.session.onChanged.addListener(refresh);
chrome.tabs.onActivated.addListener((info) => { tabId = info.tabId; refresh(); });

(async () => {
  const got = await chrome.storage.local.get(["server", "livelinks"]);
  if (got.server) el("server").value = got.server;
  el("livelinks").checked = !!got.livelinks;
  const tab = await activeTab();
  if (tab) tabId = tab.id;
  refresh();
})();
