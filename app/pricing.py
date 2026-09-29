"""
what catching a problem was worth, in rupees, or an honest reason it cannot be said.

this is the difference between "your campaign has a broken link" and "your
campaign has a broken link, and sending it would have burned ₹18,400". the
first is a warning. the second is why a marketing head renews.

the hard part is that a draft does not know how many people it goes to.
moengage's draft carries a segment *definition*, not a count, so there is no
audience number to multiply by - and inventing one would make every figure in
this product worthless the first time a customer checked it.

so the audience comes from the customer's own collected history: how many
people their campaigns on this channel actually reached, in the window we
collected. that is a real number, from their account, and every figure says so
next to itself. the median is used rather than the mean deliberately - one
11.8-million-send campaign would drag a mean so far from typical that the
estimate would be indefensible, and being defensible is the entire point.

when there is no history for a channel there is no figure. the finding says
`could not size this` and names why, exactly as a check that cannot run
reports could_not_verify rather than passing. a zero that means "we don't
know" and a zero that means "this costs nothing" must never look the same.

the arithmetic each rule uses is named in the rule, not here - `cost.model` in
the rulepack - so adding a costed check stays a content change, and the
formula behind a number a customer is looking at can be read in the rule that
produced it.
"""

from statistics import median

# how a rule turns evidence into a quantity of wasted messages.
#
#   wasted_sends    the whole send is spoiled. a message that reads
#                   "hi {{first_name}}", or whose only link is dead, was paid
#                   for and did not do its job. quantity = the audience.
#   extra_segments  the send works but is overcharged. one emoji flips an sms
#                   from gsm-7 to ucs-2 and the segment count with it; the
#                   waste is the difference, on every message.
MODELS = ("wasted_sends", "extra_segments")


def audience_from_history(rows: list[dict], channel: str) -> dict:
    """how many people a campaign on this channel really reaches.

    `rows` are campaign_history records for one organisation. returns
    {size, basis, note}; `basis` is "history" when there is a number and
    "none" when there is not, and `note` is the sentence shown to a customer
    beside any figure derived from it.
    """
    channel = (channel or "").strip().lower()
    sizes = []
    for row in rows:
        if str(row.get("channel", "")).strip().lower() != channel:
            continue
        metrics = row.get("metrics") or {}
        # some campaign types report attempted only, others sent only. the
        # audit's denominator rule is max(sent, attempted); the same one here,
        # so two parts of the product cannot disagree about one campaign.
        reached = max(int(metrics.get("sent") or 0), int(metrics.get("attempted") or 0))
        if reached > 0:
            sizes.append(reached)

    if not sizes:
        return {"size": 0, "basis": "none", "note":
                f"no collected {channel or 'campaign'} history for this account yet, "
                "so this finding cannot be sized in rupees"}

    typical = int(median(sizes))
    return {"size": typical, "basis": "history", "note":
            f"sized on your own {channel} history: the median of {len(sizes)} collected "
            f"{channel} campaign{'s' if len(sizes) != 1 else ''} reached {typical:,} people"}


def quantity(model: str, evidence: dict, audience: int) -> int | None:
    """messages worth of waste this finding represents, or None if the model
    cannot be applied to this evidence."""
    if model == "wasted_sends":
        return audience
    if model == "extra_segments":
        billed = evidence.get("billed_segments")
        gsm = evidence.get("gsm_segments")
        if billed is None or gsm is None:
            return None
        extra = int(billed) - int(gsm)
        return extra * audience if extra > 0 else 0
    return None


def value_finding(rule: dict, finding: dict, channel: str, sizing: dict,
                  rates: dict) -> dict:
    """{paise, math} for a finding, or {paise: 0, math: "", why_not: reason}.

    never guesses. a rule with no `cost` block is not costed at all, which is
    the right answer for the compliance rules - a bypassed opt-in is a legal
    exposure, not a per-message charge, and dressing it as one would be worse
    than saying nothing.
    """
    cost = rule.get("cost") or {}
    model = cost.get("model")
    if not model:
        return {"paise": 0, "math": "", "why_not": ""}
    if model not in MODELS:
        return {"paise": 0, "math": "",
                "why_not": f"rule {rule.get('id')} asks for an unknown cost model '{model}'"}

    if sizing.get("basis") != "history":
        return {"paise": 0, "math": "", "why_not": sizing.get("note", "audience size unknown")}

    audience = int(sizing.get("size") or 0)
    evidence = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    messages = quantity(model, evidence, audience)
    if messages is None:
        return {"paise": 0, "math": "",
                "why_not": f"this finding does not carry what the {model} model needs"}
    if messages <= 0:
        return {"paise": 0, "math": "", "why_not": "no measurable extra cost at this length"}

    from app.audit import known_rate
    rate = known_rate(channel, rates)
    if rate is None:
        # an in-app message or a connector has no known per-message price. the
        # finding stands; a guessed rate would make its figure indefensible.
        return {"paise": 0, "math": "",
                "why_not": f"no per-message rate is known for {channel or 'this channel'} messages"}
    paise = messages * rate

    if model == "extra_segments":
        extra = int(evidence["billed_segments"]) - int(evidence["gsm_segments"])
        math = (f"{extra} extra billed segment{'s' if extra != 1 else ''} x {audience:,} "
                f"recipients x ₹{rate / 100:.2f} per {channel} segment")
    else:
        math = f"{audience:,} recipients x ₹{rate / 100:.2f} per {channel} message"

    return {"paise": paise, "math": f"{math}. {sizing['note']}.", "why_not": ""}


def rupees(paise: int) -> str:
    """paise -> a figure an indian marketing head reads without converting.

    lakh and crore, because ₹31,10,551 is how the number is said in the room
    this product is sold in, and '3110551' is not.
    """
    if paise <= 0:
        return "₹0"
    rupees_value = paise / 100
    if rupees_value >= 1_00_00_000:
        return f"₹{rupees_value / 1_00_00_000:.2f} crore"
    if rupees_value >= 1_00_000:
        return f"₹{rupees_value / 1_00_000:.2f} lakh"
    if rupees_value >= 1000:
        return f"₹{rupees_value:,.0f}"
    # paise only when there are paise: "₹450.00" reads like a bank statement,
    # "₹450" reads like a number somebody says out loud.
    if rupees_value == int(rupees_value):
        return f"₹{int(rupees_value):,}"
    return f"₹{rupees_value:,.2f}"
