"""
one check run, sorted for a person reading it in the extension.

the engine answers in rule ids: findings, and a not_verified list where very
different situations share one shape. "this message has no links, so there was
nothing to open" and "this campaign could not be read at all" both arrive as a
not_verified row, and a panel that prints them the same way reads as broken
when it is not, and as fine when it is not (pavan, 26 nov 2026).

this module sorts every check into one of four kinds and gives each a plain
name and a plain reason:

  problems       findings, each with what is wrong, why, and where to fix it
  passed         ran and found nothing
  didnt_apply    nothing to check here (no links, no sheet connected, a check
                 turned off). not a gap in coverage, so it never holds back
                 "good to go"
  couldnt_check  should have run and could not (a setting MoEngage did not
                 load, live link checks off). a real gap: while any are left,
                 the answer is never a plain "good to go"

plus `read`: whether the campaign could be read at all. the one-line answer
itself is worked out in extension/shared.js (planbHeadline), so the badge and
the panel say the same thing from the same view.

strictly additive. the stored verdict, findings and not_verified are untouched
and still returned alongside this; nothing here can change what a rule found.
"""

# rule id -> (short name when it passed, what is wrong when it fails, where to fix it)
RULES = {
    "campaign_named": ("Campaign has a name", "The campaign has no name", "Setup, campaign name"),
    "subject_present": ("Email has a subject line", "The email has no subject line", "Content, subject"),
    "body_present": ("Message is not empty", "The message is empty", "Content, message"),
    "wa_template_chosen": ("WhatsApp template is picked", "No WhatsApp template is picked", "Content, template"),
    "wa_template_active": ("WhatsApp template is approved", "The WhatsApp template is not active", "Content, template"),
    "opt_in_not_bypassed": ("Only goes to people who opted in", "It ignores WhatsApp opt-in", "Delivery controls"),
    "dnd_not_bypassed": ("Respects do-not-disturb hours", "It skips do-not-disturb hours", "Delivery controls"),
    "fc_not_ignored": ("Respects the daily message limit", "It ignores the daily message limit", "Delivery controls"),
    "unresolved_tokens": ("Personal details fill in properly", "Some personal details cannot fill in", "Content, message"),
    "unresolved_tokens_subject": ("Personal details in the title fill in", "Personal details in the title cannot fill in", "Content, subject or title"),
    "unrecognised_tokens": ("Personal detail names are recognised", "Some personal detail names are not recognised", "Content"),
    "personalisation_fallback": ("Personal details have a fallback", "Some personal details have no fallback", "Content"),
    "sms_length": ("SMS fits in one message", "The SMS is longer than one message", "Content, message"),
    "push_title_length": ("Push title fits on phones", "The push title gets cut off on phones", "Content, title"),
    "whatsapp_length": ("WhatsApp message is within the limit", "The WhatsApp message is over the limit", "Content, template"),
    "links_resolve": ("Links open working pages", "Some links do not open", "Content, links"),
    "link_tokens_unresolved": ("Links have no broken placeholders", "Some links have a broken placeholder", "Content, links"),
    "deeplink_lands_on_content": ("Links land on the right page", "Some links land on the wrong page", "Content, links"),
    "sms_promo_on_trans_route": ("Transactional SMS reads as transactional", "A transactional SMS reads as promotional", "Content, message"),
    "email_preview_text_present": ("Email has preview text", "The email has no preview text", "Content, preview text"),
    "email_subject_length": ("Email subject fits on phones", "The email subject gets cut off on phones", "Content, subject"),
    "sms_unicode_cost": ("SMS avoids costly characters", "Special characters make this SMS cost more", "Content, message"),
    "leftover_draft_text": ("No draft filler left in the copy", "Draft filler is still in the copy", "Content"),
    "repeated_word": ("No doubled words", "A word is typed twice", "Content"),
    "links_https": ("Links use https", "Some links use plain http", "Content, links"),
    "link_shortener": ("Links use your own domain", "Some links use a public shortener", "Content, links"),
    "utm_tracking_on": ("Click tracking is on", "Click tracking is off", "Content, UTM parameters"),
    "scheduled_timezone": ("Scheduled in India's time zone", "It is scheduled in another country's time zone", "Schedule, time zone"),
    "quiet_hours": ("Sends in the daytime", "It is scheduled for late night or early morning", "Schedule"),
    "push_body_length": ("Push message fits on the lock screen", "The push message gets cut off on the lock screen", "Content, message"),
    "push_title_repeats_body": ("Title and message say different things", "The title and message are the same", "Content"),
    "push_tap_destination_valid": ("Tapping the push opens a real link", "Tapping the push goes nowhere", "Content, on-click action"),
    "push_conversion_goal_set": ("Has a conversion goal", "There is no conversion goal", "Conversion goals"),
    "push_expiry_reasonable": ("Expires before the offer goes stale", "The push stays live for too long", "Delivery controls, expiry"),
    "shouting_subject": ("Title is not in capitals", "The title is mostly capitals", "Content, subject or title"),
    "emoji_overload": ("Title has a sensible number of emojis", "The title has too many emojis", "Content, title"),
    "email_from_free_domain": ("Sent from your own domain", "It is sent from a free mail address", "Setup, from address"),
    "email_from_noreply": ("From address can take replies", "The from address is noreply", "Setup, from address"),
    "email_sender_name_set": ("Has a sender name", "There is no sender name", "Setup, sender name"),
    "email_preview_repeats_subject": ("Preview text adds to the subject", "The preview text repeats the subject", "Content, preview text"),
    "email_subscription_category_set": ("Has a subscription category", "There is no subscription category", "Setup, subscription category"),
    "spammy_subject": ("Subject avoids spam words", "The subject uses spam words", "Content, subject"),
    "sms_sender_set": ("SMS sender is picked", "No SMS sender is picked", "Setup, sender"),
    "wa_sender_set": ("WhatsApp number is picked", "No WhatsApp sending number is picked", "Setup, sender"),
    "brief_channel_matches": ("Channel matches your sheet", "The channel is not the one in your sheet", "Setup, channel"),
    "brief_segment_matches": ("Audience matches your sheet", "The audience is not the one in your sheet", "Audience"),
    "brief_offer_matches": ("Offer numbers match your sheet", "The offer numbers differ from your sheet", "Content, message"),
    "brief_subject_matches": ("Title matches your sheet", "The title differs from your sheet", "Content, subject or title"),
    "brief_copy_matches": ("Message matches your sheet", "The message differs from your sheet", "Content, message"),
    "brief_send_time_matches": ("Send time matches your sheet", "The send time differs from your sheet", "Schedule"),
}

# a missing piece of a campaign still being set up, not a mistake in a finished
# one. when these are the only strict problems the answer is "not ready yet:
# pick a template", which is what the marketer is about to do anyway.
NOT_READY = {
    "wa_template_chosen": "pick a template",
    "body_present": "add the message",
    "subject_present": "add a subject line",
    "wa_sender_set": "pick a sending number",
    "sms_sender_set": "pick a sender",
}

# which presence rule a missing field waits on. a check that needs the
# template's text cannot run before there is a template, and saying it
# "could not run" would be noise on top of the one thing to do.
_WAITS_ON = {
    "template_status": "wa_template_chosen", "template_body": "wa_template_chosen",
    "body": "body_present", "subject": "subject_present",
}

_CHANNELS = {"email": "Email", "push": "Push", "sms": "SMS", "whatsapp": "WhatsApp",
             "inapp": "In-app", "in-app": "In-app", "in_app": "In-app"}

_SETTING_NAMES = {"bypass_dnd": "do-not-disturb setting", "ignore_fc": "frequency cap setting",
                  "bypass_opt_in": "opt-in setting", "message_type": "SMS route",
                  "utm_enabled": "tracking setting", "timezone_offset": "schedule's time zone",
                  "send_clock": "send time", "delivery": "delivery type", "ttl": "expiry setting",
                  "email_content_type": "email type (promotional or transactional)",
                  "email_from": "from address", "conversion_settings": "conversion goal settings"}


def _sentence(text: str) -> str:
    text = " ".join(str(text or "").split())
    return text[:1].upper() + text[1:] if text else ""


def _name(rule_id: str, custom: dict) -> str:
    if rule_id in RULES:
        return RULES[rule_id][0]
    if rule_id in custom:
        return custom[rule_id]
    return _sentence(rule_id.replace("_", " "))


def _sort(rule_id: str, reason: str, channel: str, failed: set,
          has_text: bool = True) -> tuple[str, str, str]:
    """one not_verified row -> (kind, plain reason, action). kind is
    didnt_apply or couldnt_check."""
    low = str(reason or "").lower()
    if low.startswith("turned off for this workspace"):
        return "didnt_apply", "Turned off for your workspace", "settings"
    if rule_id.startswith("brief_"):
        if low.startswith("no brief is attached"):
            return "didnt_apply", "No campaign sheet is connected", "connect_sheet"
        if low.startswith("the brief says nothing about"):
            return "didnt_apply", "Your sheet leaves this blank for this campaign", ""
        if low.startswith("the brief asks for a"):
            return "couldnt_check", "Your sheet sets this, but it was not in what MoEngage loaded", ""
        if low.startswith("more than one row"):
            return "didnt_apply", "More than one row in your sheet matches this campaign", "open_sheet"
        return "didnt_apply", "Your sheet has no row for this campaign", "open_sheet"
    if low.startswith("missing input:"):
        field = low.split(":", 1)[1].split("(")[0].strip().split(",")[0].strip()
        if field == "links":
            # "no links" is only known when the message text itself was read
            if has_text:
                return "didnt_apply", "There are no links in this message", ""
            if "wa_template_chosen" in failed:
                return "didnt_apply", "Waits on the step above: " + NOT_READY["wa_template_chosen"], ""
            return "couldnt_check", "The message text was not in what MoEngage loaded", ""
        if field in _WAITS_ON and _WAITS_ON[field] in failed:
            return "didnt_apply", "Waits on the step above: " + NOT_READY[_WAITS_ON[field]], ""
        if field == "body" and channel == "whatsapp":
            return "didnt_apply", "WhatsApp messages use the template's text instead", ""
        if field == "subject":
            return "didnt_apply", "There is no title set", ""
        if field in _SETTING_NAMES:
            return "couldnt_check", "MoEngage did not load the " + _SETTING_NAMES[field] + " for this campaign", ""
        if field in ("body", "template_body"):
            return "couldnt_check", "The message text was not in what MoEngage loaded", ""
        if field == "template_status":
            return "couldnt_check", "MoEngage did not load the template's approval status", ""
        return "couldnt_check", "MoEngage did not load the " + field.replace("_", " ") + " for this campaign", ""
    if "unavailable on this hosted deployment" in low:
        return "couldnt_check", "Live link checks are not available here yet. Open the links yourself before sending", ""
    if "needs a network run" in low:
        return "couldnt_check", "Live link checks are turned off in the panel settings", "livelinks"
    return "couldnt_check", _sentence(reason), ""


def build_view(run: dict, findings: list[dict]) -> dict:
    """`run` is a stored run (get_run); `findings` is the acknowledged-aware
    list from decorate_run, so a marked finding arrives marked."""
    fields = run.get("fields") or {}
    context = run.get("context") or {}
    channel = str(fields.get("channel", "")).strip().lower()
    custom = {c.get("rule_id"): c.get("name", "") for c in context.get("custom_checks", []) or []}

    problems = []
    for f in findings:
        rid = f.get("rule_id", "")
        title = RULES[rid][1] if rid in RULES else (custom.get(rid) or _sentence(rid.replace("_", " ")))
        problems.append({
            "rule_id": rid, "title": title, "why": _sentence(f.get("message", "")),
            "where": RULES[rid][2] if rid in RULES else "",
            "strict": f.get("determinism") != "advisory",
            "not_ready": NOT_READY.get(rid, ""),
            "acknowledged": bool(f.get("acknowledged")),
            "severity": f.get("severity", "medium"),
            "saving_rupees": f.get("saving_rupees", ""),
        })
    failed = {p["rule_id"] for p in problems}

    has_text = any(fields.get(k) not in (None, "", []) for k in ("body", "template_body", "subject"))
    unrecognised_channel = False
    didnt, couldnt = {}, []
    for item in run.get("not_verified") or []:
        rid = item.get("rule_id", "")
        if rid == "channel_recognised":
            unrecognised_channel = True
            continue
        kind, reason, action = _sort(rid, item.get("reason", ""), channel, failed, has_text)
        name = _name(rid, custom)
        # a custom check's reason arrives as "name: reason"; say the name once
        if reason.lower().startswith(name.lower() + ": "):
            reason = _sentence(reason[len(name) + 2:])
        if kind == "couldnt_check":
            couldnt.append({"rule_id": rid, "name": name, "reason": reason})
            continue
        # the six sheet checks usually share one reason. one row, counted.
        key = ("brief" if rid.startswith("brief_") else rid, reason)
        row = didnt.setdefault(key, {"rule_ids": [], "name": "", "reason": reason, "action": action})
        row["rule_ids"].append(rid)
    didnt_apply = []
    for (group, _), row in didnt.items():
        count = len(row["rule_ids"])
        row["name"] = (("1 sheet check" if count == 1 else f"{count} sheet checks")
                       if group == "brief" else _name(row["rule_ids"][0], custom))
        row["count"] = count
        didnt_apply.append(row)

    passed = [{"rule_id": rid, "name": _name(rid, custom)} for rid in context.get("passed", []) or []]

    # could the campaign be read at all? three ways it could not, each with its
    # own why and its own next step. "couldn't read" is never shown as green.
    read = {"ok": True, "why": "", "todo": ""}
    if not run.get("matched"):
        read = {"ok": False,
                "why": "The page did not load a campaign draft Waffled recognises.",
                "todo": "Save the campaign as a draft in MoEngage, then reload the page."}
    elif unrecognised_channel:
        read = {"ok": False,
                "why": "Waffled does not know this campaign type yet, so the checks for its channel did not run.",
                "todo": "Check the content and settings by hand before sending."}
    elif run.get("verdict") == "incomplete" and not problems:
        read = {"ok": False,
                "why": "MoEngage had not loaded enough of this campaign to check it.",
                "todo": "Save the campaign as a draft, then reload the page."}

    return {
        "read": read,
        "channel": _CHANNELS.get(channel, _sentence(channel)),
        "campaign_name": fields.get("campaign_name", ""),
        "checked_at": run.get("created_at"),
        "problems": problems,
        "passed": passed,
        "didnt_apply": didnt_apply,
        "couldnt_check": couldnt,
    }
