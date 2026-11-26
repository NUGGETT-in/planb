"""
the product surface: run a check, see the verdict, browse history.

the product name is waffled (user, 10 sep 2026); the existing account, cookie and
storage identifiers stay compatible through the rename. every capture and verdict
is persisted, so the site accumulates history and future features (timelines, flows,
the saves counter) have a home to grow into.

multi-tenant now: every request resolves to a signed-in user and one
organisation, and every store.py call carries that org_id. the extension and
scripts authenticate with a bearer token (`require_user`/`require_org`); a
human in a browser tab carries the same session as cookies instead
(`web_user`/`web_org`), because a clicked link or a redirect never attaches an
Authorization header. see app/auth.py for why the two paths exist and how a
cookie session refreshes itself.

one entry point does the check work now: POST /api/check, json in/out, for
the extension's automatic capture and for scripts. the manual "upload a HAR
file" browser form (POST /check) was retired (pavan, 23 sep 2026): the
extension's automatic capture is the intended way in, and a second, weaker
door in the same product was worth cutting rather than maintaining.
"""

import json
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from psycopg import Connection, DataError

from app.acknowledge import campaign_key, decorate_run
from app.auth import (CurrentUser, SignInUnavailable, clear_session_cookies, list_memberships, require_org,
                      require_user, set_session_cookies, token_shaped, web_org, web_user)
from app.check_engine import run_checks
from app.db import scoped_connection
from app.extraction import extract_campaign
from app.har_parser import parse_har
from app.brief import brief_as_campaign, parse_brief
from app.brief_drive import extract_sheet_id, fetch_sheet_bytes
from app.brief_match import resolve as resolve_brief
from app.store import (clear_brief_pin, get_acknowledgements, get_brief_pin, get_run,
                       latest_brief, list_briefs, list_history, list_runs, save_brief,
                       save_capture, save_check_run, set_acknowledgement,
                       set_brief_pin)

from app.deployment import storage_path

RAW_DIR = storage_path("raw_uploads")
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """say where the data lives, on every boot.

    the residency guard itself lives in the pool (app/db.py) and fires lazily,
    on the first query - which means it can land in the middle of a request
    log where nobody reads it. saying it at startup puts it above everything
    else in the terminal, where whoever launched the server will see it.
    """
    from app.deployment import validate_production
    validate_production()
    from app.residency import describe
    print(f"waffled database: {describe(os.environ.get('DATABASE_URL', ''))}")
    yield


def _docs_settings() -> dict:
    """the interactive api docs list every route and its parameters. useful on a
    laptop, a free map of the service for anyone on a public address. opt in with
    PLANB_API_DOCS=1."""
    if os.environ.get("PLANB_API_DOCS") == "1":
        return {}
    return {"docs_url": None, "redoc_url": None, "openapi_url": None}


app = FastAPI(title="waffled", lifespan=_lifespan, **_docs_settings())


def _refused(request: Request, status: int, message: str, detail: str):
    """a page for a person who asked for one, json for everything else."""
    if "text/html" in request.headers.get("accept", ""):
        return templates.TemplateResponse(request, "error.html",
                                          {"message": message, "detail": detail}, status_code=status)
    return JSONResponse({"detail": detail}, status_code=status)


@app.exception_handler(DataError)
async def _unstorable_input(request: Request, exc: DataError):
    """postgres refuses some text outright (a null byte is the usual one). that is
    the sender's input, not a server fault, so it is a 422 and not a crash."""
    return _refused(request, 422, "that action could not finish.",
                    "part of what was sent could not be stored. remove unusual characters or "
                    "shorten any very long values, then try again.")


@app.exception_handler(SignInUnavailable)
async def _sign_in_unavailable(request: Request, exc: SignInUnavailable):
    return _refused(request, 503, "sign-in is temporarily unavailable.",
                    "waffled could not reach its sign-in service. nothing was lost. try again in a moment.")

# the browser extension posts to /api/check from a chrome-extension:// origin,
# carrying its own bearer token rather than a cookie, so no site cookie could
# leak to it even by accident. only that scheme is allowed; regular websites
# still cannot call the api cross-origin.
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

# allow_private_network answers chrome's private-network-access preflight -
# without it, an extension page calling localhost fails as plain "Failed to fetch".
app.add_middleware(CORSMiddleware, allow_origin_regex=r"chrome-extension://.*",
                   allow_methods=["GET", "POST"], allow_headers=["*"],
                   allow_private_network=True)


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d %b %H:%M")


def _process(conn: Connection, org_id: str, user_id: str, data: bytes, filename: str,
            vendor: str, network: bool, brief_id: str = "") -> str:
    """the whole pipeline: archive raw, parse, extract, check, persist. returns run id.
    raises ValueError with a plain message for bad input."""
    if len(data) > 100 * 1024 * 1024:
        raise ValueError("that HAR is over 100 mb. capture a shorter session.")

    org_dir = RAW_DIR / org_id
    org_dir.mkdir(parents=True, exist_ok=True)
    raw_name = f"{int(time.time())}_{uuid.uuid4().hex[:8]}.har"
    (org_dir / raw_name).write_bytes(data)  # raw before parse, always

    capture = parse_har(data)
    extracted = extract_campaign(capture, vendor=vendor)

    # the brief is looked up once, here, and the snapshot it returns is what the
    # rules compare against. reading the sheet live at every render would mean an
    # unchanged capture could change its verdict, which the determinism rule
    # forbids - so the snapshot is fixed at check time and stored with the run.
    key = campaign_key(vendor, extracted.get("fields", {}))
    snapshot = latest_brief(conn, org_id, vendor)
    if brief_id:
        selected = conn.execute("SELECT * FROM brief WHERE id::text=%s AND org_id=%s AND vendor=%s",
                                (brief_id, org_id, vendor)).fetchone()
        if selected is None:
            raise ValueError("the selected sheet snapshot is unavailable in this workspace. select it again")
        snapshot = {**selected, "brief_id": str(selected["id"])}
    match = resolve_brief(vendor, extracted.get("fields", {}),
                          (snapshot or {}).get("campaigns", {}), get_brief_pin(conn, org_id, key))
    brief = match["brief"]
    if brief is not None and snapshot:
        brief = dict(brief, brief_id=snapshot["brief_id"],
                     content_hash=snapshot["content_hash"])
    elif snapshot and match["reason"]:
        # a sheet exists but this campaign's row could not be identified. that is
        # a different problem from having no sheet, and says so.
        brief = {"unmatched_reason": match["reason"]}

    # the account's own collected campaigns, so a finding can say what catching
    # it was worth. a draft carries a segment definition, never a headcount, so
    # this is the only honest source of an audience size - and with no history
    # the findings still stand, each saying it could not be sized rather than
    # reporting a zero that reads as "free". see app/pricing.py.
    from app.custom_checks import builtin_overrides, builtin_settings
    settings = builtin_settings(conn, org_id)
    disabled = {rid: value["state"] for rid, value in settings.items() if value["state"] != "enabled"}
    # the workspace's own limits and strictness. recorded with the run (in
    # builtin_settings below), so a verdict always says which numbers it used.
    verdict = run_checks(extracted, network=network, brief=brief,
                         history=list_history(conn, org_id), disabled_rules=disabled,
                         overrides=builtin_overrides(settings))
    from app.custom_checks import evaluate, list_checks
    from app.check_engine import roll_up
    custom = evaluate(list_checks(conn, org_id), extracted.get("fields", {}), brief)
    passed = verdict["checks_run"] - len(verdict["findings"]) + custom["passed"]
    verdict["findings"].extend(custom["findings"])
    verdict["not_verified"].extend(custom["not_verified"])
    verdict["checks_run"] += custom["passed"] + len(custom["findings"])
    verdict["verdict"] = roll_up(verdict["findings"], passed)
    verdict["context"] = {
        "custom_checks": custom["results"], "custom_fingerprint": custom["fingerprint"],
        "builtin_settings": settings,
        "brief_id": (snapshot or {}).get("brief_id", ""),
        "brief_hash": (snapshot or {}).get("content_hash", ""),
        "brief_filename": (snapshot or {}).get("filename", ""),
        "brief_matched": match["matched"], "brief_match_reason": match["reason"],
        "network_enabled": network,
        # which checks ran and found nothing, by id and plain name. kept in
        # context (jsonb) so no schema change is needed; app/presentation.py
        # reads it to list what passed.
        "passed": verdict.get("passed", []) + [r["rule_id"] for r in custom["results"] if r["status"] == "passed"],
    }

    capture_id = save_capture(conn, org_id, user_id, filename, vendor, f"{org_id}/{raw_name}", extracted)
    return save_check_run(conn, org_id, capture_id, verdict)


def _brief_context(conn: Connection, org_id: str, run: dict) -> dict:
    """what to say on a run page about the intent it was checked against.

    the snapshot used at check time is named in the findings themselves. this
    resolves again against what is on file now, so a sheet edited since the run
    is reported as exactly that, and an unmatched campaign can offer the human a
    list of rows to pin rather than a dead end.
    """
    saved = run.get("context", {})
    used_hash, used_id = saved.get("brief_hash", ""), saved.get("brief_id", "")
    for finding in run.get("findings", []):
        evidence = finding.get("evidence")
        if isinstance(evidence, dict) and evidence.get("brief_hash"):
            used_hash = evidence["brief_hash"]
            used_id = evidence.get("brief_id", "")
            break

    key = campaign_key(run["vendor"], run["fields"], run["id"])
    pin = get_brief_pin(conn, org_id, key)
    snapshot = latest_brief(conn, org_id, run["vendor"])
    match = resolve_brief(run["vendor"], run["fields"],
                          (snapshot or {}).get("campaigns", {}), pin)
    return {
        "campaign_key": key,
        "have_sheet": bool(snapshot),
        "filename": saved.get("brief_filename") or (snapshot or {}).get("filename", ""),
        "on_file_hash": (snapshot or {}).get("content_hash", ""),
        "used_hash": used_hash,
        "used_id": used_id,
        "matched": match["matched"],
        "matched_how": match["reason"],
        "matched_key": match["key"],
        "candidates": match["candidates"],
        "pinned_to": pin,
        "changed_since": bool(used_hash and snapshot
                              and snapshot.get("content_hash") != used_hash),
    }


# HEAD as well as GET: uptime monitors and some load balancers probe with HEAD,
# and a 405 there reads as "down" while the service is perfectly well.
@app.api_route("/healthz", methods=["GET", "HEAD"])
def healthz() -> dict:
    return {"status": "ok", "phase": 1}


# ---------------------------------------------------------------------------
# auth: signup/login happen client-side against supabase auth directly (the
# anon key is safe in a browser - RLS is what actually gates data, not the
# key). this backend's job is just to turn the tokens that comes back into an
# httpOnly cookie session, and to run the one-time bootstrap steps a fresh
# account needs (an organisation to belong to, any invites waiting on its
# email).
# ---------------------------------------------------------------------------

@app.get("/login")
def login_page(request: Request):
    from app.auth import SUPABASE_ANON_KEY, SUPABASE_URL
    from app.v1 import google_enabled
    return templates.TemplateResponse(request, "login.html", {
        "supabase_url": SUPABASE_URL, "supabase_anon_key": SUPABASE_ANON_KEY,
        "google_enabled": google_enabled(),
    })


@app.get("/auth/callback")
def auth_callback(request: Request):
    """where google sends someone back, by way of supabase.

    it renders a page and nothing else. the tokens arrive in the url fragment,
    which a browser never transmits, so this route cannot see them even in
    principle - no access log, proxy or referer header on the path here can
    hold a session. the page reads them client-side and posts them to
    /auth/session, the same door password sign-in already uses.
    """
    return templates.TemplateResponse(request, "auth_callback.html", {})


INVITE_COOKIE = "planb-invite"


def _accept_invite(response, user_id: str, token: str) -> str | None:
    """join the organisation behind an invite link, if this signed-in person is
    the one it was sent to. the link is the key: an address alone no longer
    gets anyone in (see the invites_by_link_only migration). on success the new
    workspace becomes the active one, so they land where they were invited."""
    if not token or len(token) > 200:
        return None
    with scoped_connection(user_id) as conn:
        org_id = conn.execute("SELECT accept_invite(%s) AS org_id", (token,)).fetchone()["org_id"]
    if org_id:
        response.set_cookie("sb-active-org", str(org_id), max_age=60 * 60 * 24 * 365,
                            path="/", samesite="lax")
    return str(org_id) if org_id else None


@app.post("/auth/session")
def auth_session(request: Request, payload: dict):
    """the login page calls supabase auth itself, then hands the resulting
    tokens here to become a cookie session. accepts only the two token
    strings - never credentials, which this backend never sees."""
    access_token = payload.get("access_token", "")
    refresh_token = payload.get("refresh_token", "")
    if not access_token or not refresh_token:
        raise HTTPException(status_code=422, detail="missing tokens")
    # a token is a short run of url-safe characters. anything else (a number, a
    # list, a line break, an emoji) is not one, and must not reach a header or a
    # cookie: both reject it by raising, which used to surface as a 500.
    if not (isinstance(access_token, str) and isinstance(refresh_token, str)
            and token_shaped(access_token) and token_shaped(refresh_token)):
        raise HTTPException(status_code=401, detail="session expired or invalid, sign in again")

    from app.auth import _verify
    user = _verify(access_token)
    if user is None:
        raise HTTPException(status_code=401, detail="session expired or invalid, sign in again")
    response = JSONResponse({"ok": True})
    set_session_cookies(response, access_token, refresh_token)
    # someone who opened an invite link before signing in carries its token in
    # a cookie, so the invite is still theirs once they have an account.
    invite_token = request.cookies.get(INVITE_COOKIE, "")
    if invite_token:
        _accept_invite(response, user.id, invite_token)
        response.delete_cookie(INVITE_COOKIE, path="/")
    return response


@app.post("/auth/logout")
def auth_logout():
    from fastapi.responses import JSONResponse
    response = JSONResponse({"ok": True})
    clear_session_cookies(response)
    return response


def _can_create_workspace(user_id):
    with scoped_connection(user_id) as conn:
        return conn.execute("SELECT workspace_creation_allowed() AS allowed").fetchone()["allowed"]


@app.get("/onboarding")
def onboarding_page(request: Request, user: CurrentUser | None = Depends(web_user)):
    if user is None:
        return RedirectResponse(url="/login")
    if web_org(request, user) is not None:
        return RedirectResponse(url="/")
    allowed = _can_create_workspace(user.id)
    return templates.TemplateResponse(request, "onboarding.html", {"email": user.email, "creation_allowed": allowed})


@app.post("/onboarding")
def onboarding_submit(user: CurrentUser | None = Depends(web_user), org_name: str = Form(...)):
    if user is None:
        return RedirectResponse(url="/login", status_code=303)
    name = org_name.strip() or "my organisation"
    with scoped_connection(user.id) as conn:
        if not conn.execute("SELECT workspace_creation_allowed() AS allowed").fetchone()["allowed"]:
            raise HTTPException(403, "ask your pilot workspace admin for an invitation")
        conn.execute("SELECT create_organization(%s)", (name,))
    return RedirectResponse(url="/welcome", status_code=303)


def _require_web(request: Request, user: CurrentUser | None) -> tuple[CurrentUser, str] | RedirectResponse:
    if user is None:
        return RedirectResponse(url="/login", status_code=303)
    org_id = web_org(request, user)
    if org_id is None:
        return RedirectResponse(url="/onboarding", status_code=303)
    return user, org_id


def _nav(user: CurrentUser, org_id: str) -> dict:
    """the bits every signed-in page passes to base.html: who they are, the
    org switcher's own data, and the current org's own name and the caller's
    role in it - so the nav can say which organisation and role a page is
    acting as, not just offer a dropdown once there is more than one to pick
    from. one place so a page can't render the nav with a stale or missing
    org list."""
    orgs = list_memberships(user.id)
    current = next((o for o in orgs if o["id"] == org_id), None)
    return {"user": user, "orgs": orgs, "current_org_id": org_id,
            "current_org_name": current["name"] if current else "",
            "current_role": current["role"] if current else ""}


@app.post("/switch-org")
def switch_org(user: CurrentUser | None = Depends(web_user), org_id: str = Form(...),
              next: str = Form("/")):
    """the web nav's org switcher. re-checks membership rather than trusting
    the form - the same defence require_org applies to X-Org-Id - and remembers
    the choice in a cookie web_org already knows how to read."""
    if user is None:
        return RedirectResponse(url="/login", status_code=303)
    if org_id not in {o["id"] for o in list_memberships(user.id)}:
        raise HTTPException(status_code=403, detail="not a member of that organisation")
    next = next if next.startswith("/") and not next.startswith("//") and "\\" not in next else "/"
    response = RedirectResponse(url=next or "/", status_code=303)
    response.set_cookie("sb-active-org", org_id, max_age=60 * 60 * 24 * 365,
                        path="/", samesite="lax")
    return response


def _invites(conn: Connection, org_id: str) -> list[dict]:
    """every invite this org has sent, newest first. org_invite's own RLS
    policy (org_invite_admin_select) already limits this to an admin of the
    org - a member who somehow reached this query gets nothing back, not an
    error, which is why the route above gates on role before calling it."""
    rows = conn.execute(
        "SELECT email, role, created_at, accepted_at, token, expires_at FROM org_invite "
        "WHERE org_id = %s ORDER BY created_at DESC", (org_id,),
    ).fetchall()
    now = datetime.now(timezone.utc)
    return [dict(row, when=_when(row["created_at"].timestamp()),
                 expired=bool(row["expires_at"] and row["expires_at"] <= now))
            for row in rows]


def _invite_link(request: Request, token: str) -> str:
    """the url to hand the invitee.

    built from the request the admin is on, so it is right on a laptop
    (`http://localhost:8321/...`) and right behind a domain without anything
    to configure. PLANB_BASE_URL overrides it for the case the request cannot
    know about - a proxy that terminates tls, where the app sees http.
    """
    base = os.environ.get("PLANB_BASE_URL", "").rstrip("/") or str(request.base_url).rstrip("/")
    return f"{base}/invite/{token}"


def _members(conn: Connection, org_id: str, me: str) -> list[dict]:
    """everyone in this organisation. `org_members` is gated on membership, so
    a member sees the list too - knowing who else is in the room is not an
    admin-only fact, and hiding it would only make the product feel smaller."""
    rows = conn.execute("SELECT * FROM org_members(%s)", (org_id,)).fetchall()
    return [dict(row, when=_when(row["joined_at"].timestamp()),
                 is_me=str(row["user_id"]) == str(me)) for row in rows]


def _admin_count(members: list[dict]) -> int:
    # so the page can say "the only admin" rather than offering a button whose
    # only possible outcome is the database refusing it.
    return sum(1 for member in members if member["role"] == "admin")


@app.get("/team")
def team_page(request: Request, user: CurrentUser | None = Depends(web_user)):
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed
    context = {"active": "team", **_nav(user, org_id)}
    with scoped_connection(user.id) as conn:
        context["members"] = _members(conn, org_id, user.id)
        context["admin_count"] = _admin_count(context["members"])
        if context["current_role"] == "admin":
            context["invites"] = _invites(conn, org_id)
    return templates.TemplateResponse(request, "team.html", context)


@app.post("/team/role")
def team_set_role(request: Request, user: CurrentUser | None = Depends(web_user),
                  member_id: str = Form(...), role: str = Form(...)):
    """promoting or demoting a teammate.

    separate from inviting on purpose: "let this person in" and "change what
    this person can do" are different intentions, and they used to ride the
    same button. the database refuses to leave an organisation with no admin,
    so the one click that could lock everyone out is answered with a reason.
    """
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed
    context = {"active": "team", **_nav(user, org_id)}
    try:
        with scoped_connection(user.id) as conn:
            conn.execute("SELECT set_member_role(%s, %s, %s)", (org_id, member_id, role))
    except Exception as error:
        context["error"] = str(error).strip().splitlines()[0]
    else:
        context["role_changed"] = role
    # re-read after the change so the page shows what is true now, including
    # the caller's own role if they just changed it.
    context.update(_nav(user, org_id))
    context["active"] = "team"
    with scoped_connection(user.id) as conn:
        context["members"] = _members(conn, org_id, user.id)
        context["admin_count"] = _admin_count(context["members"])
        if context["current_role"] == "admin":
            context["invites"] = _invites(conn, org_id)
    return templates.TemplateResponse(request, "team.html", context)


@app.post("/team/invite")
def team_invite(request: Request, user: CurrentUser | None = Depends(web_user),
                email: str = Form(...), role: str = Form("member")):
    """the page version of /api/org/invite: same function underneath, but
    answered as the page a human just submitted a form on, with the invite
    list underneath it, rather than raw json."""
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed
    context = {"active": "team", **_nav(user, org_id)}
    try:
        with scoped_connection(user.id) as conn:
            row = conn.execute("SELECT invite_to_organization(%s, %s, %s) AS id",
                              (org_id, email.strip(), role)).fetchone()
            token = conn.execute("SELECT token FROM org_invite WHERE id = %s",
                                (row["id"],)).fetchone()["token"]
            context["invited"] = email.strip()
            context["invite_link"] = _invite_link(request, token)
            context["invites"] = _invites(conn, org_id)

        # the invite is already written and already usable through the link
        # above. mail is a notification on top of it, so its failure is
        # reported rather than raised - the admin needs to know whether they
        # still have to message this person themselves.
        from app.mailer import send_invite
        context["mail"] = send_invite(email.strip(), context["current_org_name"], role,
                                      context["invite_link"], invited_by=user.email)
    except Exception as error:
        # invite_to_organization raises a plain message ("only an admin can
        # invite to this organization") for the one case the role check above
        # cannot already rule out - a non-admin somehow posting here directly.
        context["error"] = str(error).strip().splitlines()[0]
        if context["current_role"] == "admin":
            with scoped_connection(user.id) as conn:
                context["invites"] = _invites(conn, org_id)
    return templates.TemplateResponse(request, "team.html", context)


@app.get("/invite/{token}")
def invite_landing(request: Request, token: str,
                   user: CurrentUser | None = Depends(web_user)):
    """what an invited person opens, before they have an account.

    deliberately public: the invitee cannot be signed in yet, so no row level
    security policy could let them read their own invite. `invite_by_token` is
    a security-definer function that returns only the organisation's name, the
    invited address and the role - never the org's id, and none of its data.

    the token is the key, and only for the address it was sent to: opening it
    while signed in as that address joins the organisation, while a link
    forwarded to the wrong person tells them who invited whom and refuses to
    let them in. someone not signed in yet keeps the token in a short-lived
    cookie, and /auth/session accepts it once they have an account.
    """
    from app.db import service_connection

    with service_connection() as conn:
        found = conn.execute(
            "SELECT * FROM invite_by_token(%s)", (token,)).fetchone()

    context = {"invite": found, "signed_in_as": user.email if user else ""}
    if found and user and user.email.lower() == found["email"].lower():
        response = RedirectResponse("/", status_code=303)
        if not found["accepted"] and not found["expired"]:
            _accept_invite(response, user.id, token)
        return response
    response = templates.TemplateResponse(request, "invite.html", context)
    if found and not user and not found["accepted"] and not found["expired"]:
        response.set_cookie(INVITE_COOKIE, token, max_age=60 * 60 * 24 * 7, httponly=True,
                            samesite="lax", path="/", secure=os.environ.get("ENV") == "production")
    return response


@app.get("/")
def index(request: Request, user: CurrentUser | None = Depends(web_user)):
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed
    nav = _nav(user, org_id)
    from app.welcome import setup_steps, workspace_facts
    with scoped_connection(user.id) as conn:
        recent = list_runs(conn, org_id, limit=5)
        snapshot = latest_brief(conn, org_id, "moengage")
        from app.custom_checks import list_checks
        custom_count = sum(c["enabled"] for c in list_checks(conn, org_id))
        setup = setup_steps(workspace_facts(conn, org_id, nav["current_role"] == "admin"))
    return templates.TemplateResponse(request, "index.html", {
        "active": "check", "recent": recent, "snapshot": snapshot, "custom_count": custom_count,
        "setup": setup, **nav,
    })


@app.get("/welcome")
def welcome(request: Request, user: CurrentUser | None = Depends(web_user)):
    """the getting-started checklist a new workspace lands on. see app/welcome.py."""
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed
    nav = _nav(user, org_id)
    from app.welcome import setup_steps, workspace_facts
    with scoped_connection(user.id) as conn:
        facts = workspace_facts(conn, org_id, nav["current_role"] == "admin")
    return templates.TemplateResponse(request, "welcome.html", {
        "active": "", "setup": setup_steps(facts), "has_demo": facts["has_demo"], **nav,
    })


@app.get("/runs/{run_id}")
def run_page(request: Request, run_id: str, user: CurrentUser | None = Depends(web_user)):
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed
    with scoped_connection(user.id) as conn:
        run = get_run(conn, org_id, run_id)
        if run is None:
            return templates.TemplateResponse(request, "error.html", {
                "message": "no such check run.",
                "detail": "the link may be stale, or this run belongs to a different "
                          "organisation. every run your organisation has made is in history.",
            }, status_code=404)
        key = campaign_key(run["vendor"], run["fields"], run["id"])
        view = decorate_run(run, get_acknowledgements(conn, org_id, key))
        brief = _brief_context(conn, org_id, run)
    # findings' evidence rendered as compact json for the page
    for finding in view["findings"]:
        if isinstance(finding.get("evidence"), (dict, list)):
            finding["evidence"] = json.dumps(finding["evidence"], ensure_ascii=False)
    from app.summary import build_summary
    return templates.TemplateResponse(request, "result.html", {
        "active": "check", "run": run, "when": _when(run["created_at"]), **_nav(user, org_id),
        "findings": view["findings"], "outstanding": view["outstanding"],
        "saving_rupees": view["saving_rupees"], "sizing_note": view["sizing_note"],
        "campaign_key": key, "brief": brief,
        "extracted_keys": sorted(run["fields"].keys()),
        "summary": build_summary(run["fields"]),
    })


@app.get("/history")
def history(request: Request, user: CurrentUser | None = Depends(web_user),
            q: str = "", channel: str = "", verdict: str = "", page: int = 1):
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed
    page = max(1, min(page, 100000))
    with scoped_connection(user.id) as conn:
        runs = list_runs(conn, org_id, limit=51, query=q[:200], channel=channel, verdict=verdict, offset=(page-1)*50)
    more = len(runs) > 50
    runs = runs[:50]
    for r in runs:
        r["when"] = _when(r["created_at"])
    return templates.TemplateResponse(request, "history.html", {
        "active": "history", "runs": runs, **_nav(user, org_id),
        "q": q, "channel": channel, "verdict_filter": verdict, "page": page,
        "previous": str(request.url.include_query_params(page=page-1)) if page > 1 else "",
        "next_page": str(request.url.include_query_params(page=page+1)) if more else "",
    })


@app.post("/api/collect")
def collect_endpoint(
    user: CurrentUser = Depends(require_user),
    org_id: str = Depends(require_org),
    start_date: str = Form(...),
    end_date: str = Form(...),
    workspace_id: str = Form(""),
    api_key: str = Form(""),
    data_center: str = Form("api-01"),
) -> dict:
    """pull campaign history from moengage's documented stats api (read-only) and
    store it. credentials come from the form or, if blank, from the environment
    (MOENGAGE_WORKSPACE_ID / MOENGAGE_API_KEY / MOENGAGE_DC) so keys need not
    transit the browser."""
    import os

    from app.collector import collect_moengage_stats
    from app.enrich import enrich_records, fetch_campaign_directory
    from app.store import save_history

    workspace_id = workspace_id.strip() or os.environ.get("MOENGAGE_WORKSPACE_ID", "")
    api_key = api_key.strip() or os.environ.get("MOENGAGE_API_KEY", "")
    data_center = data_center.strip() or os.environ.get("MOENGAGE_DC", "api-01")
    if not workspace_id or not api_key:
        raise HTTPException(status_code=422, detail="no moengage keys: pass them in the form "
                            "or set MOENGAGE_WORKSPACE_ID and MOENGAGE_API_KEY in the environment.")

    result = collect_moengage_stats(workspace_id, api_key, data_center, start_date, end_date)
    enriched = 0
    enrich_detail = ""
    if result["records"]:
        # the stats api returns no names or channels; the documented campaigns
        # api does. best-effort - a failure here never loses collected stats.
        lookup = fetch_campaign_directory(workspace_id, api_key, data_center)
        enriched = enrich_records(result["records"], lookup["directory"])
        enrich_detail = lookup["detail"]
    with scoped_connection(user.id) as conn:
        stored = save_history(conn, org_id, result["records"]) if result["records"] else 0
    return {"ok": result["ok"], "detail": result["detail"],
            "campaigns_collected": len(result["records"]), "stored": stored,
            "pages": result["pages"],
            "enriched": enriched, "enrich_detail": enrich_detail}


def _apply_report_rows(conn: Connection, org_id: str, rows: list) -> dict:
    """name the collected campaigns from a report's rows.

    the stats api returns numbers with no names or channels, so an audit built
    from it alone says "campaign 69b4256..." where it should say what the
    campaign was called. a dashboard report export is the documented way to fill
    that in, and this is the one place it happens - both doors below reach it.
    """
    from app.enrich import enrich_records
    from app.report_ingest import directory_from_rows
    from app.store import list_history, save_history

    directory = directory_from_rows(rows)
    records = list_history(conn, org_id)
    enriched = enrich_records(records, directory)
    if enriched:
        save_history(conn, org_id, records)
    return {"rows": len(rows), "directory_size": len(directory), "enriched": enriched}


def _report_credentials(workspace_id: str, api_key: str, data_center: str) -> tuple:
    """form first, environment second, so keys need not transit the browser."""
    import os

    workspace_id = workspace_id.strip() or os.environ.get("MOENGAGE_WORKSPACE_ID", "")
    api_key = api_key.strip() or os.environ.get("MOENGAGE_API_KEY", "")
    data_center = data_center.strip() or os.environ.get("MOENGAGE_DC", "api-01")
    if not workspace_id or not api_key:
        raise ValueError("no moengage keys: pass them in the form or set "
                         "MOENGAGE_WORKSPACE_ID and MOENGAGE_API_KEY in the environment.")
    return workspace_id, api_key, data_center


def _report_page_context(conn: Connection, org_id: str, outcome: dict | None = None) -> dict:
    """the page's own state: why anyone would import a report at all.

    it counts the collected campaigns still missing a name, because that number
    is the whole reason this screen exists - and after an import it is the
    measure of whether it worked.
    """
    from app.store import list_history

    history = list_history(conn, org_id)
    unnamed = [r for r in history if not (r.get("name") or "").strip()]
    return {
        "active": "audit", "outcome": outcome,
        "collected": len(history),
        "unnamed": len(unnamed),
        "sample_unnamed": [r["campaign_id"] for r in unnamed[:5]],
    }


@app.get("/report-import")
def report_import_page(request: Request, user: CurrentUser | None = Depends(web_user)):
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed
    with scoped_connection(user.id) as conn:
        context = _report_page_context(conn, org_id)
    context.update(_nav(user, org_id))
    return templates.TemplateResponse(request, "report_import.html", context)


@app.post("/report-import")
async def report_import_form(
    request: Request,
    user: CurrentUser | None = Depends(web_user),
    file: UploadFile = File(None),
    filename: str = Form(""),
    workspace_id: str = Form(""),
    api_key: str = Form(""),
    data_center: str = Form("api-01"),
):
    """two doors, because moengage has two: a report created with email delivery
    cannot be fetched through the rest api at all ("Requested Report can't be
    exported through REST API"), so the file the team was mailed is the capture.
    a report created with rest-api delivery can be fetched by name.
    """
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed

    from app.report_ingest import download_campaign_report, ingest_report_bytes

    def problem(detail):
        return templates.TemplateResponse(request, "error.html", {
            "message": "that report could not be imported.", "detail": detail,
        }, status_code=422)

    data = await file.read() if file is not None else b""
    if data:
        result = ingest_report_bytes(file.filename or "report.zip", data)
    elif filename.strip():
        try:
            workspace_id, api_key, data_center = _report_credentials(
                workspace_id, api_key, data_center)
        except ValueError as error:
            return problem(str(error))
        result = download_campaign_report(workspace_id, api_key, data_center, filename.strip())
    else:
        return problem("choose the report file you were mailed, or give the filename of a "
                       "report created with rest-api delivery.")

    if not result["ok"]:
        return problem(result["detail"])

    with scoped_connection(user.id) as conn:
        outcome = dict(_apply_report_rows(conn, org_id, result["rows"]), detail=result["detail"])
        context = _report_page_context(conn, org_id, outcome)
    context.update(_nav(user, org_id))
    return templates.TemplateResponse(request, "report_import.html", context)


@app.post("/api/report-import")
def report_import(
    user: CurrentUser = Depends(require_user),
    org_id: str = Depends(require_org),
    filename: str = Form(...),
    workspace_id: str = Form(""),
    api_key: str = Form(""),
    data_center: str = Form("api-01"),
) -> dict:
    """fetch a campaign report the team created in the moengage dashboard with
    rest-api delivery. the browser form at /report-import runs the same ingest
    and also takes the file directly, which is the only route for an
    email-delivered report."""
    from app.report_ingest import download_campaign_report

    try:
        workspace_id, api_key, data_center = _report_credentials(
            workspace_id, api_key, data_center)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))

    result = download_campaign_report(workspace_id, api_key, data_center, filename.strip())
    if not result["ok"]:
        return {"ok": False, "detail": result["detail"], "rows": 0, "enriched": 0}

    with scoped_connection(user.id) as conn:
        outcome = _apply_report_rows(conn, org_id, result["rows"])
    return dict({"ok": True, "detail": result["detail"]}, **outcome)


@app.get("/audit-report")
def audit_report(request: Request, user: CurrentUser | None = Depends(web_user),
                 customer: str = "your company", period: str = "collected window"):
    """the paid deliverable, rendered live from everything stored: collected
    history (real waste math) plus blocked pre-send checks.

    on screen this carries a small back-to-the-app toolbar (report.py marks it
    .noprint), so the document the browser prints is exactly the file that
    gets forwarded to a recipient's boss."""
    from fastapi.responses import HTMLResponse

    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed

    from app.audit import assemble_audit
    from app.report import render_report

    with scoped_connection(user.id) as conn:
        html = render_report(
            assemble_audit(conn, org_id, customer, period), back_href="/",
        )
        return HTMLResponse(html)


@app.post("/api/acknowledge")
def acknowledge(
    user: CurrentUser = Depends(require_user),
    org_id: str = Depends(require_org),
    run_id: str = Form(...),
    rule_id: str = Form(...),
    acknowledged: str = Form(""),
) -> dict:
    """tick a finding off as intentional, or tick it back on.

    the judgement is stored against the campaign, not the run, so re-checking
    the same campaign keeps it. nothing about the stored verdict changes: this
    only affects how a run is read back.
    """
    with scoped_connection(user.id) as conn:
        run = get_run(conn, org_id, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"no check run '{run_id}'.")

        known = {f.get("rule_id") for f in run["findings"]}
        if rule_id not in known:
            raise HTTPException(
                status_code=422,
                detail=f"'{rule_id}' is not a finding on this run. it has: "
                       f"{', '.join(sorted(known)) or 'no findings'}.")

        key = campaign_key(run["vendor"], run["fields"], run["id"])
        is_on = str(acknowledged).strip().lower() in ("1", "true", "yes", "on")
        set_acknowledgement(conn, org_id, user.id, key, rule_id, is_on)

        view = decorate_run(run, get_acknowledgements(conn, org_id, key))
    return {"ok": True, "campaign_key": key, "rule_id": rule_id,
            "acknowledged": is_on, "outstanding": view["outstanding"],
            "order": [f["rule_id"] for f in view["findings"]]}


@app.post("/api/brief-pin")
def brief_pin(
    user: CurrentUser = Depends(require_user),
    org_id: str = Depends(require_org),
    run_id: str = Form(...),
    brief_row_key: str = Form(""),
) -> dict:
    """confirm which sheet row this campaign is, or clear that confirmation.

    the sheet carries no moengage id - a brief is written before the campaign
    exists - so channel and name are all there is to match on, and a small share
    of real campaigns share both. rather than guess between them, waffled asks
    once and remembers the answer against the campaign's own id.
    """
    with scoped_connection(user.id) as conn:
        run = get_run(conn, org_id, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"no check run '{run_id}'.")
        key = campaign_key(run["vendor"], run["fields"], run["id"])

        if not brief_row_key:
            clear_brief_pin(conn, org_id, key)
            return {"ok": True, "campaign_key": key, "pinned_to": ""}

        snapshot = latest_brief(conn, org_id, run["vendor"]) or {"campaigns": {}}
        if brief_row_key not in snapshot["campaigns"]:
            raise HTTPException(
                status_code=422,
                detail=f"'{brief_row_key}' is not a row in the current brief. re-upload "
                       "the sheet, or pick one of the candidates offered on the run.")
        set_brief_pin(conn, org_id, key, brief_row_key)
    return {"ok": True, "campaign_key": key, "pinned_to": brief_row_key,
            "detail": "re-run the check to compare against that row."}


def _brief_problems(loaded: dict | None) -> dict:
    """the rulepack run against what the brief asks for.

    computed from the snapshot on every render rather than only at upload, so
    the page says the same thing on a refresh as it did the moment the sheet
    was loaded. cheap: it is the same field dict the checks already take.
    """
    problems = {}
    for key, entry in ((loaded or {}).get("campaigns", {}) or {}).items():
        if entry.get("ambiguous"):
            continue
        verdict = run_checks(brief_as_campaign(entry), input_kind="brief")
        if verdict["findings"]:
            problems[key] = {
                "campaign_name": entry.get("campaign_name", ""),
                "verdict": verdict["verdict"],
                "findings": [{"rule_id": f["rule_id"], "severity": f["severity"],
                              "message": f["message"]} for f in verdict["findings"]],
            }
    return problems


def _brief_page_context(conn: Connection, org_id: str, vendor: str = "moengage",
                        unsendable: dict | None = None) -> dict:
    """what the briefs page shows: the snapshot in force, plus earlier ones.

    the rows are flattened here rather than in the template so the page can say
    what each row actually asks for - a brief that specifies nothing is a row
    worth seeing, not an empty cell.
    """
    loaded = latest_brief(conn, org_id, vendor)
    rows = []
    for key, entry in sorted((loaded or {}).get("campaigns", {}).items()):
        expectations = entry.get("expectations") or {}
        says = [f"{name.replace('_', ' ')}: {str(value)[:60]}"
                for name, value in sorted(expectations.items())
                if name != "channel" and value not in (None, "", [])]
        rows.append({
            "campaign_name": entry.get("campaign_name", "") or key,
            "channel": expectations.get("channel", ""),
            "ambiguous": bool(entry.get("ambiguous")),
            "says": says,
        })
    return {
        "active": "briefs", "loaded": loaded, "rows": rows,
        "unsendable": unsendable if unsendable is not None else _brief_problems(loaded),
        "history": [dict(b, when=_when(b["created_at"])) for b in list_briefs(conn, org_id)],
    }


@app.get("/briefs")
def briefs_page(request: Request, user: CurrentUser | None = Depends(web_user), vendor: str = "moengage"):
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed
    with scoped_connection(user.id) as conn:
        context = _brief_page_context(conn, org_id, vendor)
    context.update(_nav(user, org_id))
    return templates.TemplateResponse(request, "briefs.html", context)


@app.post("/briefs")
async def briefs_form(request: Request, user: CurrentUser | None = Depends(web_user),
                      file: UploadFile = File(...), vendor: str = Form("moengage")):
    """the same upload the api takes, answered as a page. a human loading a
    sheet in a browser should never meet raw json, and should see what the
    sheet turned into rather than a success message."""
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed
    data = await file.read()
    try:
        with scoped_connection(user.id) as conn:
            result = await _ingest_brief(conn, org_id, user.id, data, file.filename or "brief.csv", vendor)
            context = _brief_page_context(conn, org_id, vendor,
                                          result["problems_with_the_brief_itself"])
    except ValueError as error:
        return templates.TemplateResponse(request, "error.html", {
            "message": "that brief could not be loaded.", "detail": str(error),
        }, status_code=422)
    context.update(_nav(user, org_id))
    return templates.TemplateResponse(request, "briefs.html", context)


@app.post("/briefs/link")
async def briefs_link_form(request: Request, user: CurrentUser | None = Depends(web_user),
                           sheet_url: str = Form(...), vendor: str = Form("moengage")):
    """the page-form twin of /api/brief-link: a human pastes a viewer link
    instead of choosing a file, and everything past that point - archive,
    snapshot, check - is the same ingest the upload form runs."""
    routed = _require_web(request, user)
    if isinstance(routed, RedirectResponse):
        return routed
    user, org_id = routed

    sheet_id = extract_sheet_id(sheet_url)
    if sheet_id is None:
        return templates.TemplateResponse(request, "error.html", {
            "message": "that doesn't look like a google sheets link.",
            "detail": "paste the url from the sheet's address bar, or 'share > copy link'.",
        }, status_code=422)

    fetched = fetch_sheet_bytes(sheet_id)
    if not fetched["ok"]:
        return templates.TemplateResponse(request, "error.html", {
            "message": "that brief could not be loaded.", "detail": fetched["detail"],
        }, status_code=422)

    try:
        with scoped_connection(user.id) as conn:
            result = await _ingest_brief(conn, org_id, user.id, fetched["payload"],
                                         f"sheet_{sheet_id}.xlsx", vendor,
                                         source="drive_link", source_url=sheet_url.strip())
            context = _brief_page_context(conn, org_id, vendor,
                                          result["problems_with_the_brief_itself"])
    except ValueError as error:
        return templates.TemplateResponse(request, "error.html", {
            "message": "that brief could not be loaded.", "detail": str(error),
        }, status_code=422)
    context.update(_nav(user, org_id))
    return templates.TemplateResponse(request, "briefs.html", context)


async def _ingest_brief(conn: Connection, org_id: str, user_id: str, data: bytes, filename: str,
                        vendor: str, source: str = "upload", source_url: str = "") -> dict:
    """parse, snapshot and check one brief sheet. shared by the upload page, the
    upload api and the drive-link path so none of them can drift. raises
    ValueError with a plain message.

    `source`/`source_url` are pure provenance for the briefs page - everything
    from here down (archiving, hashing, parsing, checking) is identical
    regardless of whether the bytes came from an upload or a pasted link."""
    if len(data) > 10 * 1024 * 1024:
        raise ValueError("that file is over 10 mb. a campaign brief should be a sheet, "
                         "not a database export.")
    parsed = parse_brief(filename, data, vendor=vendor, org_id=org_id)
    if not parsed["ok"]:
        raise ValueError(parsed["detail"])

    brief_id = save_brief(conn, org_id, user_id, vendor, filename, parsed["raw_ref"],
                          parsed["content_hash"], parsed["campaigns"], source, source_url)

    # every brief is itself checked against the rulepack. a campaign can match
    # its brief exactly and still be broken, because the brief asked for
    # something unsendable - and that is a fix upstream, not in the dashboard.
    unsendable = {}
    for key, entry in parsed["campaigns"].items():
        if entry.get("ambiguous"):
            continue
        verdict = run_checks(brief_as_campaign(entry), input_kind="brief")
        if verdict["findings"]:
            unsendable[key] = {
                "campaign_name": entry.get("campaign_name", ""),
                "verdict": verdict["verdict"],
                "findings": [{"rule_id": f["rule_id"], "severity": f["severity"],
                              "message": f["message"]} for f in verdict["findings"]],
            }

    return {"ok": True, "brief_id": brief_id, "detail": parsed["detail"],
            "content_hash": parsed["content_hash"],
            "rows": len(parsed["rows"]), "campaigns": len(parsed["campaigns"]),
            "ambiguous": sorted(k for k, v in parsed["campaigns"].items()
                                if v.get("ambiguous")),
            "problems_with_the_brief_itself": unsendable}


@app.post("/api/brief-upload")
async def brief_upload(
    user: CurrentUser = Depends(require_user),
    org_id: str = Depends(require_org),
    file: UploadFile = File(...),
    vendor: str = Form("moengage"),
) -> dict:
    """take the sheet that says what campaigns were asked to be.

    a file, not a live connection: the same access model as a HAR. the bytes are
    archived before parsing, and the parsed snapshot is immutable, so a verdict
    can always name the exact intent it was checked against.

    the browser form at /briefs runs the same ingest and renders it as a page;
    this returns json and raises 422, the same split /check and /api/check have.
    """
    data = await file.read()
    try:
        with scoped_connection(user.id) as conn:
            return await _ingest_brief(conn, org_id, user.id, data, file.filename or "brief.csv", vendor)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.post("/api/brief-link")
async def brief_link(
    user: CurrentUser = Depends(require_user),
    org_id: str = Depends(require_org),
    sheet_url: str = Form(...),
    vendor: str = Form("moengage"),
) -> dict:
    """take the sheet that says what campaigns were asked to be, from a pasted
    google sheets link instead of an uploaded file.

    no oauth: the sheet must be shared 'anyone with the link - viewer', and
    that sharing setting is the human's access control, in google's own share
    dialog rather than ours. this fetches the sheet exactly once, archives the
    bytes before parsing, and feeds the same _ingest_brief as an upload - a
    drive link only changes where the bytes come from.
    """
    sheet_id = extract_sheet_id(sheet_url)
    if sheet_id is None:
        raise HTTPException(status_code=422, detail="that doesn't look like a google "
                            "sheets link. paste the url from the sheet's address bar, "
                            "or 'share > copy link'.")

    fetched = fetch_sheet_bytes(sheet_id)
    if not fetched["ok"]:
        raise HTTPException(status_code=422, detail=fetched["detail"])

    try:
        with scoped_connection(user.id) as conn:
            return await _ingest_brief(conn, org_id, user.id, fetched["payload"],
                                       f"sheet_{sheet_id}.xlsx", vendor,
                                       source="drive_link", source_url=sheet_url.strip())
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.get("/api/briefs")
def briefs(user: CurrentUser = Depends(require_user), org_id: str = Depends(require_org)) -> dict:
    with scoped_connection(user.id) as conn:
        return {"briefs": list_briefs(conn, org_id)}


@app.post("/api/check")
async def check_api(
    user: CurrentUser = Depends(require_user),
    org_id: str = Depends(require_org),
    file: UploadFile = File(...),
    vendor: str = Form("moengage"),
    network: str = Form(""),
    brief_id: str = Form(""),
) -> dict:
    data = await file.read()
    try:
        with scoped_connection(user.id) as conn:
            run_id = _process(conn, org_id, user.id, data, file.filename or "upload.har",
                              vendor, bool(network), brief_id)
            run = get_run(conn, org_id, run_id)
            key = campaign_key(run["vendor"], run["fields"], run["id"])
            view = decorate_run(run, get_acknowledgements(conn, org_id, key))
            brief = _brief_context(conn, org_id, run)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    from app.summary import build_summary
    from app.presentation import build_view
    return {
        "run_id": run_id,
        "campaign_key": key,
        "capture": {"vendor": run["vendor"], "matched": run["matched"],
                    "campaign_name": run["fields"].get("campaign_name", ""),
                    "channel": run["fields"].get("channel", ""),
                    "fields_extracted": sorted(run["fields"].keys())},
        "summary": build_summary(run["fields"]),
        "verdict": run["verdict"], "rulepack_version": run["rulepack_version"],
        "duration_ms": run["duration_ms"], "checks_run": run["checks_run"],
        # findings carry `acknowledged` and arrive with the marked ones last.
        # `verdict` above stays the engine's own answer: the stored verdict is
        # never edited by a judgement, only read alongside one.
        "findings": view["findings"], "not_verified": run["not_verified"],
        "outstanding": view["outstanding"],
        "brief": brief,
        "context": run.get("context", {}),
        # the same answer sorted for people: problems, passed, didn't apply,
        # couldn't check. additive; the verdict above is unchanged.
        "view": build_view(run, view["findings"]),
    }


@app.post("/api/org/invite")
def invite_teammate(
    user: CurrentUser = Depends(require_user),
    org_id: str = Depends(require_org),
    email: str = Form(...),
    role: str = Form("member"),
) -> dict:
    """an admin inviting a teammate by email. the invitee joins by opening the
    invite link while signed in as that address (see accept_invite in the
    invites_by_link_only migration); the team page shows the link to share."""
    with scoped_connection(user.id) as conn:
        row = conn.execute(
            "SELECT invite_to_organization(%s, %s, %s) AS id", (org_id, email, role),
        ).fetchone()
    return {"ok": True, "invite_id": str(row["id"])}


@app.get("/api/auth-config")
def auth_config() -> dict:
    """the two public values a client needs to talk to supabase auth directly -
    the anon key is safe in a browser, since RLS is what actually gates data,
    not the key. login.html already renders both server-side; the extension
    has no .env of its own, so it asks whichever waffled server it is pointed
    at for the same two values instead of a project baked into the build."""
    from app.auth import SUPABASE_ANON_KEY, SUPABASE_URL
    return {"supabase_url": SUPABASE_URL, "supabase_anon_key": SUPABASE_ANON_KEY}


@app.get("/api/me")
def me(user: CurrentUser = Depends(require_user)) -> dict:
    """who a bearer token belongs to and which organisations it can act
    within. the extension calls this right after sign-in: a fresh account
    with no org yet gets told to finish onboarding on the web rather than a
    confusing 403 from the first real api call, and more than one org is
    handed back as a list so the panel can offer a switcher the same way
    require_org itself demands X-Org-Id once a header alone is ambiguous."""
    orgs = list_memberships(user.id)
    return {"email": user.email, "orgs": orgs, "org_id": orgs[0]["id"] if orgs else None}


from app.v1 import register as register_v1
register_v1(app)
