// The panel borrows the website session through the worker. Credentials are
// never requested here and refresh tokens never reach the panel.
async function planbGetSession(forceRefresh = false, previousAccess = "") {
  const reply = await chrome.runtime.sendMessage({ type: "planb_session", forceRefresh, previousAccess });
  if (reply?.error) throw new Error(reply.error);
  return reply?.session || null;
}

async function planbAuthedFetch(server, path, options = {}, expectedIdentity = "") {
  if (!path.startsWith("/api/") || path.includes("\\")) throw new Error("invalid waffled API path");
  let session = await planbGetSession();
  if (!session) throw new Error("sign in on the waffled website in this browser; the extension connects automatically");
  if (new URL(server).origin !== session.server) throw new Error("the waffled website address changed; reconnect and try again");
  const send = () => {
    if (expectedIdentity && session.me.email + ":" + session.me.org_id !== expectedIdentity) {
      throw new Error("your website account or workspace changed; reconnect before checking");
    }
    const headers = new Headers(options.headers || {});
    headers.set("Authorization", "Bearer " + session.access_token);
    if (session.me.org_id) headers.set("X-Org-Id", session.me.org_id);
    return fetch(session.server + path, { ...options, headers, credentials: "omit",
      redirect: "error", signal: AbortSignal.timeout(90000) });
  };
  let response = await send();
  if (response.status === 401) {
    session = await planbGetSession(true, session.access_token);
    if (!session) throw new Error("your website session expired; sign in there to reconnect");
    response = await send();
  }
  return response;
}

async function planbLoadMe() {
  const session = await planbGetSession();
  return session?.me || null;
}
