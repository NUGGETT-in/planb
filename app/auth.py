"""
who is calling: verifies a supabase access token, resolves which org they mean.

verification calls supabase auth's own /auth/v1/user endpoint rather than
checking a jwt signature locally. that costs one extra http round trip per
request, but it is correct regardless of which signing scheme a project uses
(shared-secret or asymmetric keys), it is the one place a revoked or expired
token is guaranteed to be rejected, and this codebase already treats
"correct over fast" as the tiebreaker (determinism, raw-before-parse). a
project doing enough volume to need to shave that round trip can switch to
local jwks verification without changing the shape of this module.
"""

import os
import re

import httpx
from dotenv import load_dotenv
from fastapi import Depends, Header, HTTPException, Request, Response

from app.db import scoped_connection

load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "")

# the extension and scripts send a bearer token; a human in a browser tab
# carries the same tokens as cookies instead, since plain navigation (a
# clicked link, a redirect) never attaches an Authorization header. both
# paths verify the token the same way, against the same supabase project.
ACCESS_COOKIE = "sb-access-token"
REFRESH_COOKIE = "sb-refresh-token"
_COOKIE_KW = {"httponly": True, "samesite": "lax", "secure": os.environ.get("ENV") == "production",
              "max_age": 60 * 60 * 24 * 30, "path": "/"}


class CurrentUser:
    def __init__(self, user_id: str, email: str):
        self.id = user_id
        self.email = email


def set_session_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    response.set_cookie(ACCESS_COOKIE, access_token, **_COOKIE_KW)
    response.set_cookie(REFRESH_COOKIE, refresh_token, **_COOKIE_KW)


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/")


class SignInUnavailable(Exception):
    """the sign-in service could not be reached. not the same as a bad token:
    treating an outage as "signed out" would send everyone to the login page
    for something that is not their doing, and a 500 would call it a bug."""


# what a real access token can contain (a JWT is base64url and dots). anything
# else is not a token, and must never be put into an Authorization header: a
# line break there is rejected by the http client as a crash, not a 401.
_TOKEN_SHAPE = re.compile(r"^[A-Za-z0-9._~+/=-]{1,4096}$")


def token_shaped(token) -> bool:
    return isinstance(token, str) and bool(_TOKEN_SHAPE.match(token))


def _verify(token: str) -> CurrentUser | None:
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise RuntimeError("SUPABASE_URL / SUPABASE_ANON_KEY are not set - copy .env.example to .env")
    if not token_shaped(token):
        return None
    try:
        response = httpx.get(
            f"{SUPABASE_URL}/auth/v1/user",
            headers={"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {token}"},
            timeout=5.0,
        )
    except httpx.HTTPError:
        raise SignInUnavailable from None
    if response.status_code == 429 or response.status_code >= 500:
        raise SignInUnavailable
    if response.status_code != 200:
        return None
    try:
        body = response.json()
    except ValueError:
        raise SignInUnavailable from None
    if not isinstance(body, dict) or not isinstance(body.get("id"), str) or not body["id"]:
        raise SignInUnavailable
    return CurrentUser(user_id=body["id"], email=body.get("email", ""))


def _refresh(refresh_token: str) -> dict | None:
    if not token_shaped(refresh_token):
        return None
    try:
        response = httpx.post(
            f"{SUPABASE_URL}/auth/v1/token?grant_type=refresh_token",
            headers={"apikey": SUPABASE_ANON_KEY, "Content-Type": "application/json"},
            json={"refresh_token": refresh_token},
            timeout=5.0,
        )
    except httpx.HTTPError:
        raise SignInUnavailable from None
    if response.status_code == 429 or response.status_code >= 500:
        raise SignInUnavailable
    if response.status_code != 200:
        return None
    try:
        body = response.json()
    except ValueError:
        raise SignInUnavailable from None
    if not isinstance(body, dict) or not all(token_shaped(body.get(key)) for key in ("access_token", "refresh_token")):
        raise SignInUnavailable
    return body


def require_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    """fastapi dependency for api/extension routes: bearer token only, a
    missing or rejected token is a plain 401 - a script should never have to
    guess why."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="sign in required")
    user = _verify(authorization.split(" ", 1)[1].strip())
    if user is None:
        raise HTTPException(status_code=401, detail="session expired or invalid, sign in again")
    return user


def web_user(request: Request, response: Response) -> CurrentUser | None:
    """fastapi dependency for the human-facing pages: cookies, not a header,
    and a silent refresh before giving up - a marketer's tab should not need
    a fresh login every hour. returns None rather than raising, so a page
    route can redirect to /login itself instead of a human seeing raw json.
    """
    access_token = request.cookies.get(ACCESS_COOKIE)
    if access_token:
        user = _verify(access_token)
        if user is not None:
            return user

    refresh_token = request.cookies.get(REFRESH_COOKIE)
    if not refresh_token:
        return None

    refreshed = _refresh(refresh_token)
    if refreshed is None:
        clear_session_cookies(response)
        request.state.clear_session = True
        return None

    set_session_cookies(response, refreshed["access_token"], refreshed["refresh_token"])
    request.state.refreshed_session = refreshed
    return _verify(refreshed["access_token"])


def list_memberships(user_id: str) -> list[dict]:
    """every org this user belongs to, with its name and their role in it -
    the one query behind both require_org's membership check and the org
    switcher (web nav, extension panel), so the two can never disagree about
    who belongs where."""
    with scoped_connection(user_id) as conn:
        rows = conn.execute(
            "SELECT o.id, o.name, m.role FROM org_member m "
            "JOIN organization o ON o.id = m.org_id WHERE m.user_id = %s ORDER BY o.name",
            (user_id,),
        ).fetchall()
    return [{"id": str(row["id"]), "name": row["name"], "role": row["role"]} for row in rows]


def _memberships(user_id: str) -> set[str]:
    return {m["id"] for m in list_memberships(user_id)}


def require_org(x_org_id: str | None = Header(default=None),
                user: CurrentUser = Depends(require_user)) -> str:
    """fastapi dependency: resolves which org this api request is acting
    within.

    a caller belonging to exactly one org does not have to say so; anyone in
    more than one must send X-Org-Id, and membership is re-checked here even
    though RLS would also refuse the query - so a wrong org id is a clear 403
    rather than a confusing empty result.
    """
    memberships = _memberships(user.id)
    if not memberships:
        raise HTTPException(status_code=403, detail="not a member of any organisation yet")
    if x_org_id:
        if x_org_id not in memberships:
            raise HTTPException(status_code=403, detail="not a member of that organisation")
        return x_org_id
    if len(memberships) == 1:
        return next(iter(memberships))
    raise HTTPException(status_code=400, detail="member of more than one organisation - send X-Org-Id")


def web_org(request: Request, user: CurrentUser | None) -> str | None:
    """the same resolution as require_org, for a page route that already has
    its user from web_user and wants the org id or a reason there isn't one
    yet, without a 4xx exception a human would have to read as json."""
    if user is None:
        return None
    memberships = _memberships(user.id)
    if not memberships:
        return None
    org_id = request.query_params.get("org") or request.cookies.get("sb-active-org")
    if org_id and org_id in memberships:
        return org_id
    return next(iter(memberships))
