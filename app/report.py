"""
the audit report: the document a customer pays for.

designed before the first audit is run (build plan, deliberately): this file defines
what phase 1 has to produce, and the rendered document doubles as the sales artifact.

rules it follows, from the business docs:
- findings lead, ranked by rupee impact. specific, quantified, dated (fear closes).
- every rupee figure shows its arithmetic next to it. no unexplained numbers.
- what we could not check is a visible section with the access tier that would unlock
  it. it never silently disappears (and it is the honest upsell).
- the product name is waffled (user, 10 sep 2026). the prepared_by
  line stays configurable for reports prepared on behalf of a customer.

the render is one self-contained html file, print-to-pdf friendly, no external
assets, so it can be emailed as-is and forwarded to the recipient's boss.
"""

import html
from datetime import date

SEVERITY_LABELS = {"high": "critical", "medium": "important", "low": "minor"}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
GROUP_LABELS = {
    "message": "message integrity",
    "link": "link integrity",
    "audience": "audience correctness",
    "cost": "conflict and cost",
}


def rupees(paise: int) -> str:
    """paise -> a readable rupee string. lakh notation above a lakh."""
    value = paise / 100
    if value >= 100000:
        return f"₹{value / 100000:.1f} lakh"
    return f"₹{value:,.0f}"


def compute_totals(audit: dict) -> dict:
    findings = audit.get("findings", [])
    annual = sum(int(f.get("annual_waste_paise", 0) or 0) for f in findings)
    return {
        "annual_waste_paise": annual,
        # people who never got the message. reported separately from money
        # because it is true on every channel, while money is only true where
        # the provider bills a failed send.
        "failed_sends": sum(int(f.get("failed_sends", 0) or 0) for f in findings),
        "monthly_waste_paise": annual // 12,
        "critical": sum(1 for f in findings if f.get("severity") == "high"),
        "important": sum(1 for f in findings if f.get("severity") == "medium"),
        "minor": sum(1 for f in findings if f.get("severity") == "low"),
        "total": len(findings),
    }


def render_report(audit: dict, prepared_by: str = "waffled",
                  back_href: str | None = None) -> str:
    """audit data -> a self-contained html document.

    back_href adds a screen-only toolbar (a way back into the app) marked
    .noprint, so it never appears in the printed document - which stays
    exactly the file that gets forwarded to a recipient's boss. omitted by
    default: the sample/preview render calls this without it."""
    e = html.escape
    totals = compute_totals(audit)
    customer = e(audit.get("customer", ""))
    period = e(audit.get("period", ""))
    scope = audit.get("scope", {})
    findings = sorted(
        audit.get("findings", []),
        key=lambda f: (-int(f.get("annual_waste_paise", 0) or 0), SEVERITY_ORDER.get(f.get("severity"), 9)),
    )
    not_verified = audit.get("not_verified", [])
    top = findings[0] if findings else None

    finding_rows = "".join(
        f"<tr><td class='sev sev-{e(f.get('severity','low'))}'>{e(SEVERITY_LABELS.get(f.get('severity'),'minor'))}</td>"
        f"<td>{e(f.get('title',''))}</td>"
        f"<td>{e(GROUP_LABELS.get(f.get('group',''), f.get('group','')))}</td>"
        f"<td class='num'>{rupees(int(f.get('annual_waste_paise',0) or 0)) if f.get('annual_waste_paise') else '—'}</td></tr>"
        for f in findings
    )

    finding_blocks = "".join(
        f"""
  <div class="finding">
    <div class="f-head"><span class="sev sev-{e(f.get('severity','low'))}">{e(SEVERITY_LABELS.get(f.get('severity'),'minor'))}</span>
    <h3>{e(f.get('title',''))}</h3></div>
    <p><b>what we found.</b> {e(f.get('what',''))}</p>
    <p><b>the evidence.</b> {e(f.get('evidence',''))}</p>
    {f"<p><b>what it costs.</b> {e(f.get('cost_math',''))}</p>" if f.get('cost_math') else ""}
    <p><b>what to do.</b> {e(f.get('fix',''))}</p>
  </div>"""
        for f in findings
    )

    not_verified_rows = "".join(
        f"<tr><td>{e(n.get('check',''))}</td><td>{e(n.get('reason',''))}</td>"
        f"<td>{e(n.get('unlocked_by',''))}</td></tr>"
        for n in not_verified
    )

    headline = ""
    if top is not None:
        headline = (
            f"<p class='lead'>the single largest finding: {e(top.get('what', ''))} "
            f"{('that alone is ' + rupees(int(top.get('annual_waste_paise', 0))) + ' a year.') if top.get('annual_waste_paise') else ''}</p>"
        )

    prepared_line = f"prepared by {e(prepared_by)} · " if prepared_by else ""

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>messaging audit · {customer}</title>
<style>
  @page {{ size: A4; margin: 18mm; }}
  body {{ font: 14px/1.6 Georgia, 'Times New Roman', serif; color: #1c1c1c; max-width: 720px; margin: 40px auto; padding: 0 20px; }}
  h1 {{ font-size: 26px; margin: 0 0 4px; }} h2 {{ font-size: 18px; margin: 36px 0 10px; border-bottom: 1px solid #eadde3; padding-bottom: 6px; }}
  h3 {{ font-size: 15px; margin: 0; display: inline; }}
  .meta {{ color: #666; font-size: 13px; }}
  .cards {{ display: flex; gap: 14px; margin: 26px 0; }}
  .card {{ flex: 1; border: 1px solid #ddd; border-radius: 8px; padding: 14px 16px; }}
  .card .n {{ font-size: 24px; font-weight: bold; }} .card .l {{ font-size: 12px; color: #666; }}
  .lead {{ font-size: 15px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin: 12px 0; }}
  th {{ text-align: left; border-bottom: 2px solid #333; padding: 6px 8px; font-size: 12px; }}
  td {{ border-bottom: 1px solid #e5e5e5; padding: 7px 8px; vertical-align: top; }}
  td.num {{ text-align: right; white-space: nowrap; }}
  .sev {{ font-size: 11px; font-weight: bold; text-transform: uppercase; letter-spacing: .5px; padding: 1px 7px; border-radius: 9px; }}
  .sev-high {{ background: #fde8e8; color: #9b1c1c; }} .sev-medium {{ background: #fdf2dc; color: #8a5a00; }} .sev-low {{ background: #eee; color: #555; }}
  .finding {{ margin: 18px 0; padding: 14px 16px; border: 1px solid #e2e2e2; border-radius: 8px; page-break-inside: avoid; }}
  .finding .f-head {{ display: flex; gap: 10px; align-items: baseline; margin-bottom: 8px; }}
  .finding p {{ margin: 6px 0; font-size: 13.5px; }}
  .foot {{ margin-top: 40px; color: #666; font-size: 12px; border-top: 1px solid #ccc; padding-top: 12px; }}
  .toolbar {{ max-width: 720px; margin: 0 auto; padding: 14px 20px 0; display: flex; justify-content: space-between;
             font: 13px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  .toolbar a {{ color: #923c68; text-decoration: none; }} .toolbar a:hover {{ text-decoration: underline; }}
  @media print {{ .noprint {{ display: none !important; }} }}
</style></head><body>
{f'''<div class="toolbar noprint">
  <a href="{e(back_href)}">&larr; back to waffled</a>
</div>''' if back_href else ""}

<h1>messaging audit</h1>
<div class="meta">{customer} · {period} · {prepared_line}{e(audit.get('prepared_on', date.today().isoformat()))}</div>

<div class="cards">
  <div class="card"><div class="n">{totals['failed_sends']:,}</div><div class="l">messages that never reached anyone, in the collected window</div></div>
  <div class="card"><div class="n">{rupees(totals['annual_waste_paise'])}</div><div class="l">a year spent on failed sends, counted only where the provider bills them</div></div>
  <div class="card"><div class="n">{totals['critical']}</div><div class="l">critical findings, each one send away from a public incident</div></div>
  <div class="card"><div class="n">{e(str(scope.get('campaigns_checked', 0)))} + {e(str(scope.get('flows_checked', 0)))}</div><div class="l">campaigns and live flows examined, read-only</div></div>
</div>

{headline}

<h2>every finding, ranked by cost</h2>
<table>
  <tr><th>severity</th><th>finding</th><th>group</th><th>waste per year</th></tr>
  {finding_rows}
</table>

<h2>the findings in detail</h2>
{finding_blocks}

<h2>what we checked and could not check</h2>
<p>every check either ran, or is listed here with the reason. nothing silently passed.</p>
<table>
  <tr><th>check</th><th>why it could not run</th><th>what unlocks it</th></tr>
  {not_verified_rows}
</table>

<h2>method</h2>
<p>read-only throughout: {e(scope.get('access_note', 'data you exported and handed to us, plus read-only api access you granted'))}.
nothing in your systems was created, changed, paused or sent.
checks are fixed rules, version {e(str(audit.get('rulepack_version', 1)))}; the same input produces the same verdict on any re-run.
period examined: {period}. channels: {e(', '.join(scope.get('channels', [])))}. platforms: {e(', '.join(scope.get('vendors', [])))}.</p>

<h2>what happens next</h2>
<p>these findings are point-in-time. the flows keep running and the next campaign is built tomorrow;
the failure modes in this report recur unless something watches for them continuously.
that is what the monitoring pilot does: the same checks, running before every send and across every live flow,
with an alert when something breaks and a monthly statement of what was caught and what it would have cost.</p>

<div class="foot">this audit was delivered under the no-findings-no-fee terms. every rupee figure above shows its own arithmetic; where a figure could not be computed from your data, none is claimed.</div>
</body></html>"""


def sample_audit() -> dict:
    """a fully worked example with representative findings. sample values, clearly
    marked as such via the customer name. used for the template preview and tests."""
    return {
        "customer": "sample fintech (illustrative data)",
        "period": "1 to 14 august 2026",
        "prepared_on": "2026-08-14",
        "rulepack_version": 1,
        "scope": {
            "campaigns_checked": 214, "flows_checked": 17,
            "channels": ["whatsapp", "push", "email", "sms"],
            "vendors": ["moengage", "gupshup", "sendgrid"],
            "access_note": "har files exported by your team, plus read-only report api keys",
        },
        "findings": [
            {
                "severity": "high", "group": "audience", "title": "whatsapp sends to opted-out users",
                "what": "3 of the last 30 whatsapp campaigns were sent to audiences that included users who opted out at the whatsapp vendor, which the sending platform cannot see.",
                "evidence": "4,182 opted-out recipients across the three campaigns, verified against the vendor's suppression list dated 12 august.",
                "cost_math": "4,182 wasted sends per fortnight at ₹0.86 per marketing message is ₹3,597 per fortnight, about ₹93,500 a year at this cadence. the larger cost is the compliance exposure of messaging people who said stop.",
                "annual_waste_paise": 9350000, "fix": "sync the vendor suppression list into the platform's exclusion segment before every whatsapp send, or have us check each send against it pre-flight.",
            },
            {
                "severity": "high", "group": "link", "title": "a running flow points at a dead page",
                "what": "the cart-abandonment flow's second message links to a promotion page that was taken down in june. the flow has been sending it since.",
                "evidence": "the link returns a 404 for all users; the flow sent it 61,000 times since 19 june.",
                "cost_math": "61,000 sends at a blended ₹0.30 per message is ₹18,300 already spent pointing users at nothing, about ₹1.1 lakh a year if unnoticed.",
                "annual_waste_paise": 11000000, "fix": "repoint the message, and monitor links inside running flows daily rather than only at build time.",
            },
            {
                "severity": "high", "group": "message", "title": "unresolved personalisation in a live template",
                "what": "one push template renders the raw token instead of the user's name when the profile field is empty, which is true for 18 percent of the audience.",
                "evidence": "rendering the template against a sample of real profiles shows 'hi {{first_name}}' verbatim for profiles missing the field.",
                "cost_math": "",
                "annual_waste_paise": 0, "fix": "add a fallback value to the token, and render-test against real profiles before every send.",
            },
            {
                "severity": "medium", "group": "cost", "title": "two teams message the same users on the same mornings",
                "what": "the win-back campaign calendar collides with the offers team's weekly push on tuesdays, so the same users get three or more messages before noon.",
                "evidence": "9 collisions in the 14-day window, affecting an average of 210,000 overlapping recipients each time.",
                "cost_math": "",
                "annual_waste_paise": 0, "fix": "a shared send calendar, or a pre-send collision check across both teams' schedules.",
            },
            {
                "severity": "medium", "group": "cost", "title": "a whatsapp campaign ignores the frequency cap",
                "what": "one recurring campaign is configured to bypass the platform's frequency cap, so its recipients can exceed the daily message limit your own policy sets.",
                "evidence": "the campaign's configuration has the ignore-frequency-cap flag on; it ran 4 times in the period.",
                "cost_math": "",
                "annual_waste_paise": 0, "fix": "turn the flag off unless a named owner signs off per send.",
            },
        ],
        "not_verified": [
            {"check": "per-user deeplink validity by app version", "reason": "needs the app-version distribution of the audience", "unlocked_by": "tier 3: warehouse or sdk access"},
            {"check": "email suppression-list overlap", "reason": "the email provider's suppression export was not granted in this period", "unlocked_by": "tier 2: provider export access"},
            {"check": "delivery-truth for push", "reason": "requires fcm export or device-side confirmation, which sits with your engineering team", "unlocked_by": "tier 3: customer engineering setup"},
        ],
    }


if __name__ == "__main__":
    out = "sample_report.html"
    with open(out, "w", encoding="utf-8") as f:
        f.write(render_report(sample_audit()))
    print(f"wrote {out}")
