// the panel: start a capture (human click), watch what the tap collects, then
// package it as a synthetic HAR and send it to the plan B server's existing
// /api/check - the same pipeline the manual upload uses, byte for byte.

const el = (id) => document.getElementById(id);

// finding field -> where to fix it in the dashboard. heuristic, additive.
const WHERE = [
  [/template/i, "fix in: the whatsapp template picker (content step)"],
  [/subject|title|body|message|content|subtitle/i, "fix in: the content step"],
  [/segment|audience|filters/i, "fix in: step 1, the audience selection"],
  [/bypass|dnd|frequency|ignore_fc|opt_in/i, "fix in: delivery controls on the last step"],
  [/link|url/i, "fix in: the links inside your content"],
];

let tabId = null;

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  return tab || null;
}

async function captures() {
  if (tabId == null) return [];
  const got = await chrome.storage.session.get("cap_" + tabId);
  return got["cap_" + tabId] || [];
}

async function refresh() {
  const list = await captures();
  el("capcount").textContent = list.length
    ? `${list.length} response(s) captured from this tab.`
    : "nothing captured yet.";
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

function render(result) {
  const verdict = el("verdict");
  const labels = {
    blocked_findings: ["blocked", "do not send - findings below"],
    advisory_only: ["advisory", "sendable, but read the notes below"],
    clean: ["clean", "no findings - clear to send"],
    incomplete: ["incomplete", "not enough captured to judge - reload the campaign screen"],
  };
  const [cls, text] = labels[result.verdict] || ["incomplete", result.verdict];
  verdict.className = "verdict " + cls;
  verdict.textContent = `${text} (${result.checks_run} checks, ${result.duration_ms} ms)`;

  el("findings").innerHTML = "";
  for (const f of result.findings || []) {
    const div = document.createElement("div");
    div.className = "finding" + (f.determinism === "advisory" ? " advisory-rule" : "");
    const where = whereFor(f);
    div.innerHTML =
      `<div class="sev"></div><div class="msg"></div>` + (where ? `<div class="where"></div>` : "");
    div.querySelector(".sev").textContent = f.severity + " · " + f.rule_id;
    div.querySelector(".msg").textContent = f.message;
    if (where) div.querySelector(".where").textContent = where;
    el("findings").appendChild(div);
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
  if (!tab) return;
  tabId = tab.id;
  try {
    await chrome.scripting.executeScript({ target: { tabId }, files: ["bridge.js"] });
    await chrome.scripting.executeScript({ target: { tabId }, files: ["tap.js"], world: "MAIN" });
    el("reload").disabled = false;
    el("hint").textContent = "capturing. reload the campaign page or click through its steps, then run the checks.";
  } catch (e) {
    el("error").textContent = "could not start on this tab - open a moengage dashboard tab first.";
  }
  refresh();
});

el("reload").addEventListener("click", async () => {
  if (tabId != null) chrome.tabs.reload(tabId);
});

el("clear").addEventListener("click", async () => {
  if (tabId != null) await chrome.storage.session.remove("cap_" + tabId);
  el("verdict").className = "verdict";
  el("findings").innerHTML = "";
  el("notverified").innerHTML = "";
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
  el("run").disabled = true;
  try {
    const resp = await fetch(server + "/api/check", { method: "POST", body });
    if (!resp.ok) {
      const detail = await resp.json().catch(() => ({}));
      throw new Error(detail.detail || `server answered http ${resp.status}`);
    }
    render(await resp.json());
  } catch (e) {
    el("error").textContent = "check failed: " + e.message +
      " - is the plan B server running at " + server + "?";
  }
  el("run").disabled = false;
});

el("server").addEventListener("change", () =>
  chrome.storage.local.set({ server: el("server").value.trim() }));

chrome.storage.session.onChanged.addListener(refresh);

(async () => {
  const got = await chrome.storage.local.get("server");
  if (got.server) el("server").value = got.server;
  const tab = await activeTab();
  if (tab) tabId = tab.id;
  refresh();
})();
