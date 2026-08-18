"""
extraction: turn captured api responses into one normalised campaign object.

extraction is data, not code (build plan section 11): each vendor has a json ruleset
mapping url patterns to the fields inside the response body. changing what we read
from a vendor means editing a ruleset file, not shipping software. rulesets are
interpreted, never evaluated as code.

rulesets grow only from verified captures: every matcher in rulesets/moengage.json
was written from a real dashboard capture (push and whatsapp from HARs, sms and
email from live extension captures). a screen we have not captured extracts an
honest 'nothing matched' rather than a guess.
"""

import fnmatch
import json
from pathlib import Path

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


def extract_campaign(capture: HarCapture, vendor: str) -> dict:
    """apply the vendor's ruleset to a parsed HAR. returns
    {vendor, matched (bool), campaign fields..., sources, unmatched_note}."""
    ruleset = load_ruleset(vendor)
    host_filter = ruleset.get("host_contains", "")
    result: dict = {"vendor": vendor, "matched": False, "fields": {}, "sources": []}

    for response in capture.json_responses(host_contains=host_filter):
        for matcher in ruleset.get("matchers", []):
            pattern = matcher.get("url_pattern", "")
            if not pattern or not fnmatch.fnmatch(response.url, pattern):
                continue
            root_path = matcher.get("root", "")
            root = dotted_get(response.body_json, root_path) if root_path else response.body_json
            if root is None:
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
            result["matched"] = True
            result["sources"].append(response.url)

    # derived fields, driven by ruleset data (e.g. channel from the campaign type
    # label). interpreted, never evaluated.
    for derivation in ruleset.get("derive", []):
        source_value = str(result["fields"].get(derivation.get("from", ""), "")).lower()
        for needle, out_value in (derivation.get("contains_map") or {}).items():
            if needle.lower() in source_value:
                result["fields"][derivation["out"]] = out_value
                break

    if not result["matched"]:
        result["unmatched_note"] = (
            f"no responses in this HAR matched the {vendor} ruleset. either the HAR was "
            "captured on a different screen, or the ruleset's matchers are not written "
            "yet. the check engine will report what it could not verify."
        )
    return result
