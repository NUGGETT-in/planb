"""
extraction: turn captured api responses into one normalised campaign object.

extraction is data, not code (build plan section 11): each vendor has a json ruleset
mapping url patterns to the fields inside the response body. changing what we read
from a vendor means editing a ruleset file, not shipping software. rulesets are
interpreted, never evaluated as code.

a ruleset has four sections. `matchers` read values at known paths, `derive`
computes a field from another by substring, `harvest` pulls urls out of the copy
that matchers already extracted, and `identity` takes the vendor's campaign id
out of the source url. all four are interpreted data.

rulesets grow only from verified captures: every matcher in rulesets/moengage.json
was written from a real dashboard capture (push and whatsapp from HARs, sms and
email from live extension captures). a screen we have not captured extracts an
honest 'nothing matched' rather than a guess.
"""

import fnmatch
import json
from pathlib import Path
from urllib.parse import urlsplit

from app.deeplinks import harvest_urls
from app.har_parser import HarCapture

RULESETS_DIR = Path(__file__).resolve().parent.parent / "rulesets"


def load_ruleset(vendor: str) -> dict:
    path = RULESETS_DIR / f"{vendor}.json"
    if not path.exists():
        raise ValueError(f"no extraction ruleset for vendor '{vendor}'. "
                         f"available: {sorted(p.stem for p in RULESETS_DIR.glob('*.json'))}")
    return json.loads(path.read_text(encoding="utf-8"))


def dotted_get(obj, path: str):
    """walk a dotted path through dicts and lists ('data.campaign.name', 'items.0.id').
    returns None when any step is missing; never raises."""
    current = obj
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return None
        if current is None:
            return None
    return current


def _take(operation: str, url: str) -> str:
    """the named operations `identity.take` may ask for. fixed functions chosen
    by name from the ruleset, never evaluated."""
    if operation == "last_path_segment":
        path = urlsplit(url).path.rstrip("/")
        return path.rsplit("/", 1)[-1] if "/" in path else ""
    if operation.startswith("segment_after:"):
        # the id sits after a named segment: /campaigns/inapp/draft/{id}/partial
        marker = operation.split(":", 1)[1]
        segments = [s for s in urlsplit(url).path.split("/") if s]
        for position, segment in enumerate(segments[:-1]):
            if segment == marker:
                return segments[position + 1]
        return ""
    return ""


def extract_campaign(capture: HarCapture, vendor: str) -> dict:
    """apply the vendor's ruleset to a parsed HAR. returns
    {vendor, matched (bool), campaign fields..., sources, unmatched_note}."""
    ruleset = load_ruleset(vendor)
    host_filter = ruleset.get("host_contains", "")
    result: dict = {"vendor": vendor, "matched": False, "fields": {}, "sources": []}

    # Read primary campaign fields before linked metadata, regardless of HAR order.
    for linked in (False, True):
        for response in capture.json_responses(host_contains=host_filter):
            for matcher in ruleset.get("matchers", []):
                requirement = matcher.get("requires")
                if bool(requirement) != linked:
                    continue
                pattern = matcher.get("url_pattern", "")
                if not pattern or not fnmatch.fnmatch(response.url, pattern):
                    continue
                root_path = matcher.get("root", "")
                root = dotted_get(response.body_json, root_path) if root_path else response.body_json
                if root is None:
                    continue
                if requirement:
                    selected = result["fields"].get(requirement["field"])
                    if selected in (None, "") or selected != dotted_get(root, requirement["equals_path"]):
                        continue
                for out_name, in_path in (matcher.get("fields") or {}).items():
                    # a list means fallback paths: the same logical field lives under
                    # different keys per channel (push body in IOS.body, sms in message)
                    candidates = in_path if isinstance(in_path, list) else [in_path]
                    for candidate in candidates:
                        value = dotted_get(root, candidate)
                        if value is not None and out_name not in result["fields"]:
                            result["fields"][out_name] = value
                            break
                # matcher constants: facts the url itself proves (an inapp draft url
                # is an inapp campaign) that the body carries nowhere. data, not code.
                for out_name, value in (matcher.get("set") or {}).items():
                    if out_name not in result["fields"]:
                        result["fields"][out_name] = value
                result["matched"] = True
                result["sources"].append(response.url)

    # derived fields, driven by ruleset data (e.g. channel from the campaign type
    # label). interpreted, never evaluated.
    for derivation in ruleset.get("derive", []):
        # a fallback derivation fills a field only when an earlier one could
        # not, so a label that names the channel always wins over a guess
        if derivation.get("only_if_missing") and result["fields"].get(derivation["out"]):
            continue
        source_value = str(result["fields"].get(derivation.get("from", ""), "")).lower()
        for needle, out_value in (derivation.get("contains_map") or {}).items():
            if needle.lower() in source_value:
                result["fields"][derivation["out"]] = out_value
                break
        # present_map: the first listed field that was captured decides the
        # value (an android push block means push). first hit wins.
        for field_name, out_value in (derivation.get("present_map") or {}).items():
            if result["fields"].get(field_name) not in (None, "", [], {}):
                result["fields"][derivation["out"]] = out_value
                break

    # identity: the vendor's own id for this campaign, taken from the url that
    # carried the draft rather than from the body. it is what lets a marketer's
    # acknowledgements survive a re-check, so it is worth having even though no
    # rule reads it. `take` names a fixed operation, the way logic types do.
    identity = ruleset.get("identity")
    identities = identity if isinstance(identity, list) else ([identity] if identity else [])
    for candidate in identities:
        if "campaign_id" in result["fields"] or candidate.get("out") in result["fields"]:
            break
        for url in result["sources"]:
            if not fnmatch.fnmatch(url, candidate.get("url_pattern", "")):
                continue
            value = _take(candidate.get("take", ""), url)
            if value:
                result["fields"][candidate["out"]] = value
                break

    # harvested fields: urls live inside message copy rather than at a path of
    # their own, so the ruleset names the fields to read them out of and the
    # harvester does the reading. which fields is data; how to find a url is code.
    for harvest in ruleset.get("harvest", []):
        sources = harvest.get("from") or []
        values = [result["fields"].get(name) for name in sources]
        urls = harvest_urls(*values)
        if urls:
            result["fields"][harvest["out"]] = urls

    if not result["matched"]:
        result["unmatched_note"] = (
            f"no responses in this HAR matched the {vendor} ruleset. either the HAR was "
            "captured on a different screen, or the ruleset's matchers are not written "
            "yet. the check engine will report what it could not verify."
        )
    return result
