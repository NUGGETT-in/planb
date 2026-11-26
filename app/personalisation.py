"""
reading personalisation placeholders the way the sending platform will.

a draft is supposed to contain placeholders. `{{UserAttribute['First Name']}}`
sitting in a moengage draft is not a mistake - it is how personalisation works,
and moengage fills it in at send time. the first version of the token rules
treated every `{{...}}` in a draft as "unresolved" and blocked the campaign,
which meant every personalised campaign a real customer ran came back blocked,
with a rupee figure attached. found on real captures, 30 sep 2026: an email
whose tokens all carried `|default('')` fallbacks, blocked as high severity.
a qa tool that cries wolf on the most common kind of campaign gets switched off
and never switched back on.

so the platform's own template grammar is data, in its ruleset
(`rulesets/<vendor>.json` -> `personalisation`), and this module sorts every
placeholder into one of four buckets:

- broken       syntax the platform cannot parse: an unclosed `{{`, `{%` or
               `{#`, an empty `{{ }}`, or a placeholder style this platform
               does not use at all (`%%name%%`, `${name}`). these really do
               reach the recipient as raw text, or stop the send. this is the
               only bucket that blocks. a lone `}}` is NOT broken: jinja prints
               it as text, and email css is full of them
               (`@media(...){.a{b:c}}`) - flagging it would be a new false
               positive on nearly every html email.
- unrecognised well-formed, but naming something the platform does not know
               and the message never defines. probably a mistake; possibly a
               feature we have not mapped. reported, never blocking.
- no_fallback  a real attribute with no `|default(...)`. moengage documents
               that a message containing a null value is not sent, so everyone
               missing that attribute silently gets nothing. reported, never
               blocking - sometimes that suppression is exactly the intent.
- fine         everything else.

with no grammar for a vendor, there is no way to tell a valid placeholder from
a leftover one, so every placeholder is "broken" - the original behaviour,
kept for vendors nobody has described yet rather than guessing.

deterministic and offline: no rendering, no user data, no network.
"""

import re

# jinja-family delimiters. comments and statements are valid template syntax
# and are removed before looking for expressions.
_COMMENT = re.compile(r"\{#.*?#\}", re.S)
_STATEMENT = re.compile(r"\{%.*?%\}", re.S)
_EXPRESSION = re.compile(r"\{\{(.*?)\}\}", re.S)

# placeholder styles other platforms use. inside a moengage message these are
# not templating at all, so they reach the recipient character for character.
_FOREIGN = re.compile(r"%%[^%\s]{1,60}%%|\$\{[^{}\s]{1,60}\}")

# names a message defines for itself: {% for p in ... %}, {% for k, v in ... %},
# {% set x = ... %}. auxiliary data is read exactly this way in moengage:
# {% set aux = UserAttribute['uid']|getAuxData('x') %}{{aux.First_Name}}.
_FOR = re.compile(r"\{%-?\s*for\s+([A-Za-z_]\w*)(?:\s*,\s*([A-Za-z_]\w*))?\s+in\b")
_SET = re.compile(r"\{%-?\s*set\s+([A-Za-z_]\w*)\s*=")

_ROOT = re.compile(r"^\s*-?\s*([A-Za-z_]\w*)")
_LITERAL = re.compile(r"""^\s*-?\s*(['"].*['"]|\d[\d.]*)\s*-?\s*$""", re.S)

# the naive pattern the first rule version used. kept for vendors without a
# grammar, where it is still the only honest reading.
_ANY = re.compile(r"\{\{[^}]*\}\}|\{#[^#]*#\}")


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "\n".join(str(v) for v in value if v is not None)
    return str(value)


def analyse(text, grammar: dict | None) -> dict:
    """-> {broken, unrecognised, no_fallback, placeholders} as lists of the
    placeholder text exactly as written, first occurrence order, de-duplicated."""
    text = _text(text)
    out = {"broken": [], "unrecognised": [], "no_fallback": [], "placeholders": 0}

    def add(bucket, token):
        token = token.strip()
        if token and token not in out[bucket]:
            out[bucket].append(token)

    if not grammar:
        hits = _ANY.findall(text)
        out["placeholders"] = len(hits)
        for hit in hits:
            add("broken", hit)
        return out

    roots = tuple(grammar.get("roots") or ())
    needs_fallback = tuple(grammar.get("attribute_roots") or ())
    fallbacks = tuple(grammar.get("fallback_filters") or ("default",))
    suppress = tuple(grammar.get("suppress_markers") or ())

    bound = set()
    for first, second in _FOR.findall(text):
        bound.update(n for n in (first, second) if n)
    bound.update(_SET.findall(text))

    # take away everything well-delimited; whatever braces survive are broken.
    stripped = _STATEMENT.sub(" ", _COMMENT.sub(" ", text))
    expressions = _EXPRESSION.findall(stripped)
    leftover = _EXPRESSION.sub(" ", stripped)
    out["placeholders"] = len(expressions)

    # only openers break a template. a closer on its own is printed as text.
    for fragment in re.findall(r"\{\{[^\n]{0,60}|\{%[^\n]{0,60}|\{#[^\n]{0,60}", leftover):
        add("broken", fragment)
    for foreign in _FOREIGN.findall(text):
        add("broken", foreign)

    # a block opened and never closed does not render at all: jinja refuses to
    # compile "{% if x %}..." with no "{% endif %}", so the send fails.
    for block in ("if", "for"):
        opened = len(re.findall(r"\{%-?\s*" + block + r"\b", text))
        closed = len(re.findall(r"\{%-?\s*end" + block + r"\b", text))
        if opened != closed:
            add("broken", f"{{% {block} %}} x{opened} but {{% end{block} %}} x{closed}")

    for expression in expressions:
        written = "{{" + expression + "}}"
        if not expression.strip():
            add("broken", written)
            continue
        if _LITERAL.match(expression):
            continue
        root = _ROOT.match(expression)
        if not root:
            add("unrecognised", written)
            continue
        name = root.group(1)
        if name in bound:
            continue
        if not name.startswith(roots):
            add("unrecognised", written)
            continue
        has_fallback = any(re.search(r"\|\s*" + re.escape(f) + r"\s*\(", expression) for f in fallbacks)
        if (name.startswith(needs_fallback) and not has_fallback
                and not any(marker in expression for marker in suppress)):
            add("no_fallback", written)

    return out


# what a personal detail is assumed to add once filled in, when deciding whether
# a templated line is safely inside a length limit. a first name or a city is
# usually under this; a long product name may not be, which is why a line that
# only fits on this assumption is reported as could-not-verify, never a pass.
# an assumption, stated (pavan, 26 nov 2026).
TYPICAL_DETAIL_CHARS = 15


def visible_length(text, grammar: dict | None) -> dict:
    """how long a templated line is as a recipient sees it, as far as can be
    known before send. template logic ({% if %}, {% for %}, comments) prints
    nothing and the vendor's suppress markers stop the send rather than print,
    so neither counts. each placeholder's filled-in length is unknown, so it is
    counted as zero here and reported separately.

    -> {templated, static, placeholders}. `static` is the text that is always
    there. both branches of an if/else are counted, so for branching copy it is
    an upper estimate of the fixed text, not an exact figure. a vendor with no
    grammar gets the raw length, unchanged."""
    text = _text(text)
    if not grammar or grammar.get("syntax") != "jinja" or not re.search(r"\{\{|\{%|\{#", text):
        return {"templated": False, "static": len(text), "placeholders": 0}
    stripped = _STATEMENT.sub("", _COMMENT.sub("", text))
    placeholders = len(_EXPRESSION.findall(stripped))
    stripped = _EXPRESSION.sub("", stripped)
    for marker in grammar.get("suppress_markers") or ():
        stripped = stripped.replace(marker, "")
    return {"templated": True, "static": len(stripped.strip()), "placeholders": placeholders}
