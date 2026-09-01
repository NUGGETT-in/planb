// session management for the side panel.
//
// the panel signs in against supabase auth directly, the same way login.html
// does from a browser tab: the anon key is safe to hold client-side because
// row level security is what actually gates data, not the key. the extension
// has no .env of its own, so it asks whichever plan B server it is pointed at
// (the "server" field already in settings) for the same two public values
// login.html renders server-side - see /api/auth-config in app/server.py.
//
// the resulting access/refresh tokens live in chrome.storage.local, which
// survives the panel closing and the browser restarting - unlike
// chrome.storage.session, used for captures, which is deliberately wiped
// with the browser (see shared.js). every call to the plan B server carries
// the access token as `Authorization: Bearer`, the same header a script uses
// against require_user in app/auth.py: the panel is just another caller with
// no cookies to send.

const PLANB_SESSION_KEYS = ["sb_access_token", "sb_refresh_token", "sb_email", "sb_org_id"];

async function planbGetSession() {
  const got = await chrome.storage.local.get(PLANB_SESSION_KEYS);
  if (!got.sb_access_token || !got.sb_refresh_token) return null;
  return got;
}

async function planbSaveSession({ access_token, refresh_token, email, org_id }) {
  const patch = { sb_access_token: access_token, sb_refresh_token: refresh_token };
  if (email !== undefined) patch.sb_email = email;
  if (org_id !== undefined) patch.sb_org_id = org_id;
  await chrome.storage.local.set(patch);
}

async function planbClearSession() {
  await chrome.storage.local.remove(PLANB_SESSION_KEYS);
}

async function planbAuthConfig(server) {
  let resp;
  try {
    resp = await fetch(server + "/api/auth-config");
  } catch (e) {
    throw new Error("could not reach the plan B server at " + server);
  }
  if (!resp.ok) throw new Error("could not reach the plan B server at " + server);
  return resp.json();
}

// mode is "signin" or "signup" - the same two doors login.html offers, hit
// the same way: supabase's own /token (grant_type=password) or /signup, both
// against the anon key. returns {pending: true} for a signup that needs email
// confirmation before there is a session to store (a project setting this
// extension does not control), {pending: false} once a session is stored.
async function planbAuthenticate(server, mode, email, password) {
  const config = await planbAuthConfig(server);
  const path = mode === "signup" ? "signup" : "token?grant_type=password";
  const resp = await fetch(`${config.supabase_url}/auth/v1/${path}`, {
    method: "POST",
    headers: { apikey: config.supabase_anon_key, "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const body = await resp.json();
  if (!resp.ok) throw new Error(body.error_description || body.msg || "that didn't work.");
  if (!body.access_token) return { pending: true };
  await planbSaveSession({ access_token: body.access_token, refresh_token: body.refresh_token, email });
  return { pending: false };
}

// a session past its 401 is refreshed silently, same as web_user's cookie
// path does server-side - a marketer's panel should not need a fresh login
// every hour either. clears the stored session on a refresh that fails, so a
// revoked or truly expired session falls back to the login screen once
// rather than retrying forever.
async function planbRefresh(server) {
  const session = await planbGetSession();
  if (!session) return null;
  const config = await planbAuthConfig(server);
  const resp = await fetch(`${config.supabase_url}/auth/v1/token?grant_type=refresh_token`, {
    method: "POST",
    headers: { apikey: config.supabase_anon_key, "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: session.sb_refresh_token }),
  });
  if (!resp.ok) {
    await planbClearSession();
    return null;
  }
  const body = await resp.json();
  await planbSaveSession({ access_token: body.access_token, refresh_token: body.refresh_token,
                           email: session.sb_email, org_id: session.sb_org_id });
  return body;
}

async function planbSignOut() {
  await planbClearSession();
}

// every authenticated call to the plan B server goes through this: attach the
// bearer token and the active org, and retry once after a silent refresh on a
// 401 so an expired token never surfaces as a raw failure the marketer has to
// interpret. throws only once a refresh has genuinely failed.
async function planbAuthedFetch(server, path, options = {}) {
  const session = await planbGetSession();
  if (!session) throw new Error("sign in required");
  const attempt = async (token, orgId) => {
    const headers = new Headers(options.headers || {});
    headers.set("Authorization", "Bearer " + token);
    if (orgId) headers.set("X-Org-Id", orgId);
    try {
      return await fetch(server + path, Object.assign({}, options, { headers }));
    } catch (e) {
      throw new Error("could not reach the plan B server at " + server);
    }
  };
  let resp = await attempt(session.sb_access_token, session.sb_org_id);
  if (resp.status === 401) {
    const refreshed = await planbRefresh(server);
    if (!refreshed) throw new Error("session expired - sign in again");
    resp = await attempt(refreshed.access_token, session.sb_org_id);
  }
  return resp;
}

// who the signed-in session is, and which organisations it can act within.
// called right after sign-in and on every panel open, so a stale org list -
// someone removed from an org since the last login - is never trusted past a
// reload the way a cached one would be.
async function planbLoadMe(server) {
  const resp = await planbAuthedFetch(server, "/api/me");
  if (!resp.ok) throw new Error("could not load your account - sign in again");
  return resp.json();
}
