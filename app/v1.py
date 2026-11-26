"""V1 workflow pages: personal connections, organisation checks and demo rehearsals."""
import hmac
import io
import json
import secrets
import time
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from app import custom_checks, demo, google_sheets, rule_drafting
from app.auth import CurrentUser, require_org, require_user, web_user
from app.db import scoped_connection
from app.request_limits import BODY_LIMITS, DEFAULT_BODY_LIMIT, RequestBodyLimitMiddleware

_provider_cache = (0, False)

def google_enabled():
    global _provider_cache
    if time.monotonic() - _provider_cache[0] > 30:
        from app.auth import SUPABASE_URL, SUPABASE_ANON_KEY
        try:
            r = httpx.get(SUPABASE_URL + "/auth/v1/settings", headers={"apikey": SUPABASE_ANON_KEY}, timeout=5)
            enabled = r.status_code == 200 and bool(r.json().get("external", {}).get("google"))
        except (httpx.HTTPError, ValueError):
            enabled = False
        _provider_cache = (time.monotonic(), enabled)
    return _provider_cache[1]


def register(app):
    from app import server as s
    # Inside browser_sessions so even early refusals receive security headers.
    app.add_middleware(RequestBodyLimitMiddleware)

    @app.api_route("/readyz", methods=["GET", "HEAD"])
    def readyz():
        from app.deployment import readiness
        ready = readiness()
        return JSONResponse({"status": "ready" if ready else "unavailable"}, status_code=200 if ready else 503)

    @app.get("/about")
    @app.get("/privacy")
    def public_information(request: Request):
        return s.templates.TemplateResponse(request, "public_information.html", {
            "privacy": request.url.path == "/privacy",
        })

    @app.get("/auth/recovery")
    def recovery_page(request: Request):
        from app.auth import SUPABASE_URL, SUPABASE_ANON_KEY
        return s.templates.TemplateResponse(request, "recovery.html", {
            "supabase_url": SUPABASE_URL, "supabase_anon_key": SUPABASE_ANON_KEY,
            "local_mailbox": s.os.environ.get("ENV") != "production" and
                urlsplit(SUPABASE_URL).hostname in ("localhost", "127.0.0.1", "::1"),
        })

    def error(request, message, status=422):
        return s.templates.TemplateResponse(request, "error.html", {"message": "that action could not finish.", "detail": message}, status_code=status)

    def admin(user, org_id):
        if not any(o["id"] == org_id and o["role"] == "admin" for o in s.list_memberships(user.id)):
            raise HTTPException(403, "only an organisation admin can change checks")

    @app.middleware("http")
    async def browser_sessions(request, call_next):
        # Cover browser form/JSON writes; bearer-authenticated extension calls do
        # not rely on browser cookies. Origin is sent by modern browser POSTs.
        refused = None
        if request.method in ("POST", "PUT", "DELETE", "PATCH"):
            origin = request.headers.get("origin")
            own = str(request.base_url).rstrip("/")
            trusted = s.os.environ.get("PLANB_BASE_URL", own).rstrip("/")
            bearer = request.headers.get("authorization", "").lower().startswith("bearer ")
            if refused is None and not bearer and ((origin and origin not in (own, trusted)) or request.headers.get("sec-fetch-site") == "cross-site"):
                refused = JSONResponse({"detail": "open waffled directly to continue"}, status_code=403)
        # a refusal still goes out through the code below, so it carries the same
        # security headers as every other response.
        response = refused if refused is not None else await call_next(request)
        refreshed = getattr(request.state, "refreshed_session", None)
        if refused is None and refreshed and request.url.path != "/auth/logout":
            s.set_session_cookies(response, refreshed["access_token"], refreshed["refresh_token"])
        elif refused is None and getattr(request.state, "clear_session", False):
            s.clear_session_cookies(response)
        response.headers["X-Content-Type-Options"] = "nosniff"
        # Google's origin-restricted Picker key needs the app origin, never the callback query.
        response.headers["Referrer-Policy"] = "strict-origin" if request.url.path == "/auth/callback" else "same-origin"
        response.headers["Cache-Control"] = "no-store"
        # nothing here is meant to be shown inside another site's frame, so a
        # page that lays an invisible waffled over a decoy cannot trick a click.
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        # only on https (behind the host's proxy this is the public scheme); a
        # plain-http local run must never pin a browser to https.
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.get("/extension/download")
    def extension_download():
        """Package only the extension's runtime and bundled icons."""
        from app.deployment import extension_package
        version, data = extension_package(s.os.environ.get("PLANB_BASE_URL", ""),
                                          s.os.environ.get("SUPABASE_URL", ""))
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="waffled-extension-v{version}.zip"'})

    @app.get("/connections")
    def connections(request: Request, page_token: str = "", user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        files, message, next_page = [], "", ""
        with scoped_connection(user.id) as conn:
            connection = google_sheets.status(conn, user.id)
            if connection["connected"]:
                try:
                    result = google_sheets.list_sheets(google_sheets.access_token(conn, user.id), page_token)
                    files, next_page = result.get("files", []), result.get("nextPageToken", "")
                except ValueError as exc:
                    message = str(exc)
        return s.templates.TemplateResponse(request, "connections.html", {
            **s._nav(user, org_id), "active": "connections", "connection": connection,
            "files": files, "problem": message, "google_enabled": google_enabled(), "picker": google_sheets.picker_enabled(),
            "next_page": urlencode({"page_token": next_page}) if next_page else "",
        })

    @app.post("/connections/google/start")
    def google_start(request: Request, user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        if not google_enabled():
            return error(request, "google is not enabled yet. follow the setup steps on the connections page", 503)
        from app.auth import SUPABASE_URL
        try:
            google_sheets.picker_config()
        except ValueError as exc:
            return error(request, str(exc), 503)
        nonce = secrets.token_urlsafe(32)
        base = s.os.environ.get("PLANB_BASE_URL", str(request.base_url).rstrip("/"))
        back = base + "/auth/callback?" + urlencode({"flow": "sheets", "nonce": nonce})
        target = SUPABASE_URL + "/auth/v1/authorize?" + urlencode({"provider": "google", "redirect_to": back,
                    "scopes": "openid email profile " + google_sheets.requested_scope(), "prompt": "consent"})
        response = RedirectResponse(target, status_code=303)
        response.set_cookie("planb-google-state", google_sheets.seal_state(user.id, nonce), httponly=True,
                            samesite="lax", secure=s.os.environ.get("ENV") == "production", max_age=600, path="/")
        return response

    @app.post("/connections/google/complete")
    def google_complete(request: Request, payload: dict, user: CurrentUser | None = Depends(web_user)):
        if user is None:
            raise HTTPException(401, "sign in to waffled again before connecting google")
        try:
            state = google_sheets.read_state(request.cookies.get("planb-google-state", ""))
            picker = google_sheets.picker_config()
            if state.get("scope", google_sheets.SCOPE) != google_sheets.requested_scope():
                raise ValueError("google permissions changed. start connect google again")
            if state["user_id"] != user.id or not hmac.compare_digest(state["nonce"], str(payload.get("nonce", ""))):
                raise ValueError("this google response does not belong to your connection request")
            from app.auth import _verify
            returned = _verify(str(payload.get("access_token", "")))
            if returned is None or returned.id != user.id:
                raise ValueError("choose the same email as your waffled account when connecting google")
            token = payload.get("provider_token")
            if not isinstance(token, str) or not token or len(token) > 10000:
                raise ValueError("google returned no Drive access token. reconnect and approve read access")
            with scoped_connection(user.id) as conn:
                google_sheets.connect(conn, user, token)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        response = JSONResponse({"ok": True, "picker": picker})
        response.delete_cookie("planb-google-state", path="/")
        return response

    @app.post("/connections/google/disconnect")
    def google_disconnect(request: Request, user: CurrentUser | None = Depends(web_user)):
        if user is None:
            return RedirectResponse("/login", status_code=303)
        with scoped_connection(user.id) as conn:
            conn.execute("DELETE FROM google_connection WHERE user_id=%s", (user.id,))
        return RedirectResponse("/connections", status_code=303)

    @app.post("/connections/google/import")
    async def google_import(request: Request, sheet_id: str = Form(...), user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        try:
            from app.brief_drive import extract_sheet_id
            selected = extract_sheet_id(sheet_id)
            if not selected:
                raise ValueError("paste a valid google sheets link or choose a sheet")
            with scoped_connection(user.id) as conn:
                token = google_sheets.access_token(conn, user.id)
            # External network work does not hold a database transaction open.
            filename, payload = google_sheets.export_sheet(token, selected)
            with scoped_connection(user.id) as conn:
                await s._ingest_brief(conn, org_id, user.id, payload, filename, "moengage", source="google_oauth",
                                      source_url=f"https://docs.google.com/spreadsheets/d/{selected}/edit")
        except ValueError as exc:
            return error(request, str(exc))
        return RedirectResponse("/briefs", status_code=303)

    @app.get("/api/google/sheets")
    def extension_sheets(page_token: str = "", user: CurrentUser = Depends(require_user),
                         org_id: str = Depends(require_org)):
        with scoped_connection(user.id) as conn:
            connection = google_sheets.status(conn, user.id)
            snapshot = s.latest_brief(conn, org_id, "moengage")
            token = google_sheets.access_token(conn, user.id) if connection["connected"] else None
        result = {"connection": connection, "files": [], "next_page_token": "",
                  "snapshot": {k: snapshot[k] for k in ("brief_id", "filename", "content_hash")} if snapshot else None}
        if token:
            try:
                listed = google_sheets.list_sheets(token, page_token)
                result.update(files=listed.get("files", []), next_page_token=listed.get("nextPageToken", ""))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
        return result

    @app.post("/api/google/sheets/import")
    async def extension_sheet_import(sheet_id: str = Form(...), user: CurrentUser = Depends(require_user),
                                     org_id: str = Depends(require_org)):
        from app.brief_drive import extract_sheet_id
        selected = extract_sheet_id(sheet_id)
        if not selected:
            raise HTTPException(422, "choose a valid google sheet")
        try:
            with scoped_connection(user.id) as conn:
                token = google_sheets.access_token(conn, user.id)
            filename, payload = google_sheets.export_sheet(token, selected)
            with scoped_connection(user.id) as conn:
                result = await s._ingest_brief(conn, org_id, user.id, payload, filename, "moengage",
                    source="google_oauth", source_url=f"https://docs.google.com/spreadsheets/d/{selected}/edit")
            return {**result, "filename": filename}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    def render_checks(request, user, org_id, edit="", draft=None, preview=None, assistant=None, saved=""):
        with scoped_connection(user.id) as conn:
            all_checks = custom_checks.list_checks(conn, org_id, include_archived=True)
            catalog = custom_checks.builtin_catalog(conn, org_id)
        checks = [c for c in all_checks if not c["archived"]]
        selected = draft if draft is not None else next((c for c in checks if c["id"] == edit), {})
        # the rule just confirmed, so the page can say so and show it even when
        # the folder it was left on would hide it. an unknown id shows nothing.
        saved_check = next((c for c in checks if saved and c["id"] == saved), None)
        return s.templates.TemplateResponse(request, "checks.html", {**s._nav(user, org_id), "active": "checks",
            "checks": checks, "my_checks": [c for c in checks if c["created_by"] == user.id],
            "archived_checks": [c for c in all_checks if c["archived"]], "builtins": catalog,
            "editing": selected, "fields": custom_checks.FIELDS, "operators": custom_checks.OPERATORS,
            "channels": custom_checks.CHANNELS, "preview": preview, "assistant": assistant,
            "saved_check": saved_check, "draft_privacy": rule_drafting.privacy_label()})

    @app.get("/checks")
    def checks_page(request: Request, edit: str = "", saved: str = "", user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        return render_checks(request, user, org_id, edit, saved=saved)

    @app.post("/checks/draft")
    def checks_draft(request: Request, description: str = Form(..., min_length=5, max_length=2000),
                     user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        admin(user, org_id)
        try:
            answer = rule_drafting.draft_rule(description)
        except ValueError as exc:
            answer = {"status": "error", "message": str(exc), "rule": None}
        answer["description"] = description
        return render_checks(request, user, org_id, draft=answer.get("rule"), assistant=answer)

    @app.post("/checks/state")
    async def checks_state(request: Request, user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        admin(user, org_id)
        form = await request.form()
        try:
            with scoped_connection(user.id) as conn:
                custom_checks.change_state(conn, org_id, user.id, form.get("kind"), form.get("id"), form.get("state"))
        except (ValueError, TypeError) as exc:
            return error(request, str(exc))
        return RedirectResponse("/checks", status_code=303)

    @app.post("/checks/builtin")
    async def checks_builtin(request: Request, user: CurrentUser | None = Depends(web_user)):
        """a workspace's own numbers and strictness for one built-in check.
        validated against the rule's declared bounds; the logic never changes."""
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        admin(user, org_id)
        form = await request.form()
        rule_id = str(form.get("id") or "")
        override = {} if form.get("reset") else {
            key: value for key, value in form.items() if key not in ("id", "reset")}
        try:
            with scoped_connection(user.id) as conn:
                custom_checks.save_override(conn, org_id, user.id, rule_id, override)
        except (ValueError, TypeError) as exc:
            return error(request, str(exc))
        return RedirectResponse("/checks", status_code=303)

    @app.post("/checks/test")
    async def checks_test(request: Request, user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        admin(user, org_id)
        form = await request.form()
        try:
            data = {k: form.get(k, "") for k in ("name", "field", "operator", "value", "severity", "effect", "campaign")}
            data.update(channels=form.getlist("channels"), enabled=form.get("enabled") == "on")
            data = custom_checks.CheckDefinition.model_validate(data).model_dump()
            sample, expected = str(form.get("sample", "")), str(form.get("sample_expected", ""))
            if max(len(sample), len(expected)) > 10000:
                raise ValueError("sample text must be at most 10000 characters")
            channel = form.get("sample_channel", "push")
            if channel not in custom_checks.CHANNELS:
                raise ValueError("choose a supported test channel")
            fields = {"channel": channel}
            if form.get("sample_missing") != "on":
                fields[data["field"]] = sample
            if data["campaign"] and data["field"] != "campaign_name":
                # the test assumes a campaign this rule is scoped to
                fields["campaign_name"] = data["campaign"]
            result = custom_checks.evaluate([dict(data, enabled=True, id="preview", version=1)], fields,
                {"expectations": {data["field"]: expected}})["results"]
            preview = dict(result[0] if result else {"status": "not applicable", "reason": "this rule does not apply to the test channel"},
                sample=sample, sample_expected=expected, sample_channel=channel, sample_missing=form.get("sample_missing") == "on")
            if form.get("id"):
                data["id"] = str(uuid.UUID(form["id"]))
            return render_checks(request, user, org_id, draft=data, preview=preview)
        except ValueError as exc:
            return error(request, str(exc))

    @app.post("/checks/save")
    async def checks_save(request: Request, user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        admin(user, org_id)
        form = await request.form()
        try:
            check_id = str(uuid.UUID(form["id"])) if form.get("id") else None
            data = {k: form.get(k, "") for k in ("name", "field", "operator", "value", "severity", "effect", "campaign")}
            data.update(channels=form.getlist("channels"), enabled=form.get("enabled") == "on")
            with scoped_connection(user.id) as conn:
                saved = custom_checks.save_check(conn, org_id, user.id, data, check_id)
        except ValueError as exc:
            return error(request, str(exc))
        return RedirectResponse("/checks?saved=" + saved + "#rule-saved", status_code=303)

    @app.get("/api/custom-checks")
    def checks_api(user: CurrentUser = Depends(require_user), org_id: str = Depends(require_org)):
        with scoped_connection(user.id) as conn:
            return {"checks": custom_checks.list_checks(conn, org_id)}

    @app.post("/api/custom-checks")
    def save_checks_api(payload: dict, user: CurrentUser = Depends(require_user), org_id: str = Depends(require_org)):
        admin(user, org_id)
        data = dict(payload)
        try:
            check_id = str(uuid.UUID(data.pop("id"))) if data.get("id") else None
            with scoped_connection(user.id) as conn:
                saved = custom_checks.save_check(conn, org_id, user.id, data, check_id)
            return {"ok": True, "id": saved}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.get("/demo")
    def demo_page(request: Request, user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        with scoped_connection(user.id) as conn:
            snapshot = s.latest_brief(conn, org_id, "demo")
        return s.templates.TemplateResponse(request, "demo.html", {**s._nav(user, org_id), "active": "demo",
                "loaded": bool(snapshot), "channels": demo.CHANNELS})

    @app.get("/demo/brief.csv")
    def demo_download(user: CurrentUser | None = Depends(web_user)):
        if user is None:
            raise HTTPException(401, "sign in required")
        return Response(demo.brief_bytes(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="waffled-demo-brief.csv"'})

    @app.post("/demo/brief")
    async def demo_brief(request: Request, user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        with scoped_connection(user.id) as conn:
            await s._ingest_brief(conn, org_id, user.id, demo.brief_bytes(), "waffled-demo-brief.csv", "demo")
        return RedirectResponse("/demo", status_code=303)

    @app.post("/demo/check")
    def demo_check(request: Request, channel: str = Form(...), corrected: str = Form(""), user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        try:
            with scoped_connection(user.id) as conn:
                if not s.latest_brief(conn, org_id, "demo"):
                    raise ValueError("load the sample brief from the demo page first")
                run_id = s._process(conn, org_id, user.id, demo.capture_bytes(channel, corrected == "yes"),
                                    f"demo-{channel}-{'corrected' if corrected == 'yes' else 'wrong-offer'}.har", "demo", False)
        except ValueError as exc:
            return error(request, str(exc))
        return RedirectResponse(f"/runs/{run_id}", status_code=303)

    @app.get("/api/runs/{run_id}")
    def run_api(run_id: str, user: CurrentUser = Depends(require_user), org_id: str = Depends(require_org)):
        with scoped_connection(user.id) as conn:
            run = s.get_run(conn, org_id, run_id)
        if run is None:
            raise HTTPException(404, "check run not found")
        return run

    @app.post("/runs/{run_id}/acknowledge")
    def web_acknowledge(request: Request, run_id: str, rule_id: str = Form(...), acknowledged: str = Form("1"), user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            raise HTTPException(401, "sign in required")
        user, org_id = routed
        return s.acknowledge(user=user, org_id=org_id, run_id=run_id, rule_id=rule_id, acknowledged=acknowledged)

    @app.post("/runs/{run_id}/brief-pin")
    def web_brief_pin(request: Request, run_id: str, brief_row_key: str = Form(""), user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        s.brief_pin(user=user, org_id=org_id, run_id=run_id, brief_row_key=brief_row_key)
        return RedirectResponse(f"/runs/{run_id}", status_code=303)

    @app.post("/runs/{run_id}/recheck")
    def recheck(request: Request, run_id: str, user: CurrentUser | None = Depends(web_user)):
        routed = s._require_web(request, user)
        if isinstance(routed, RedirectResponse):
            return routed
        user, org_id = routed
        try:
            with scoped_connection(user.id) as conn:
                run = s.get_run(conn, org_id, run_id)
                if run is None:
                    raise HTTPException(404, "check run not found")
                row = conn.execute("SELECT raw_ref FROM capture WHERE org_id=%s AND id=%s", (org_id, run["capture_id"])).fetchone()
                path = (s.RAW_DIR / row["raw_ref"]).resolve()
                if not path.is_relative_to((s.RAW_DIR / org_id).resolve()) or not path.is_file():
                    raise ValueError("the original capture is not available on this server. upload a new capture")
                new_id = s._process(conn, org_id, user.id, path.read_bytes(), run["filename"], run["vendor"], False)
        except ValueError as exc:
            return error(request, str(exc))
        return RedirectResponse(f"/runs/{new_id}", status_code=303)
