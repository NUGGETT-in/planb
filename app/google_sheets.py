"""Read-only Google Drive imports. Short-lived personal grants, encrypted at rest."""
import json
import os
import time
from functools import lru_cache
from pathlib import Path

import httpx
from cryptography.fernet import Fernet, InvalidToken

SCOPE = "https://www.googleapis.com/auth/drive.readonly"
API = "https://www.googleapis.com/drive/v3"
MAX_BYTES = 10 * 1024 * 1024


def picker_enabled():
    return bool(os.getenv("WAFFLED_PICKER_PROJECT_NUMBER") or os.getenv("WAFFLED_PICKER_BROWSER_KEY"))


def picker_config():
    if not picker_enabled():
        return None
    number = os.getenv("WAFFLED_PICKER_PROJECT_NUMBER", "")
    key = os.getenv("WAFFLED_PICKER_BROWSER_KEY", "")
    if not number.isdigit() or not key:
        raise ValueError("the sheet picker configuration is incomplete. contact your workspace admin")
    return {"appId": number, "developerKey": key}


def requested_scope():
    return "https://www.googleapis.com/auth/drive.file" if picker_enabled() else SCOPE


def grant_prefix():
    return "file1:" if picker_enabled() else ""


@lru_cache(maxsize=1)
def cipher():
    key = os.environ.get("PLANB_TOKEN_KEY")
    if not key:
        if os.environ.get("ENV") == "production":
            raise ValueError("set PLANB_TOKEN_KEY on the server before connecting google")
        from app.deployment import storage_path
        path = storage_path("data") / "google-token.key"
        path.parent.mkdir(exist_ok=True)
        try:
            with path.open("xb") as f:
                f.write(Fernet.generate_key())
        except FileExistsError:
            pass
        key = path.read_bytes()
    return Fernet(key)


def seal_state(user_id, nonce):
    return cipher().encrypt(json.dumps({"user_id": user_id, "nonce": nonce, "scope": requested_scope()}).encode()).decode()


def read_state(value):
    try:
        return json.loads(cipher().decrypt(value.encode(), ttl=600))
    except (InvalidToken, ValueError, TypeError):
        raise ValueError("google connection expired. start connect google again") from None


def status(conn, user_id):
    row = conn.execute("SELECT email, expires_at, starts_with(encrypted_token, 'file1:') AS picker FROM google_connection WHERE user_id=%s", (user_id,)).fetchone()
    return {"connected": bool(row and row["picker"] == picker_enabled() and row["expires_at"].timestamp() > time.time()),
            "email": row["email"] if row else "", "expired": bool(row and row["expires_at"].timestamp() <= time.time())}


def connect(conn, user, token):
    # Validate Google ownership independently of the caller-supplied token.
    try:
        with httpx.Client(timeout=15) as client:
            response = client.get("https://www.googleapis.com/oauth2/v3/userinfo", headers={"Authorization": f"Bearer {token}"})
            if response.status_code != 200:
                raise ValueError("google access expired or was denied. connect again")
            info = response.json()
            if not info.get("email_verified") or info.get("email", "").lower() != user.email.lower():
                raise ValueError("connect the same google email as your waffled account")
            probe = client.get(API + "/files", params={"pageSize": 1, "fields": "files(id)"}, headers={"Authorization": f"Bearer {token}"})
            if probe.status_code != 200:
                raise ValueError("google did not grant Drive read access. enable the Drive API and approve the requested file access")
    except httpx.HTTPError:
        raise ValueError("google could not be reached. try connecting again") from None
    conn.execute("""INSERT INTO google_connection(user_id, encrypted_token, email, expires_at)
                    VALUES (%s,%s,%s,to_timestamp(%s)) ON CONFLICT(user_id) DO UPDATE
                    SET encrypted_token=excluded.encrypted_token,email=excluded.email,expires_at=excluded.expires_at""",
                 (user.id, grant_prefix() + cipher().encrypt(token.encode()).decode(), user.email, time.time() + 3000))


def access_token(conn, user_id):
    row = conn.execute("SELECT encrypted_token, expires_at FROM google_connection WHERE user_id=%s", (user_id,)).fetchone()
    if not row or row["expires_at"].timestamp() <= time.time():
        raise ValueError("connect google to read your private sheets. access lasts about 50 minutes; saved snapshots stay available")
    stored = row["encrypted_token"]
    if stored.startswith("file1:") != picker_enabled():
        raise ValueError("reconnect google to choose a sheet with the current permissions")
    try:
        return cipher().decrypt(stored.removeprefix("file1:").encode()).decode()
    except InvalidToken:
        raise ValueError("this connection cannot be opened. connect google again") from None


def _check(response):
    if response.status_code in (401, 403):
        raise ValueError("google access expired or the sheet is not shared with this account. reconnect or check sharing")
    if response.status_code == 404:
        raise ValueError("google could not find that sheet for this account")
    if response.status_code != 200:
        raise ValueError("google could not load the sheet. try again shortly")


def list_sheets(token, page_token=""):
    params = {"q": "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false",
              "fields": "nextPageToken,files(id,name,modifiedTime,webViewLink)", "pageSize": 50,
              "orderBy": "modifiedTime desc"}
    if page_token:
        params["pageToken"] = page_token
    try:
        response = httpx.get(API + "/files", params=params, headers={"Authorization": f"Bearer {token}"}, timeout=20)
        _check(response)
        return response.json()
    except httpx.HTTPError:
        raise ValueError("google could not be reached. try again") from None


def export_sheet(token, sheet_id):
    import re
    if not re.fullmatch(r"[a-zA-Z0-9_-]{20,200}", sheet_id):
        raise ValueError("choose a valid google sheet")
    try:
        with httpx.Client(timeout=30, headers={"Authorization": f"Bearer {token}"}) as client:
            metadata = client.get(f"{API}/files/{sheet_id}", params={"fields": "name,mimeType"})
            _check(metadata)
            if metadata.json().get("mimeType") != "application/vnd.google-apps.spreadsheet":
                raise ValueError("choose a google spreadsheet")
            with client.stream("GET", f"{API}/files/{sheet_id}/export", params={"mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}) as response:
                _check(response)
                payload = bytearray()
                for chunk in response.iter_bytes():
                    payload.extend(chunk)
                    if len(payload) > MAX_BYTES:
                        raise ValueError("this sheet is over 10 mb. choose a smaller campaign brief")
        return metadata.json()["name"] + ".xlsx", bytes(payload)
    except httpx.HTTPError:
        raise ValueError("google could not export this sheet. try again") from None
