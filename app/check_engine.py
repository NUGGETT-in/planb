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
"""

import re
import time
from pathlib import Path

import httpx
import yaml

from app.extraction import dotted_get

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


def run_checks(campaign: dict, rulepack_name: str = "pack_v1", network: bool = False) -> dict:
    """evaluate every applicable rule. `campaign` is the extraction result's fields
    plus metadata: {vendor, matched, fields: {...}}. network=False keeps the run
    offline; network-dependent rules then report could_not_verify."""
    started = time.monotonic()
    pack = load_rulepack(rulepack_name)
    fields = campaign.get("fields", {})
    channel = str(fields.get("channel", "")).strip().lower()

    findings: list[dict] = []
    not_verified: list[dict] = []
    ran_clean = 0

    for rule in pack["rules"]:
        applies = rule.get("applies_to", {}) or {}
        rule_channels = [str(c).lower() for c in applies.get("channels", [])]
        if rule_channels and channel and channel not in rule_channels:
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
            if str(guard_value).strip().lower() != str(guard.get("equals", "")).strip().lower():
                continue  # rule does not apply to this campaign

        outcome = _evaluate(rule, fields, network=network)
        if outcome is None:
            ran_clean += 1
        elif outcome.get("could_not_verify"):
            not_verified.append({"rule_id": rule["id"], "reason": outcome["reason"]})
        else:
            findings.append(outcome)

    findings.sort(key=lambda f: (_SEVERITY_ORDER.get(f["severity"], 9), f["rule_id"]))
    not_verified.sort(key=lambda n: n["rule_id"])

    strict_findings = [f for f in findings if f.get("determinism") != "advisory"]
    if strict_findings:
        verdict = "blocked_findings"
    elif findings:
        verdict = "advisory_only"
    elif ran_clean:
        verdict = "clean"
    else:
        verdict = "incomplete"

    return {
        "rulepack_version": pack.get("version", 0),
        "verdict": verdict,
        "duration_ms": int((time.monotonic() - started) * 1000),
        "checks_run": ran_clean + len(findings),
        "findings": findings,
        "not_verified": not_verified,
    }


def _evaluate(rule: dict, fields: dict, network: bool) -> dict | None:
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

    if kind == "length_max":
        value = str(dotted_get(fields, logic["path"]) or "")
        limit = int(logic["max"])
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

    if kind == "links_resolve":
        links = dotted_get(fields, logic["path"]) or []
        if isinstance(links, str):
            links = [links]
        links = [str(u) for u in links if str(u).startswith("http")]
        if not links:
            return None
        if not network:
            return {"could_not_verify": True,
                    "reason": "link resolution needs a network run; this was an offline check."}
        dead = []
        with httpx.Client(timeout=8.0, follow_redirects=True) as client:
            for url in links[:20]:
                try:
                    response = client.head(url)
                    if response.status_code >= 400:
                        response = client.get(url)
                    if response.status_code >= 400:
                        dead.append({"url": url, "status": response.status_code})
                except httpx.HTTPError as error:
                    dead.append({"url": url, "status": f"unreachable: {type(error).__name__}"})
        if dead:
            return make(
                rule.get("finding", "{n} links do not resolve.").replace("{n}", str(len(dead))),
                {"dead_links": dead},
            )
        return None

    return {"could_not_verify": True, "reason": f"unknown rule type '{kind}' in this engine version."}
