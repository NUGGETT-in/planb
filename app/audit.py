"""
audit assembly: turn collected history and stored check runs into the audit data
contract that report.render_report renders.

the waste arithmetic is deliberately visible: every figure carries the formula that
produced it (failed sends x the channel rate from rates.yaml), and the rate used is
stated in the text. annualisation scales the observed window to 365 days and says so.

two things are kept apart since 30 sep 2026, because the first audit blurred them:
reach and money. a failed send always means somebody never got the message - that
is reported for every channel. it only costs money where the channel has a known
per-message rate AND its provider bills failed sends (rates.yaml ->
failed_sends_billed). whatsapp bills delivered messages only; a connector channel
has no known rate at all. the old code priced both anyway, the second one at a
default 10 paise, and that guess was the whole of a "3.08 crore a year" headline.
"""

from datetime import date
from pathlib import Path

import yaml

from app.acknowledge import campaign_key, decorate_run
from app.check_engine import load_rulepack
from app.report import rupees
from app.store import get_acknowledgements, get_run, list_history, list_runs

_RATES_PATH = Path(__file__).resolve().parent.parent / "rates.yaml"


def load_rates() -> dict:
    data = yaml.safe_load(_RATES_PATH.read_text(encoding="utf-8"))
    return {"rates": data.get("rates_paise", {}), "default": int(data.get("default_paise", 10)),
            "billed": data.get("failed_sends_billed", {}), "notes": data.get("billing_notes", {})}


def rate_for(channel: str, rates: dict) -> int:
    """the table rate, or the default. kept for older callers; money figures use
    known_rate, which never falls back to a guess."""
    return int(rates["rates"].get((channel or "").lower(), rates["default"]))


def known_rate(channel: str, rates: dict) -> int | None:
    """the per-message rate for this channel, or None when nobody knows it."""
    value = rates["rates"].get((channel or "").lower())
    return int(value) if value is not None else None


def failed_sends_cost_money(channel: str, rates: dict) -> bool:
    """whether this channel's provider bills a send that fails to deliver."""
    return bool((rates.get("billed") or {}).get((channel or "").lower(), False))


def _window_days(records: list[dict]) -> int:
    try:
        starts = min(date.fromisoformat(r["window_start"]) for r in records)
        ends = max(date.fromisoformat(r["window_end"]) for r in records)
        return max(1, (ends - starts).days + 1)
    except (ValueError, KeyError):
        return 14


def waste_findings(records: list[dict]) -> list[dict]:
    """per-channel delivery-failure waste, computed from real collected numbers."""
    rates = load_rates()
    days = _window_days(records) if records else 14
    by_channel: dict[str, dict] = {}
    for record in records:
        channel = record.get("channel") or "unknown"
        bucket = by_channel.setdefault(channel, {"failed": 0, "sent": 0, "campaigns": 0,
                                                 "worst": None, "reasons": {}})
        failed = int(record["metrics"].get("failed", 0) or 0)
        bucket["failed"] += failed
        # some campaign types report attempted, others sent - use the larger as
        # the denominator so "out of N" is never a false zero
        bucket["sent"] += max(int(record["metrics"].get("sent", 0) or 0),
                              int(record["metrics"].get("attempted", 0) or 0))
        bucket["campaigns"] += 1
        for reason, count in (record["metrics"].get("failure_reasons") or {}).items():
            bucket["reasons"][reason] = bucket["reasons"].get(reason, 0) + int(count)
        if failed and (bucket["worst"] is None or failed > bucket["worst"][1]):
            bucket["worst"] = (record.get("name") or record["campaign_id"], failed)

    findings = []
    for channel, bucket in sorted(by_channel.items()):
        if not bucket["failed"]:
            continue
        worst_name, worst_failed = bucket["worst"]
        channel_word = channel if channel != "unknown" else "message"
        top_reason = max(bucket["reasons"].items(), key=lambda kv: kv[1])[0] if bucket["reasons"] else ""

        rate = known_rate(channel, rates)
        annual = 0
        if rate is None:
            cost_math = (f"no rupee figure: no per-message rate is known for {channel_word} sends, "
                         f"so {bucket['failed']:,} failures are reported as people not reached, "
                         f"not as money.")
        elif not failed_sends_cost_money(channel, rates):
            note = (rates.get("notes") or {}).get(channel, "this channel does not bill failed sends")
            cost_math = (f"no rupee figure: {note}, so these {bucket['failed']:,} failures cost "
                         f"reach, not money.")
        else:
            window_waste = bucket["failed"] * rate
            annual = int(window_waste * 365 / days)
            note = (rates.get("notes") or {}).get(channel, "")
            cost_math = (f"{bucket['failed']:,} failed sends x ₹{rate/100:.2f} per {channel_word} "
                         f"= {rupees(window_waste)} in {days} days, about {rupees(annual)} a year "
                         f"if this window is typical" + (f" ({note})" if note else "") + ".")

        failure_rate = bucket["failed"] / bucket["sent"] if bucket["sent"] else 0
        high = annual >= 5000000 or (bucket["failed"] >= 10000 and failure_rate >= 0.2)
        findings.append({
            "severity": "high" if high else "medium",
            "group": "cost",
            "title": (f"{channel} sends that never arrived" if channel != "unknown"
                      else "sends that never arrived (channel not yet resolved)"),
            "what": f"{bucket['failed']:,} {channel_word} sends failed to deliver across "
                    f"{bucket['campaigns']} campaigns in the {days}-day window, out of "
                    f"{bucket['sent']:,} sent.",
            "evidence": f"largest single campaign: '{worst_name}' with {worst_failed:,} failures"
                        + (f"; the most common failure reason recorded is '{top_reason}'" if top_reason else "")
                        + ". figures from moengage's own stats api, read-only.",
            "cost_math": cost_math,
            "annual_waste_paise": annual,
            "failed_sends": bucket["failed"],
            "fix": "failures this consistent usually mean stale tokens, dead numbers or "
                   "suppressed addresses left inside the audience. clean the segments, and "
                   "check every send against the suppression lists pre-flight.",
        })
    return findings


def check_run_findings(conn, org_id: str, limit: int = 200) -> list[dict]:
    """fold stored pre-send check findings into the audit.

    findings the customer's own team marked intentional are not reported back to
    them as problems: this document is what they pay for, and selling a decision
    they already made as a defect is wrong. a run whose findings were all marked
    that way drops out entirely, and a run with some marked says how many.
    """
    findings = []
    for run in list_runs(conn, org_id, limit=limit):
        if run["verdict"] != "blocked_findings":
            continue

        full = get_run(conn, org_id, run["id"])
        if full is None:
            continue
        key = campaign_key(full["vendor"], full["fields"], full["id"])
        view = decorate_run(full, get_acknowledgements(conn, org_id, key))
        live = view["outstanding"]["live_count"]
        marked = view["outstanding"]["acknowledged_count"]
        if not live:
            continue

        aside = (f" {marked} further finding{'s' if marked > 1 else ''} on this campaign "
                 f"{'were' if marked > 1 else 'was'} marked intentional by your team and "
                 f"{'are' if marked > 1 else 'is'} not counted here.") if marked else ""
        findings.append({
            "severity": "high", "group": "message",
            "title": f"pre-send check blocked '{run['campaign_name'] or run['filename']}'",
            "what": f"the {run['channel'] or 'campaign'} draft failed its pre-send check "
                    f"({run['checks_run']} checks run, {live} still outstanding).{aside}",
            "evidence": f"check run {run['id']}, reproducible verdict.",
            "cost_math": "", "annual_waste_paise": 0,
            "fix": "open the run in waffled and fix the listed findings before sending.",
        })
    return findings


def assemble_audit(conn, org_id: str, customer: str, period: str) -> dict:
    """everything stored -> the audit data contract."""
    history = list_history(conn, org_id)
    channels = sorted({r["channel"] for r in history if r.get("channel")})
    findings = waste_findings(history) + check_run_findings(conn, org_id)
    return {
        "customer": customer,
        "period": period,
        "prepared_on": date.today().isoformat(),
        # always the version of the pack actually in force, never a hardcoded claim
        "rulepack_version": load_rulepack().get("version", 0),
        "scope": {
            "campaigns_checked": len({r["campaign_id"] for r in history}) or len(list_runs(conn, org_id)),
            "flows_checked": 0,
            "channels": channels or ["per uploaded checks"],
            "vendors": sorted({r["vendor"] for r in history}) or ["moengage"],
            "access_note": "moengage's documented stats api with read-only keys, plus har files "
                           "exported and handed over by the team",
        },
        "findings": findings,
        "not_verified": [
            {"check": "opt-out and suppression overlap", "reason": "vendor suppression lists not granted yet",
             "unlocked_by": "tier 2: provider export access"},
            {"check": "flow health over time", "reason": "continuous monitoring is a later phase",
             "unlocked_by": "the monitoring pilot"},
            {"check": "per-user link validity", "reason": "needs audience app-version data",
             "unlocked_by": "tier 3: warehouse or sdk access"},
        ],
    }
