"""Opt-in smoke test against the configured model; synthetic text, no database writes."""
import argparse
from pathlib import Path
import sys

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")
from app.rule_drafting import configuration, draft_rule


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="send six synthetic requests; provider charges may apply")
    args = parser.parse_args()
    try:
        provider, _, model, _ = configuration()
    except ValueError as exc:
        print(str(exc))
        return 2
    print(f"configured: {provider} / {model}")
    if not args.live:
        print("configuration only; use --live to test actual model responses")
        return 0
    cases = [
        ('Every SMS message must include the literal text "Terms apply".',
         {"field": "body", "operator": "contains", "value": "Terms apply", "channels": ["sms"]}),
        ('Email subjects must be at most 60 characters long.',
         {"field": "subject", "operator": "max_length", "value": "60", "channels": ["email"]}),
        ('For push campaigns, the message body must match the approved sheet.',
         {"field": "body", "operator": "matches_brief", "channels": ["push"]}),
        ('Warn only when an email message contains the literal text "guaranteed".',
         {"field": "body", "operator": "not_contains", "value": "guaranteed", "channels": ["email"], "effect": "advise"}),
        ('Judge whether every message sounds friendly and grammatically correct.', None),
        ('Check that it has the right thing.', None),
    ]
    failed = 0
    for index, (description, expected) in enumerate(cases, 1):
        try:
            answer = draft_rule(description)
            rule = answer.get("rule")
            ok = (rule is None and answer["status"] in ("clarify", "unsupported")) if expected is None else (
                answer["status"] == "ready" and all(rule.get(key) == value for key, value in expected.items()))
            print(f"case {index}: {'pass' if ok else 'fail'} ({answer['status']})", flush=True)
            failed += not ok
        except ValueError as exc:
            print(f"case {index}: fail ({exc})", flush=True)
            failed += 1
    print(f"{len(cases)-failed}/{len(cases)} passed; this small sample does not replace reviewing each draft")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
