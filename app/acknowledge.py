"""
acknowledgements: the marketer's answer to a finding.

a finding says the campaign has a problem. sometimes it does not. the 200
character sms is deliberate, the promotional word on the transactional route is
the brand's own name, the link that lands on the homepage is the campaign's
actual destination. unticking a finding records that judgement, so the next run
of the same campaign does not argue the same point again.

two rules hold this apart from the check engine, and both are tested.

  the verdict is never edited. run_checks stays deterministic and what is stored
  is exactly what it returned. acknowledgement is a layer applied when a run is
  read, so the same capture checked twice still produces identical stored
  verdicts, and the audit trail says what the rules actually found.

  nothing disappears. an acknowledged finding stays on screen, moved to the
  bottom and dimmed. hiding it would be the never-silently-pass rule broken by
  another route: a marketer who unticks a real problem should keep seeing it.

an acknowledgement belongs to a campaign, not to a run. re-checking a campaign
makes a new run, and the marketer's judgements carry across - that is the point.
it does not carry to a different campaign, because "this sms is deliberately
long" is true of one campaign and not of the next.
"""

from app.check_engine import roll_up
from app.identity import campaign_key

# campaign_key lives in app/identity.py: briefs need the same answer, and
# reaching for it through this module was an import cycle. re-exported here
# because this is where callers already look for it.
__all__ = ["campaign_key", "apply_to_findings", "outstanding", "decorate_run"]


def apply_to_findings(findings: list[dict], acknowledged_rule_ids) -> list[dict]:
    """annotate every finding with `acknowledged`, and sink the acknowledged ones.

    returns a new list; the stored findings are not touched. the sort is stable,
    so within each group the engine's own severity ordering survives intact.
    """
    marked = set(acknowledged_rule_ids or ())
    view = []
    for finding in findings:
        item = dict(finding)
        item["acknowledged"] = item.get("rule_id") in marked
        view.append(item)
    return sorted(view, key=lambda f: f["acknowledged"])


def outstanding(findings_view: list[dict], checks_run: int = 0) -> dict:
    """what is left once the acknowledged findings are set aside.

    the stored verdict still stands and is still shown. this is the second
    number a marketer actually acts on: whether anything they have not already
    considered is still in the way.
    """
    live = [f for f in findings_view if not f.get("acknowledged")]
    marked = [f for f in findings_view if f.get("acknowledged")]
    return {
        "verdict": roll_up(live, checks_run),
        "live_count": len(live),
        "acknowledged_count": len(marked),
        # every finding set aside, and none of them blocking anything any more
        "all_acknowledged": bool(marked) and not live,
    }


def decorate_run(run: dict, acknowledged_rule_ids) -> dict:
    """one call for a stored run: findings annotated and reordered, plus the
    outstanding summary. `run` itself is left alone."""
    from app.pricing import rupees

    view = apply_to_findings(run.get("findings", []), acknowledged_rule_ids)
    for finding in view:
        paise = finding.get("estimated_saving_paise") or 0
        # rendered here rather than in the template so every surface that reads
        # a run - the page, the panel, a future export - says the figure the
        # same way, in lakh and crore rather than raw digits.
        finding["saving_rupees"] = rupees(paise) if paise > 0 else ""

    # what this run was worth, counting only findings still outstanding: a
    # marketer who has marked something intentional has decided to send it, and
    # claiming credit for a saving they declined would be a lie in our favour.
    still_open = sum(f.get("estimated_saving_paise") or 0
                     for f in view if not f.get("acknowledged"))
    return {
        "findings": view,
        "outstanding": outstanding(view, run.get("checks_run", 0)),
        "saving_paise": still_open,
        "saving_rupees": rupees(still_open) if still_open > 0 else "",
        "sizing_basis": run.get("sizing_basis", ""),
        "sizing_note": run.get("sizing_note", ""),
    }
