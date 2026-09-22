// Tokens live only in this page's closure, never storage, logs or HTML.
(async () => {
  const fragment = new URLSearchParams(window.location.hash.slice(1));
  history.replaceState(null, "", window.location.pathname);
  const get = (id) => document.getElementById(id);
  const message = (text) => { get("message").textContent = text; };
  let access = fragment.get("access_token") || "";
  const request = async (path, body, token = "", method = "POST") => {
    const headers = { apikey: RECOVERY_CONFIG.key, "Content-Type": "application/json" };
    if (token) headers.Authorization = "Bearer " + token;
    const response = await fetch(RECOVERY_CONFIG.url + "/auth/v1/" + path, {
      method, headers, ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      credentials: "omit", redirect: "error", signal: AbortSignal.timeout(15000)
    });
    let data = {}; try { data = await response.json(); } catch (_) {}
    if (!response.ok) {
      const code = data.error_code || data.code;
      if (code === "over_email_send_rate_limit" || response.status === 429) {
        throw Error("too many requests. wait before trying again; contact your workspace owner if email delivery remains unavailable.");
      }
      if (code === "email_address_not_authorized") {
        throw Error("the email service is not configured to send to this address. ask your workspace owner to configure authentication email delivery.");
      }
      throw Error(data.msg || data.error_description || data.message ||
        "that request could not finish. try again.");
    }
    return data;
  };
  get("request-form").addEventListener("submit", async (event) => {
    event.preventDefault(); get("request-button").disabled = true; message("");
    try {
      const back = window.location.origin + "/auth/recovery";
      await request("recover?redirect_to=" + encodeURIComponent(back), { email: get("email").value.trim() });
      message("reset request accepted. if an account exists for that email, check your inbox and spam folder for the link. email delivery may take a few minutes.");
    } catch (error) { message(error.message); }
    finally { get("request-button").disabled = false; }
  });
  get("password-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!access) { message("request a new reset link to continue."); return; }
    const password = get("password").value;
    if (password.length < 8 || password.length > 128 || password !== get("confirm").value) {
      message("use 8 to 128 characters and enter the same password in both fields."); return;
    }
    get("password-button").disabled = true; message("");
    try {
      await request("user", { password }, access, "PUT");
      // Password success must not be reported as failure if sign-out is unavailable.
      try { await request("logout?scope=global", undefined, access); } catch (_) {}
      access = ""; get("password").value = ""; get("confirm").value = "";
      get("password-form").hidden = true;
      try { await fetch("/auth/logout", { method: "POST", signal: AbortSignal.timeout(15000) }); } catch (_) {}
      message("password updated. return to sign in with your new password.");
    } catch (error) { message(error.message); get("password-button").disabled = false; }
  });
  const error = fragment.get("error_description") || fragment.get("error");
  if (error) { access = ""; message(error); return; }
  if (!access) return;
  get("request-form").hidden = true;
  if (fragment.get("type") !== "recovery") {
    access = ""; get("request-form").hidden = false; message("request a password reset link to continue."); return;
  }
  try {
    await request("user", undefined, access, "GET");
    get("intro").textContent = "choose a new password for your account.";
    get("password-form").hidden = false;
  } catch (_) {
    access = ""; get("request-form").hidden = false;
    message("this reset link has expired or was already used. request a new one.");
  }
})();
