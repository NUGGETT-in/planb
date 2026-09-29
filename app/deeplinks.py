"""
deeplinks: find the urls in a campaign, classify them, and where a network run
is allowed, follow each one to see what a recipient would actually land on.

three jobs, deliberately separate so the first two stay offline and deterministic:

  harvest_urls   pull urls out of message copy, including html hrefs
  classify_url   web, app scheme, contact scheme, or malformed - plus any
                 personalisation tokens left unresolved inside the url itself
  follow_url     one http url, followed to whatever finally answers, described

on "does the page render". without a browser this module can tell that a page
answered, what it answered with, whether it quietly redirected somewhere other
than where the link pointed, and whether the html it returned carries real
content. it cannot tell whether a single-page app painted anything, because that
happens in javascript we do not run. rather than call such a page good, it says
`renders: "unknown"` and the rule turns that into could_not_verify with the
reason. a browser-backed renderer can be added behind this same contract later.

nothing here writes anywhere. a link check is a GET of a url the campaign is
about to send to a few hundred thousand people, which is the same request any
one of those recipients is about to make.

with one exception, which is why KIND_ACTION exists. a GET is supposed to be
safe, and some links are not: plenty of unsubscribe and opt-out links act on a
plain visit, and so do some logout and account-delete links. opening one of
those from a server could unsubscribe a real person, which the read-only rule
forbids. a link that looks like an action is never opened; the rules report it
as not checked, with the reason. added 30 sep 2026, when link checking was
switched on by default in the extension.
"""

import re
from urllib.parse import urlsplit

# identify ourselves rather than blend in. a marketing site's operator should be
# able to see what this is in their logs.
USER_AGENT = "waffled-linkcheck/1 (pre-send campaign qa; read-only)"

MAX_URLS = 20
TIMEOUT_SECONDS = 8.0

KIND_WEB = "web"
KIND_APP = "app"
KIND_CONTACT = "contact"
KIND_MALFORMED = "malformed"
KIND_ACTION = "action"

# links whose visit can change something for a real person. kept narrow on
# purpose: an order-confirmation page is a page, not an action.
_ACTION = re.compile(
    r"unsub|opt[-_]?out|one[-_]?click|log[-_]?out|sign[-_]?out"
    r"|(?:^|[/_?&=-])(?:delete|deactivate)(?:[/_?&=.-]|$)", re.I)

# personalisation tokens, in the spellings the rulepack already knows about plus
# the two other common ones. a token surviving into a url is the interesting
# case: the link is built per recipient, so an unresolved one breaks for all of
# them at once.
TOKEN = re.compile(r"\{\{[^{}]*\}\}|%%[^%]+%%|\$\{[^{}]*\}")

# urls inside copy. deliberately permissive about braces so a url carrying an
# unresolved token is harvested rather than truncated at the brace - that url is
# precisely the one worth reporting. trailing sentence punctuation is trimmed
# afterwards, since "visit https://x.com/sale." ends with a full stop, not a path.
_URL = re.compile(
    r"""(?:href\s*=\s*["']([^"']+)["'])"""      # html hrefs first, quotes are exact
    r"""|((?:[a-z][a-z0-9+.\-]{1,31}):"""       # or a bare scheme:...
    r"""(?://)?[^\s"'<>\\]+)"""
    # or a bare "www." link with no scheme at all - sms copy routinely drops the
    # protocol to save characters. harvested as written, not rewritten with an
    # assumed scheme, so what a person reads matches what the evidence shows.
    r"""|((?<![\w:/.@-])www\.[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s"'<>\\]*)?)""",
    re.I | re.X,
)

_TRAILING = ".,;:!?)]}'\"…"

# two urls glued together with a comma and no space - a spreadsheet-pasted list,
# or a character-starved sms - must not be read as one garbled url that drops
# the second link and corrupts the first.
_INLINE_SPLIT = re.compile(r",(?=[a-z][a-z0-9+.\-]{1,31}://|www\.)", re.I)

CONTACT_SCHEMES = {"mailto", "tel", "sms", "smsto", "whatsapp"}
WEB_SCHEMES = {"http", "https"}


def _trim(url: str) -> str:
    """drop sentence punctuation that is not part of the url. a closing brace is
    kept when it closes a token we opened, so {{id}} survives intact."""
    out = url.strip()
    while out and out[-1] in _TRAILING:
        if out[-1] == "}" and out.count("{") >= out.count("}"):
            break
        if out[-1] == ")" and out.count("(") >= out.count(")"):
            break
        out = out[:-1]
    return out


def harvest_urls(*values) -> list[str]:
    """every url appearing in the given copy, in order, without duplicates.

    values may be strings, lists, or dicts of strings: campaign content arrives
    in all three shapes depending on channel, and rich push nests it.
    """
    found: list[str] = []
    seen: set[str] = set()

    def walk(value):
        if isinstance(value, str):
            for match in _URL.finditer(value):
                raw = match.group(1) or match.group(2) or match.group(3) or ""
                # href values are one quoted attribute and split as-is; bare
                # matches may be two urls pasted with a comma and no space
                pieces = [raw] if match.group(1) else _INLINE_SPLIT.split(raw)
                for piece in pieces:
                    url = _trim(piece)
                    if url and url not in seen:
                        seen.add(url)
                        found.append(url)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)

    for value in values:
        walk(value)
    return found


def classify_url(raw) -> dict:
    """-> {url, kind, scheme, tokens}. never raises, never fetches."""
    url = str(raw).strip()
    tokens = TOKEN.findall(url)
    scheme = ""
    head = url.split(":", 1)
    if len(head) == 2 and re.fullmatch(r"[a-z][a-z0-9+.\-]*", head[0], re.I):
        scheme = head[0].lower()

    if not scheme:
        kind = KIND_MALFORMED
    elif scheme in WEB_SCHEMES:
        # a web url still needs a host to be reachable
        parts = urlsplit(url)
        kind = KIND_WEB if parts.netloc else KIND_MALFORMED
        if kind == KIND_WEB and _ACTION.search(parts.path + "?" + parts.query):
            kind = KIND_ACTION
    elif scheme in CONTACT_SCHEMES:
        kind = KIND_CONTACT
    else:
        kind = KIND_APP

    return {"url": url, "kind": kind, "scheme": scheme, "tokens": tokens}


def classify_all(links) -> list[dict]:
    if isinstance(links, str):
        links = [links]
    return [classify_url(u) for u in (links or [])]


# ------------------------------------------------------------------ the landing

# a page that answered 200 while telling the reader it has nothing. kept tight
# on purpose: these match a page's <title>, not its body, because body text
# routinely contains "not found" inside unrelated copy.
_SOFT_404_TITLE = re.compile(
    r"\b(404|page not found|not found|no longer available|page unavailable|"
    r"error occurred|oops|something went wrong)\b", re.I)

_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_STRIP = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.I | re.S)
_TAGS = re.compile(r"<[^>]+>")

# below this much visible text, an html page is a shell that javascript was
# expected to fill. that is not a failure, it is a thing we cannot judge.
_THIN_TEXT = 200


def _visible_text(html: str) -> str:
    without_code = _STRIP.sub(" ", html)
    return " ".join(_TAGS.sub(" ", without_code).split())


def _significant_path(url: str) -> bool:
    """did the link point somewhere in particular, rather than at a site root."""
    parts = urlsplit(url)
    path = (parts.path or "").strip("/")
    return bool(path and path.lower() not in ("index.html", "index.htm", "home"))


def _is_root(url: str) -> bool:
    parts = urlsplit(url)
    path = (parts.path or "").strip("/")
    return path.lower() in ("", "index.html", "index.htm", "home")


def follow_url(url: str, client) -> dict:
    """fetch one web url and describe what a recipient would meet.

    returns {url, ok, status, final_url, redirected, problem, renders, detail}.
    `ok` is only about reaching a page at all; `problem` carries the landing
    complaint (dead, soft 404, fell back to the homepage) and `renders` is
    "yes", "no" or "unknown" for the content question.
    """
    result = {"url": url, "ok": False, "status": None, "final_url": url,
              "redirected": False, "problem": None, "renders": "unknown",
              "detail": ""}
    try:
        response = client.get(url)
    except Exception as error:                      # httpx raises a family of these
        result["problem"] = "unreachable"
        result["detail"] = type(error).__name__
        result["renders"] = "no"
        return result

    result["status"] = response.status_code
    result["final_url"] = str(response.url)
    result["redirected"] = str(response.url) != url

    if response.status_code >= 400:
        result["problem"] = "dead"
        result["detail"] = f"http {response.status_code}"
        result["renders"] = "no"
        return result

    result["ok"] = True
    content_type = (response.headers.get("content-type") or "").lower()

    if "html" not in content_type:
        # a file download or an api response is a legitimate destination, so this
        # is described rather than judged
        result["renders"] = "unknown"
        result["detail"] = f"answered {content_type.split(';')[0] or 'no content type'}, not a page"
        return result

    body = response.text or ""
    title_match = _TITLE.search(body)
    title = " ".join((title_match.group(1) if title_match else "").split())
    text = _visible_text(body)

    if title and _SOFT_404_TITLE.search(title):
        result["problem"] = "soft_404"
        result["renders"] = "no"
        result["detail"] = f"answered http {response.status_code} but the page reads '{title[:80]}'"
        return result

    if _significant_path(url) and _is_root(str(response.url)):
        result["problem"] = "homepage_fallback"
        result["renders"] = "yes"
        result["detail"] = ("the link pointed at a specific page but landed on the site "
                            "homepage, which is what a dead deeplink usually does")
        return result

    if len(text) < _THIN_TEXT:
        # an html shell: the content is painted by javascript we do not run
        result["renders"] = "unknown"
        result["detail"] = (f"the page answered http {response.status_code} with "
                            f"{len(text)} characters of text, so its content is drawn "
                            "by javascript that a link check does not run")
        return result

    result["renders"] = "yes"
    result["detail"] = f"http {response.status_code}" + (f", '{title[:80]}'" if title else "")
    return result
