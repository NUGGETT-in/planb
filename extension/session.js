// Service-worker only. Read the website's HttpOnly session, never MoEngage's
// cookies. No password form, second account or token copy in extension storage.
importScripts("config.js");
const PLANB_COOKIE_NAMES = ["sb-access-token", "sb-refresh-token", "sb-active-org"];
const PLANB_DEFAULT_SERVER = PLANB_CONFIG.defaultServer;
const sessionJobs = new Map();

function planbServer(value) {
  return planbConfiguredServer(value);
}

async function websiteCookies(server) {
  return Promise.all(PLANB_COOKIE_NAMES.map((name) => chrome.cookies.get({ url: server + "/", name })));
}

async function sessionRequest(url, options = {}) {
  return fetch(url, { ...options, credentials: "omit", cache: "no-store",
    redirect: "error", signal: AbortSignal.timeout(15000) });
}

async function replaceWebsiteCookie(server, old, name, value) {
  const options = { url: server + "/", name, value, path: old?.path || "/",
    httpOnly: name !== "sb-active-org", secure: server.startsWith("https:") || !!old?.secure,
    sameSite: old?.sameSite || "lax", expirationDate: Date.now() / 1000 + 30 * 86400 };
  if (old?.storeId) options.storeId = old.storeId;
  if (old && !old.hostOnly) options.domain = old.domain;
  await chrome.cookies.set(options);
}

async function resolveWebsiteSession(server, forceRefresh, previousAccess) {
  let [access, refresh, org] = await websiteCookies(server);
  if (!refresh) return null; // website logout wins, even if an old JWT is still valid
  let response = access && await sessionRequest(server + "/api/me", {
    headers: { Authorization: "Bearer " + access.value },
  });
  if (!access || response.status === 401 ||
      (forceRefresh && access.value === previousAccess)) {
    const configResponse = await sessionRequest(server + "/api/auth-config");
    if (!configResponse.ok) throw new Error("waffled could not load its sign-in configuration");
    const config = await configResponse.json();
    const provider = new URL(config.supabase_url);
    if ((provider.protocol !== "https:" && !(provider.protocol === "http:" && ["127.0.0.1", "localhost"].includes(provider.hostname))) || (PLANB_CONFIG.providerOrigin && provider.origin !== PLANB_CONFIG.providerOrigin)) throw new Error("invalid sign-in provider configuration");
    const renewed = await sessionRequest(provider.origin + "/auth/v1/token?grant_type=refresh_token", {
      method: "POST", headers: { apikey: config.supabase_anon_key, "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refresh.value }),
    });
    if (!renewed.ok) {
      if (renewed.status === 400 || renewed.status === 401) return null;
      throw new Error("the sign-in service is temporarily unavailable; try again");
    }
    const tokens = await renewed.json();
    const [stillAccess, stillRefresh] = await websiteCookies(server);
    if (stillRefresh?.value !== refresh.value || stillAccess?.value !== access?.value) {
      // A logout, new login or website refresh happened while the request ran.
      // Never restore the previous account over it.
      return null;
    }
    if (!tokens.access_token || !tokens.refresh_token) throw new Error("invalid sign-in response");
    await replaceWebsiteCookie(server, refresh, "sb-refresh-token", tokens.refresh_token);
    await replaceWebsiteCookie(server, access, "sb-access-token", tokens.access_token);
    access = { value: tokens.access_token };
    response = await sessionRequest(server + "/api/me", {
      headers: { Authorization: "Bearer " + access.value },
    });
  }
  if (response.status === 401) return null;
  if (!response.ok) throw new Error("waffled could not load your workspace (http " + response.status + ")");
  const me = await response.json();
  const [currentAccess, currentRefresh, currentOrg] = await websiteCookies(server);
  if (!currentRefresh || currentAccess?.value !== access.value) return null;
  org = currentOrg || org;
  const selected = (me.orgs || []).find((item) => item.id === org?.value);
  return { server, access_token: access.value, me: { ...me, org_id: selected?.id || me.org_id } };
}

async function planbWebsiteSession(forceRefresh = false, previousAccess = "") {
  const settings = await chrome.storage.local.get("server");
  let candidates = PLANB_CONFIG.origins;
  if (settings.server) {
    try { candidates = [planbServer(settings.server)]; }
    catch (_) { await chrome.storage.local.remove("server"); }
  }
  for (const server of candidates) {
    if (!(await websiteCookies(server))[1]) continue;
    // All open panels share one refresh operation.
    if (!sessionJobs.has(server)) {
      sessionJobs.set(server, resolveWebsiteSession(server, forceRefresh, previousAccess)
        .finally(() => sessionJobs.delete(server)));
    }
    const result = await sessionJobs.get(server);
    if (result) await chrome.storage.local.set({ server: result.server });
    return result;
  }
  return null;
}

async function planbSelectOrg(orgId) {
  const session = await planbWebsiteSession();
  if (!session || !session.me.orgs.some((org) => org.id === orgId)) {
    throw new Error("that workspace is not available to your signed-in account");
  }
  const [, , old] = await websiteCookies(session.server);
  await replaceWebsiteCookie(session.server, old, "sb-active-org", orgId);
  return { ...session, me: { ...session.me, org_id: orgId } };
}
