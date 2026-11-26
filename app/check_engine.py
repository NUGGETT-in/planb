"""
the check engine: run a versioned yaml rulepack against one extracted campaign and
return a verdict.

the contract (build plan section 12):
- deterministic: the same capture checked twice returns an identical verdict
  (duration excluded). rules are fixed logic; no llm calls exist in this pack yet,
  and when the two advisory llm rules arrive they are marked determinism: advisory.
- never silently pass: a rule whose required fields are missing reports in
  not_verified with the reason, visibly.
- findings carry severity, a one-sentence message, evidence, and a paise saving
  where waste is quantifiable.

rule logic types implemented so far (each is a fixed function, chosen by name from
the yaml, never eval'd):
  field_present     - a field must exist and be non-empty
  regex_absent      - a pattern must not appear in a field (e.g. unresolved tokens)
  length_max        - a field must fit the channel's limit
  links_resolve     - every url in a field must answer on the network
  urls_without_tokens - no url may still carry a placeholder that cannot be filled in
  template_tokens   - personalisation placeholders read with the vendor's own
                      template grammar: broken / unrecognised / no fallback
  deeplinks_land    - every url must land on the page it points at, and render
  matches_brief     - a field must match what the campaign's brief asked for
  regex_count       - a pattern may appear at most `max` times across fields
  regex_required    - a field, when filled in, must match a pattern (a url scheme)
  caps_ratio_max    - copy may not be mostly capital letters
  urls_matching     - no web link may match a pattern (plain http, a shortener)
  fields_differ     - two fields must not say the same thing
  number_max        - a number, optionally in a unit, must stay under a limit
  clock_window      - a send time of day must fall inside allowed hours
  boolean_true      - a setting that should be on is on

a rule may declare `tunable` limits a workspace can change (see apply_overrides).
"""

import math
import os
import re
import time
from pathlib import Path

import httpx
import yaml

from app import deeplinks
from app.brief import compare as brief_compare
from app.extraction import dotted_get, load_ruleset
from app.personalisation import TYPICAL_DETAIL_CHARS, visible_length
from app.personalisation import analyse as analyse_placeholders

RULEPACKS_DIR = Path(__file__).resolve().parent.parent / "rulepacks"

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def load_rulepack(name: str = "pack_v1") -> dict:
    path = RULEPACKS_DIR / f"{name}.yaml"
    if not path.exists():
        raise ValueError(f"no rulepack named '{name}'. "
                         f"available: {sorted(p.stem for p in RULEPACKS_DIR.glob('*.yaml'))}")
    pack = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(pack, dict) or "rules" not in pack:
        raise ValueError(f"rulepack '{name}' is malformed: it needs a top-level 'rules' list.")
    return pack


def roll_up(findings: list[dict], ran_clean: int) -> str:
    """findings -> one of the four verdicts. only strict findings can block.

    shared with app/acknowledge.py, which needs the same arithmetic over the
    subset of findings a marketer has not marked intentional. one copy, so the
    two answers cannot drift apart.
    """
    if any(f.get("determinism") != "advisory" for f in findings):
        return "blocked_findings"
    if findings:
        return "advisory_only"
    return "clean" if ran_clean else "incomplete"


EFFECTS = {"block": "strict", "warn": "advisory"}


def validate_override(rule: dict, override: dict) -> dict:
    """a workspace's change to one built-in check, checked against what the
    rule itself says may change. returns the clean override or raises
    ValueError with a sentence a marketer can act on. only numbers the rule
    declares `tunable`, the block-or-warn choice, and severity. never the
    logic itself: a broken edit must not be able to make a check silently pass.
    """
    clean: dict = {}
    tunable = rule.get("tunable") or {}
    for key, value in (override or {}).items():
        if key == "effect":
            if value not in EFFECTS:
                raise ValueError("choose block or warn")
            clean["effect"] = value
        elif key == "severity":
            if value not in _SEVERITY_ORDER:
                raise ValueError("choose high, medium or low")
            clean["severity"] = value
        elif key in tunable:
            bounds = tunable[key]
            try:
                number = int(str(value).strip())
            except ValueError:
                raise ValueError(f"{bounds.get('label', key)} must be a whole number") from None
            low, high = int(bounds.get("min", 0)), int(bounds.get("max", 100000))
            if not low <= number <= high:
                raise ValueError(f"{bounds.get('label', key)} must be between {low} and {high}")
            clean[key] = number
        else:
            raise ValueError(f"'{key}' cannot be changed on this check")
    # a time window has to open before it closes. checked against the rule's
    # own values for whichever end was not edited.
    if {"from", "to"} <= set(tunable):
        start = clean.get("from", (rule.get("logic") or {}).get("from"))
        end = clean.get("to", (rule.get("logic") or {}).get("to"))
        if start is not None and end is not None and int(start) >= int(end):
            raise ValueError("the earliest hour has to be before the latest hour")
    return clean


def apply_overrides(rule: dict, override: dict | None) -> dict:
    """the rule as this workspace runs it. the shared rulepack is never
    written; a copy carries the workspace's numbers and strictness. an
    override that no longer fits the rule (the rule changed since it was
    saved) is ignored key by key rather than failing the whole run."""
    if not override:
        return rule
    changed = dict(rule, logic=dict(rule.get("logic") or {}))
    tunable = rule.get("tunable") or {}
    applied = []
    for key, value in override.items():
        try:
            validate_override(rule, {key: value})
        except ValueError:
            continue
        applied.append(key)
        if key == "effect":
            changed["determinism"] = EFFECTS[value]
        elif key == "severity":
            changed["severity"] = value
        elif key in tunable:
            changed["logic"][key] = int(value)
    changed["overridden"] = sorted(applied)
    return changed


def _plural(count: int, noun: str) -> str:
    return f"1 {noun}" if count == 1 else f"{count} {noun}s"


def _describe(items: list) -> str:
    """a human list of link problems, capped so a message stays readable."""
    shown = [f"{i['url']} ({i['why']})" for i in items[:3]]
    if len(items) > 3:
        shown.append(f"and {len(items) - 3} more")
    return ", ".join(shown)


def run_checks(campaign: dict, rulepack_name: str = "pack_v1", network: bool = False,
               brief: dict | None = None, input_kind: str = "campaign",
               history: list[dict] | None = None, disabled_rules: dict | None = None,
               overrides: dict | None = None) -> dict:
    """evaluate every applicable rule. `campaign` is the extraction result's fields
    plus metadata: {vendor, matched, fields: {...}}. network=False keeps the run
    offline; network-dependent rules then report could_not_verify.

    `history` is the organisation's collected campaign records. it is what lets
    a finding carry a rupee figure: a draft knows its segment definition but
    never how many people that is, so the audience comes from what this
    account's own campaigns on this channel actually reached. without it the
    findings still stand, and each one says it could not be sized rather than
    reporting a zero that reads like "this is free". see app/pricing.py.
    """
    started = time.monotonic()
    pack = load_rulepack(rulepack_name)
    fields = campaign.get("fields", {})
    channel = str(fields.get("channel", "")).strip().lower()

    findings: list[dict] = []
    not_verified: list[dict] = []
    ran_clean = 0
    passed: list[str] = []  # which rules ran and found nothing, for the panel's "passed" list
    link_cache: dict = {}

    # the vendor's template grammar, if its ruleset describes one. without it
    # a valid moengage placeholder and a leftover one look identical, which is
    # how every personalised campaign used to come back blocked.
    grammar = _personalisation_grammar(campaign.get("vendor"))

    # a matched capture with no derivable channel (a moengage campaign type
    # this product's ruleset does not map yet, e.g. rcs or a meta channel)
    # must say so once, visibly - the channel-scoped rules below skip quietly,
    # the way they always do for a channel that just does not match, and
    # without this line that quiet skip would look identical to a clean run.
    if campaign.get("matched") and not channel:
        not_verified.append({
            "rule_id": "channel_recognised",
            "reason": "this campaign's channel could not be identified from the "
                      "capture, so channel-specific checks (subject/body presence, "
                      "length limits, template rules) did not run.",
        })

    # sized once per run, not once per finding: the answer depends only on the
    # channel and the account's history, and re-deriving it per rule would make
    # two findings on one campaign able to disagree about the audience.
    from app.audit import load_rates
    from app.pricing import audience_from_history
    rates = load_rates()
    sizing = audience_from_history(history or [], channel)

    for rule in pack["rules"]:
        # a rule may declare which inputs it is about. the pack is run over two
        # different things now: a captured campaign, and a brief describing one.
        # most rules suit both - an over-length sms is over-length either way -
        # but some are about a campaign only. a brief cannot be compared with
        # itself, and a token in a brief is the template doing its job rather
        # than a token that failed to resolve.
        inputs = (rule.get("applies_to", {}) or {}).get("inputs")
        if inputs and input_kind not in inputs:
            continue
        applies = rule.get("applies_to", {}) or {}
        rule_channels = [str(c).lower() for c in applies.get("channels", [])]
        # an unrecognised channel (rcs, or any moengage campaign type this
        # product does not derive a channel for yet, e.g. a meta/facebook
        # channel) must skip a channel-scoped rule exactly like a channel that
        # is merely different from the one the rule names. previously this
        # required `channel` itself to be truthy, so a campaign whose channel
        # could not be derived ran every channel-scoped rule in the pack at
        # once and was blocked on fabricated cross-channel findings - "the
        # email has no subject line" on a campaign that was never an email.
        if rule_channels and channel not in rule_channels:
            continue

        rule = apply_overrides(rule, (overrides or {}).get(rule["id"]))

        if rule["id"] in (disabled_rules or {}):
            not_verified.append({"rule_id": rule["id"],
                "reason": "turned off for this workspace: " + disabled_rules[rule["id"]]})
            continue

        missing = [need for need in (rule.get("requires") or []) if dotted_get(fields, need) in (None, "", [])]
        if missing:
            not_verified.append({
                "rule_id": rule["id"],
                "reason": f"missing input: {', '.join(missing)}",
            })
            continue

        # a "when" guard makes a rule conditional on a field value (e.g. only on
        # transactional sends). unknown guard value -> not verified, never a guess.
        guard = rule.get("when") or {}
        if guard:
            guard_value = dotted_get(fields, guard.get("path", ""))
            if guard_value in (None, "", []):
                not_verified.append({
                    "rule_id": rule["id"],
                    "reason": f"missing input: {guard['path']} (needed to decide if this rule applies)",
                })
                continue
            wanted = guard["in"] if "in" in guard else [guard.get("equals", "")]
            if str(guard_value).strip().lower() not in {str(w).strip().lower() for w in wanted}:
                continue  # rule does not apply to this campaign

        outcome = _evaluate(rule, fields, network=network, link_cache=link_cache,
                            brief=brief, grammar=grammar)
        if outcome is None:
            ran_clean += 1
            passed.append(rule["id"])
        elif outcome.get("could_not_verify"):
            not_verified.append({"rule_id": rule["id"], "reason": outcome["reason"]})
        else:
            _price(rule, outcome, channel, sizing, rates)
            findings.append(outcome)

    findings.sort(key=lambda f: (_SEVERITY_ORDER.get(f["severity"], 9), f["rule_id"]))
    not_verified.sort(key=lambda n: n["rule_id"])

    verdict = roll_up(findings, ran_clean)

    return {
        "rulepack_version": pack.get("version", 0),
        "verdict": verdict,
        "duration_ms": int((time.monotonic() - started) * 1000),
        "checks_run": ran_clean + len(findings),
        "findings": findings,
        "not_verified": not_verified,
        "passed": sorted(passed),
        # what this run was worth, and on what basis. the basis travels with
        # the figure so a customer reading "we saved you ₹18,400" can see the
        # sentence that produced it without asking anyone.
        "estimated_saving_paise": sum(f.get("estimated_saving_paise", 0) for f in findings),
        "sizing_basis": sizing["basis"],
        "sizing_note": sizing["note"],
    }


def _price(rule: dict, finding: dict, channel: str, sizing: dict, rates: dict) -> None:
    """attach the rupee value of catching this, in place.

    a rule with no `cost` block is left at zero with no explanation, which is
    correct: the compliance rules are not per-message charges and pretending
    otherwise would make every figure in the product arguable. a rule that
    *could* be costed but was not sized carries the reason instead, because a
    zero meaning "we don't know" and a zero meaning "this is free" must never
    look the same.
    """
    from app.pricing import value_finding

    valued = value_finding(rule, finding, channel, sizing, rates)
    finding["estimated_saving_paise"] = valued["paise"]
    if valued["math"]:
        finding["cost_math"] = valued["math"]
    elif valued["why_not"]:
        finding["cost_unknown"] = valued["why_not"]


def _personalisation_grammar(vendor) -> dict | None:
    if not vendor:
        return None
    try:
        return load_ruleset(str(vendor)).get("personalisation") or None
    except (ValueError, OSError):
        return None


def _evaluate(rule: dict, fields: dict, network: bool,
              link_cache: dict | None = None,
              brief: dict | None = None,
              grammar: dict | None = None) -> dict | None:
    """run one rule. returns None when it passes, a finding dict when it fails, or
    {could_not_verify, reason} when it cannot run."""
    logic = rule.get("logic", {}) or {}
    kind = logic.get("type", "")
    make = lambda message, evidence: {  # noqa: E731
        "rule_id": rule["id"],
        "severity": rule.get("severity", "medium"),
        "determinism": rule.get("determinism", "strict"),
        "message": message,
        "evidence": evidence,
        "estimated_saving_paise": 0,
    }

    if kind == "field_present":
        value = dotted_get(fields, logic["path"])
        # a setting the capture never carried is unknown, not empty. only an
        # empty value moengage actually sent proves nothing was picked.
        if value is None and logic.get("absent_is_unknown"):
            return {"could_not_verify": True, "reason": f"missing input: {logic['path']}"}
        if value in (None, "", []):
            return make(rule.get("finding", "a required field is empty."),
                        {"field": logic["path"]})
        return None

    if kind == "regex_absent":
        value = str(dotted_get(fields, logic["path"]) or "")
        hits = re.findall(logic["pattern"], value)
        if hits:
            return make(
                rule.get("finding", "a forbidden pattern appears in the content.").replace("{n}", str(len(hits))),
                {"field": logic["path"], "matches": sorted(set(hits))[:10]},
            )
        return None

    if kind == "template_tokens":
        paths = logic.get("paths") or [logic["path"]]
        # every path read as one text, so a name bound by {% set %} in the body
        # still counts as defined when the same name appears in a link.
        text = "\n".join(str(v) if not isinstance(v, list) else "\n".join(map(str, v))
                         for v in (dotted_get(fields, path) for path in paths) if v)
        report = logic.get("report", "broken")
        found = analyse_placeholders(text, grammar)
        if report != "broken" and grammar is None:
            if found["placeholders"]:
                return {"could_not_verify": True,
                        "reason": "this platform's placeholder syntax is not described in its "
                                  "ruleset, so placeholders cannot be judged valid or not."}
            return None
        hits = found[report]
        if not hits:
            return None
        return make(
            rule.get("finding", "{n} placeholders need attention.")
            .replace("{n}", str(len(hits))).replace("{first}", hits[0]),
            {"fields": paths, "matches": hits[:10]},
        )

    if kind == "length_max":
        value = str(dotted_get(fields, logic["path"]) or "")
        limit = int(logic["max"])
        # a templated line is measured as the recipient sees it: template
        # logic prints nothing, and a placeholder's filled length is unknown
        # (26 nov 2026: a 218-character push title was ~50 visible characters
        # of copy and 170 of {% if %} logic).
        seen = visible_length(value, grammar)
        if seen["templated"]:
            floor, details = seen["static"], seen["placeholders"]
            evidence = {"field": logic["path"], "visible_without_details": floor,
                        "personal_details": details, "limit": limit, "raw_length": len(value)}
            if floor > limit:
                return make(
                    rule.get("finding", "content is over the channel limit.")
                    .replace("{len}", f"at least {floor}").replace("{max}", str(limit)),
                    evidence)
            if floor + TYPICAL_DETAIL_CHARS * details > limit:
                return {"could_not_verify": True,
                        "reason": f"it is {floor} characters before personal details are filled in, "
                                  f"and {_plural(details, 'personal detail')} could take it past {limit}. "
                                  "check the preview with a real name."}
            return None
        if len(value) > limit:
            return make(
                rule.get("finding", "content is over the channel limit.")
                .replace("{len}", str(len(value))).replace("{max}", str(limit)),
                {"field": logic["path"], "length": len(value), "limit": limit},
            )
        return None

    if kind == "boolean_false":
        value = dotted_get(fields, logic["path"])
        if value is True:
            return make(rule.get("finding", "a flag that should stay off is on."),
                        {"field": logic["path"], "value": True})
        return None

    if kind == "value_in":
        value = str(dotted_get(fields, logic["path"]) or "")
        allowed = [str(a) for a in logic.get("allowed", [])]
        if value not in allowed:
            return make(
                rule.get("finding", "a field has an unexpected value.").replace("{value}", value),
                {"field": logic["path"], "value": value, "allowed": allowed},
            )
        return None

    if kind == "sms_unicode_segments":
        # gsm-7 messages pack 160 chars per segment (153 when concatenated);
        # one non-gsm character (an emoji, a smart quote) switches the whole
        # message to ucs-2: 70 per segment (67 concatenated). billing follows
        # segments, so that one character can double the cost of every send.
        value = str(dotted_get(fields, logic["path"]) or "")
        gsm7 = set(
            "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
            "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
            "^{}\\[~]|€"
        )
        non_gsm = sorted({ch for ch in value if ch not in gsm7})
        if not non_gsm:
            return None
        length = len(value)
        unicode_segments = 1 if length <= 70 else -(-length // 67)
        gsm_segments = 1 if length <= 160 else -(-length // 153)
        if unicode_segments <= gsm_segments:
            return None  # unicode, but it costs nothing extra at this length
        return make(
            rule.get("finding", "unicode characters raise this sms from {gsm} to {segs} billed segments.")
            .replace("{segs}", str(unicode_segments)).replace("{gsm}", str(gsm_segments))
            .replace("{len}", str(length)).replace("{chars}", " ".join(non_gsm[:5])),
            {"field": logic["path"], "length": length,
             "unicode_chars": non_gsm[:10],
             "billed_segments": unicode_segments, "gsm_segments": gsm_segments},
        )

    if kind in ("links_resolve", "deeplinks_land", "urls_without_tokens"):
        classified = deeplinks.classify_all(dotted_get(fields, logic["path"]))
        if not classified:
            return None

        # offline and deterministic: a token that never resolved is still sitting
        # in the url, so the link is broken for every recipient at once.
        if kind == "urls_without_tokens":
            # with a grammar, a well-formed platform placeholder in a url is
            # personalisation that resolves at send time. only placeholders the
            # platform cannot fill in - another platform's syntax, or broken
            # braces - leave the link dead for everyone.
            def unfillable(tokens):
                if grammar is None:
                    return list(tokens)
                return [t for t in tokens if analyse_placeholders(t, grammar)["broken"]]
            broken = [dict(c, tokens=unfillable(c["tokens"])) for c in classified]
            broken = [c for c in broken if c["tokens"]]
            if not broken:
                return None
            return make(
                rule.get("finding", "{n} links still contain unresolved tokens.")
                .replace("{n}", str(len(broken)))
                .replace("{url}", broken[0]["url"]),
                {"field": logic["path"],
                 "urls": [{"url": c["url"], "tokens": c["tokens"]} for c in broken[:10]]},
            )

        web = [c for c in classified if c["kind"] == deeplinks.KIND_WEB]
        app_links = [c for c in classified if c["kind"] == deeplinks.KIND_APP]
        malformed = [c for c in classified if c["kind"] == deeplinks.KIND_MALFORMED]
        actions = [c for c in classified if c["kind"] == deeplinks.KIND_ACTION]

        # an app-scheme deeplink cannot be opened by an http client, and a
        # malformed one cannot be opened at all. neither may be read as a pass:
        # for a push campaign the app deeplink is usually the only link there is.
        unopenable = (
            [{"url": c["url"], "why": f"'{c['scheme']}:' opens an app, not a web page"}
             for c in app_links]
            + [{"url": c["url"], "why": "not a usable url"} for c in malformed]
            + [{"url": c["url"], "why": "looks like an unsubscribe or account action, so it is "
                                        "never opened: a visit could change something for a "
                                        "real person"} for c in actions]
        )

        if not web:
            if unopenable:
                tail = (". checking where they land needs the app itself, "
                        "on a device: a link check cannot follow them.")
                if actions and not app_links:
                    tail = ". a link check does not open them."
                return {"could_not_verify": True,
                        "reason": "this campaign's links are " + _describe(unopenable) + tail}
            return None

        if not network:
            return {"could_not_verify": True,
                    "reason": "link resolution needs a network run; this was an offline check."}
        if os.environ.get("ENV") == "production":
            # A campaign can contain an arbitrary URL or redirect, including
            # host-local/cloud metadata addresses. Until fetching is isolated
            # from private networks, hosted checks must not open those URLs.
            return {"could_not_verify": True,
                    "reason": "live link checks are unavailable on this hosted deployment. "
                              "the links were not opened; verify their destinations separately."}

        # one fetch per url per run, shared by every link rule. without this the
        # resolve rule and the landing rule would each pull the whole campaign's
        # links, doubling the traffic we send at a customer's marketing site and
        # leaving the two rules free to disagree about what came back.
        cache = link_cache if link_cache is not None else {}
        wanted = [entry["url"] for entry in web[:deeplinks.MAX_URLS]]
        missing = [url for url in wanted if url not in cache]
        if missing:
            with httpx.Client(timeout=deeplinks.TIMEOUT_SECONDS, follow_redirects=True,
                              headers={"user-agent": deeplinks.USER_AGENT}) as client:
                for url in missing:
                    cache[url] = deeplinks.follow_url(url, client)
        followed = [cache[url] for url in wanted]

        if kind == "links_resolve":
            dead = [f for f in followed if f["problem"] in ("dead", "unreachable")]
            if dead:
                return make(
                    rule.get("finding", "{n} links do not resolve.")
                    .replace("{n}", str(len(dead))),
                    {"field": logic["path"],
                     "dead_links": [{"url": f["url"],
                                     "status": f["status"] if f["status"] is not None
                                     else "unreachable: " + f["detail"]} for f in dead],
                     "unopenable": unopenable},
                )
            if unopenable:
                return {"could_not_verify": True,
                        "reason": ("every web link resolves, but this campaign also links to "
                                   + _describe(unopenable)
                                   + ", which a link check cannot follow.")}
            return None

        # deeplinks_land: the link answered, but did it answer with the page the
        # campaign pointed at? a dead deeplink usually redirects to a homepage.
        astray = [f for f in followed
                  if f["problem"] in ("soft_404", "homepage_fallback")]
        unknown = [f for f in followed if f["renders"] == "unknown"]

        if astray:
            first = astray[0]
            return make(
                rule.get("finding", "{n} links do not land on the page they point at.")
                .replace("{n}", str(len(astray)))
                .replace("{url}", first["url"])
                .replace("{detail}", first["detail"]),
                {"field": logic["path"],
                 "landings": [{"url": f["url"], "final_url": f["final_url"],
                               "status": f["status"], "problem": f["problem"],
                               "detail": f["detail"]} for f in astray[:10]],
                 # a rule reports one outcome, so links that could not be read
                 # ride along in the evidence rather than vanishing behind the
                 # finding. they are still unchecked and the reader must see it.
                 "could_not_read": [{"url": f["url"], "detail": f["detail"]}
                                    for f in unknown[:10]]},
            )

        if unknown:
            return {"could_not_verify": True,
                    "reason": ("every link answered and landed where it pointed, but "
                               + _plural(len(unknown), "page")
                               + " could not be read: " + unknown[0]["detail"]
                               + ". confirming what a recipient sees there needs a "
                               "browser run, which this check does not do.")}
        return None

    if kind == "matches_brief":
        path = logic["path"]
        actual = dotted_get(fields, path)

        # no brief is not a pass. it means nobody wrote down what this campaign
        # was supposed to be, or the row could not be identified - and which of
        # those it is matters to whoever has to fix it, so the matcher's own
        # reason is carried through rather than flattened into one message.
        if not brief:
            return {"could_not_verify": True,
                    "reason": "no brief is attached to this campaign, so there is "
                              "nothing to check it against. upload the sheet that "
                              "describes it."}
        if brief.get("unmatched_reason"):
            return {"could_not_verify": True, "reason": brief["unmatched_reason"]}
        if brief.get("ambiguous"):
            return {"could_not_verify": True,
                    "reason": "more than one row in the brief claims this campaign, so "
                              "which one it is meant to match is ambiguous. give each "
                              "campaign a single row."}

        expected = (brief.get("expectations") or {}).get(path)
        if expected in (None, "", []):
            return {"could_not_verify": True,
                    "reason": f"the brief says nothing about {path}, so there is no "
                              "expectation to compare this against."}
        if actual in (None, "", []):
            return {"could_not_verify": True,
                    "reason": f"the brief asks for a {path}, but none was captured "
                              "from the campaign, so they cannot be compared."}

        # a rule may ask for a stricter comparison when the sheet itself says the
        # copy was signed off. a team with real approval discipline gets exact
        # matching; a team without one is not nagged about normal editing.
        how = logic.get("compare", "equals_normalised")
        strict_if = logic.get("strict_if") or {}
        if strict_if:
            marker = str((brief.get("expectations") or {}).get(strict_if.get("path", ""), ""))
            wanted = [str(v).strip().lower() for v in (strict_if.get("in") or [])]
            if marker.strip().lower() in wanted and marker.strip():
                how = strict_if.get("compare", "equals_normalised")

        outcome = brief_compare(expected, actual, how)
        if outcome["match"]:
            return None
        return make(
            rule.get("finding", "the {field} does not match the brief: {detail}.")
            .replace("{field}", path)
            .replace("{detail}", outcome["detail"])
            .replace("{expected}", str(outcome["expected"])[:120])
            .replace("{actual}", str(outcome["actual"])[:120]),
            {"field": path, "compared": outcome["how"],
             "brief_says": outcome["expected"], "campaign_says": outcome["actual"],
             # which snapshot this was judged against, so a verdict can always
             # name the exact intent it used even after the sheet moves on
             "brief_key": brief.get("campaign_key", ""),
             "brief_id": brief.get("brief_id", ""),
             "brief_hash": brief.get("content_hash", "")},
        )

    if kind == "regex_count":
        paths = logic.get("paths") or [logic["path"]]
        # each field on its own, so a match can never span the end of a title
        # and the start of a message ("sale" + "sale ends sunday")
        hits = [m.group(0) for path in paths
                for m in re.finditer(logic["pattern"], _text(dotted_get(fields, path)))]
        limit = int(logic.get("max", 0))
        if len(hits) > limit:
            shown = ", ".join(f"'{h.strip()}'" for h in sorted(set(hits))[:4])
            return make(
                _fill(rule.get("finding", "{n} matches found: {matches}."),
                      n=len(hits), max=limit, matches=shown),
                {"fields": paths, "matches": sorted(set(hits))[:10], "limit": limit})
        return None

    if kind == "regex_required":
        value = _text(dotted_get(fields, logic["path"])).strip()
        if not value:
            return None  # nothing filled in is a different rule's business
        if not re.search(logic["pattern"], value):
            return make(_fill(rule.get("finding", "'{value}' is not in the expected format."),
                              value=value[:120]),
                        {"field": logic["path"], "value": value[:300]})
        return None

    if kind == "caps_ratio_max":
        value = _text(dotted_get(fields, logic["path"]))
        letters = [ch for ch in re.sub(r"\{\{.*?\}\}|\{%.*?%\}", "", value, flags=re.S) if ch.isalpha()]
        if len(letters) < int(logic.get("min_letters", 8)):
            return None
        share = sum(ch.isupper() for ch in letters) * 100 // len(letters)
        if share > int(logic.get("max", 70)):
            return make(_fill(rule.get("finding", "{share}% of the letters are capitals."),
                              share=share, max=logic.get("max", 70)),
                        {"field": logic["path"], "capital_share_percent": share})
        return None

    if kind == "urls_matching":
        classified = deeplinks.classify_all(dotted_get(fields, logic["path"]))
        web = [c["url"] for c in classified if c["kind"] == deeplinks.KIND_WEB]
        bad = [url for url in web if re.search(logic["pattern"], url)]
        if bad:
            return make(_fill(rule.get("finding", "{n} links match: {url}."), n=len(bad), url=bad[0]),
                        {"field": logic["path"], "urls": bad[:10]})
        return None

    if kind == "fields_differ":
        first, second = (" ".join(_text(dotted_get(fields, p)).casefold().split())
                         for p in logic["paths"])
        if first and first == second:
            return make(rule.get("finding", "two fields say the same thing."),
                        {"fields": logic["paths"], "value": first[:200]})
        return None

    if kind == "number_max":
        raw = dotted_get(fields, logic["path"])
        try:
            number = float(str(raw).strip())
        except ValueError:
            number = float("nan")
        if not math.isfinite(number):
            return {"could_not_verify": True, "reason": f"'{raw}' is not a number, so it cannot be compared."}
        unit = ""
        if logic.get("unit_path"):
            unit = str(dotted_get(fields, logic["unit_path"]) or "").strip().lower().rstrip("s")
            factor = (logic.get("units") or {}).get(unit)
            if factor is None:
                return {"could_not_verify": True,
                        "reason": f"the unit '{unit or 'none'}' is not one this check knows."}
            number *= float(factor)
        limit = int(logic["max"])
        if number > limit:
            shown = int(number) if number == int(number) else round(number, 1)
            return make(_fill(rule.get("finding", "{value} is over the limit of {max}."),
                              value=shown, max=limit),
                        {"field": logic["path"], "value": raw, "unit": unit, "in_limit_units": shown, "limit": limit})
        return None

    if kind == "clock_window":
        raw = _text(dotted_get(fields, logic["path"])).strip()
        minutes = _clock_minutes(raw)
        if minutes is None:
            return {"could_not_verify": True, "reason": f"the send time '{raw}' could not be read as a time of day."}
        start, end = int(logic.get("from", 8)), int(logic.get("to", 21))
        if not start * 60 <= minutes < end * 60:
            return make(_fill(rule.get("finding", "it is scheduled for {time}, outside {from}:00 to {to}:00."),
                              time=raw, **{"from": start, "to": end}),
                        {"field": logic["path"], "time": raw, "allowed_from_hour": start, "allowed_to_hour": end})
        return None

    if kind == "boolean_true":
        value = dotted_get(fields, logic["path"])
        if value is False or str(value).strip().lower() in ("false", "0", "off"):
            return make(rule.get("finding", "a setting that should be on is off."),
                        {"field": logic["path"], "value": value})
        return None

    return {"could_not_verify": True, "reason": f"unknown rule type '{kind}' in this engine version."}


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "\n".join(map(str, value))
    return str(value)


def _fill(template: str, **values) -> str:
    for key, value in values.items():
        template = template.replace("{" + key + "}", str(value))
    return template


def _clock_minutes(raw: str) -> int | None:
    """'4:41 pm', '16:41', '9 am' -> minutes after midnight. None when it is
    not a time of day; a guessed hour would be a guessed verdict."""
    match = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)?", raw.strip().lower())
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    half = (match.group(3) or "").replace(".", "")
    if minute > 59 or (half and not 1 <= hour <= 12) or (not half and hour > 23):
        return None
    if half == "pm" and hour != 12:
        hour += 12
    if half == "am" and hour == 12:
        hour = 0
    return hour * 60 + minute
