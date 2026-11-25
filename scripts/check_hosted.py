"""
check a hosted waffled from the outside, the way a visitor reaches it.

    .venv-win\\Scripts\\python.exe scripts/check_hosted.py https://app.waffled.in \\
        --redirect waffled.in --redirect waffledhq.com

one line per check, then `all checks passed` (exit 0) or the list of what failed
(exit 1). it sends ordinary page requests only, plus one small oversized POST
that the app must refuse before reading it. it signs in as nobody, prints no
secret, and changes nothing.

what it covers is what has gone wrong before, or would only show up hosted:
the site up and ready, https enforced, the security headers, the api docs
hidden, sign-in reachable and pages behind it, the extension packaged for this
address and no other, request size refused, and every forwarding domain (root
and www) landing on the app with its path and query intact.
"""

import argparse
import http.client
import io
import json
import ssl
import sys
import zipfile
from urllib.parse import urlsplit

import httpx


def run_checks(base: str, redirects: list[str], client: httpx.Client) -> list[tuple[str, bool, str]]:
    base = base.rstrip("/")
    results: list[tuple[str, bool, str]] = []

    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    def get(url, **kw):
        try:
            return client.get(url, **kw)
        except httpx.HTTPError as error:
            return error

    def failed(response):
        return isinstance(response, Exception)

    def status_is(response, expected):
        if failed(response) or response.status_code != 200:
            return False
        try:
            payload = response.json()
        except ValueError:
            return False
        return isinstance(payload, dict) and payload.get("status") == expected

    health = get(base + "/healthz")
    check("the site answers (/healthz)", status_is(health, "ok"), _why(health))
    try:
        head = client.head(base + "/healthz")
        check("uptime monitors using HEAD see it up", head.status_code == 200, f"HTTP {head.status_code}")
    except httpx.HTTPError as error:
        check("uptime monitors using HEAD see it up", False, type(error).__name__)

    ready = get(base + "/readyz")
    check("database, schema and storage ready, and the invite gate in production (/readyz)",
          status_is(ready, "ready"), _why(ready))

    secure = base.startswith("https://")
    check("the address is https", secure, base)
    if secure:
        plain = get("http://" + base[len("https://"):] + "/login")
        check("plain http forwards to https", not failed(plain) and plain.status_code in (301, 302, 307, 308)
              and plain.headers.get("location", "").startswith("https://"), _why(plain))

    login = get(base + "/login")
    check("the sign-in page loads", not failed(login) and login.status_code == 200
          and "sign in" in login.text.lower(), _why(login))
    if not failed(login):
        h = login.headers
        check("pages cannot be framed by other sites", h.get("x-frame-options") == "DENY"
              and "frame-ancestors 'none'" in h.get("content-security-policy", ""))
        check("browsers do not guess content types", h.get("x-content-type-options") == "nosniff")
        if secure:
            check("browsers are told to stay on https (HSTS)", h.get("strict-transport-security", "").startswith("max-age="))

    for path in ("/docs", "/redoc", "/openapi.json"):
        hidden = get(base + path)
        check(f"api map {path} is hidden", not failed(hidden) and hidden.status_code == 404, _why(hidden))

    private = get(base + "/checks")
    check("pages need a sign-in", not failed(private) and private.status_code in (302, 303, 307)
          and "/login" in private.headers.get("location", ""), _why(private))

    package = get(base + "/extension/download")
    if failed(package) or package.status_code != 200:
        check("the extension downloads", False, _why(package))
    else:
        try:
            archive = zipfile.ZipFile(io.BytesIO(package.content))
            manifest = json.loads(archive.read("manifest.json"))
            hosts = manifest.get("host_permissions", [])
            check("the extension downloads", True)
            check("the extension is packaged for this address", f"{base}/*" in hosts, ", ".join(hosts))
            check("the extension cannot reach a laptop's local server",
                  not any("localhost" in h or "127.0.0.1" in h for h in hosts), ", ".join(hosts))
            # Older packages enabled server-side URL fetching on the shared host.
            # Check the generated data, never execute the downloaded JavaScript.
            try:
                source = archive.read("config.js").decode("utf-8")
                prefix = "const PLANB_CONFIG = "
                config = json.JSONDecoder().raw_decode(source[len(prefix):])[0] if source.startswith(prefix) else {}
                safe_links = isinstance(config, dict) and config.get("networkChecksEnabled") is False
            except (KeyError, ValueError):
                safe_links = False
            check("the hosted extension disables server-side live link fetching", safe_links,
                  "downloaded config must explicitly set networkChecksEnabled to false")
        except (zipfile.BadZipFile, KeyError, ValueError) as error:
            check("the extension downloads", False, f"not a valid extension package ({type(error).__name__})")

    try:
        big = client.post(base + "/api/custom-checks", content=b"x" * (3 * 1024 * 1024),
                          headers={"Content-Type": "application/json"})
        check("an oversized request is refused before it is read", big.status_code == 413, f"HTTP {big.status_code}")
    except httpx.HTTPError as error:
        try:
            status = _declared_oversize_probe(base)
            check("an oversized request is refused before it is read", status == 413,
                  f"header-only retry after {type(error).__name__}: HTTP {status}")
        except (OSError, http.client.HTTPException) as retry_error:
            check("an oversized request is refused before it is read", False,
                  f"{type(error).__name__}; header-only retry: {type(retry_error).__name__}")

    for domain in redirects:
        for host in (domain, "www." + domain):
            probe = f"https://{host}/history?from=check"
            hop = get(probe)
            expected = base + "/history?from=check"
            ok = (not failed(hop) and hop.status_code in (301, 308)
                  and hop.headers.get("location") == expected)
            check(f"https://{host} forwards to the app, keeping path and query", ok,
                  _why(hop) if failed(hop) else f"HTTP {hop.status_code} -> {hop.headers.get('location')}")
    return results


def _why(response) -> str:
    if isinstance(response, Exception):
        # a certificate problem or an unresolvable name lands here
        return type(response).__name__ + (": " + str(response)[:120] if str(response) else "")
    return f"HTTP {response.status_code}"


def _declared_oversize_probe(base: str) -> int:
    """Verify the host rejects an over-limit request from its length header."""
    url = urlsplit(base)
    connection_type = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    kwargs = {"timeout": 20}
    if url.scheme == "https":
        kwargs["context"] = ssl.create_default_context()
    connection = connection_type(url.hostname, url.port, **kwargs)
    try:
        connection.putrequest("POST", "/api/custom-checks")
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Content-Length", str(3 * 1024 * 1024))
        connection.endheaders()
        response = connection.getresponse()
        response.read(1024)
        return response.status
    finally:
        connection.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="check a hosted waffled from the outside")
    parser.add_argument("base", help="the app's address, e.g. https://app.waffled.in")
    parser.add_argument("--redirect", action="append", default=[],
                        help="a domain that should forward to the app (root and www are both checked)")
    args = parser.parse_args(argv)
    try:
        url = urlsplit(args.base)
        port = url.port
        valid = (url.scheme in ("http", "https") and url.hostname and url.path in ("", "/")
                 and not (url.username or url.password or url.query or url.fragment)
                 and not any(char in args.base for char in ("\\", "\r", "\n", "\t", " ")))
    except ValueError:
        valid = False
    if not valid:
        parser.error("give the site's address only, like https://app.waffled.in")

    with httpx.Client(timeout=90, follow_redirects=False, trust_env=False) as client:
        results = run_checks(args.base, args.redirect, client)
    for name, ok, detail in results:
        print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok or not detail else f"  ({detail})"))
    failures = [name for name, ok, _ in results if not ok]
    print()
    print("all checks passed" if not failures else f"{len(failures)} check(s) failed")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
