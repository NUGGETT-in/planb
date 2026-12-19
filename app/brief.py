"""
briefs: what the campaign was supposed to be.

every rule in the rulepack encodes a universal truth - tokens must resolve, an
sms bills per segment, a paused template will not send. none of them know what
this particular campaign was asked to do. a brief is that missing half: the
sheet somebody filled in before the campaign existed, saying which segment, what
offer, which date, what the copy should read.

the brief normalises into the same flat field vocabulary extraction already
produces, which buys three comparisons off one parser:

  campaign vs rulepack   is the campaign well formed        (already existed)
  campaign vs brief      does it match what was asked for   (matches_brief)
  brief vs rulepack      is what was asked for even sendable

the third one matters more than it looks. a campaign can match its brief exactly
and still be broken, because the brief specified a 200-character sms with an
emoji in it. checking the brief costs nothing extra: it is the same field dict,
so run_checks runs on it unchanged.

two rules this module exists to enforce.

  a brief is snapshotted, never read live. a sheet edited between two runs would
  otherwise change the verdict of an unchanged capture, and the same capture
  checked twice must return an identical verdict. the bytes are archived and
  hashed, and the parsed snapshot is what every comparison reads.

  a brief is never guessed onto a campaign. real sheets carry no moengage
  campaign id - they are written before the campaign exists - so the join is by
  channel and name, and where that is not decisive the answer is a list of
  candidates for a human to choose from, never a pick. see match_brief below for
  what the numbers say about why.
"""

import csv
import difflib
import hashlib
import io
import re
import time
import uuid
from pathlib import Path

from app.identity import campaign_key

from app.deployment import storage_path

RAW_DIR = storage_path("raw_briefs")

# sheet headers to waffled field names. the same tolerant approach report_ingest
# takes with dashboard exports: whoever built the sheet chose the columns, and a
# column we do not recognise is kept under its own normalised name rather than
# dropped.
_HEADER_ALIASES = {
    "campaign_id": "campaign_id", "campaign id": "campaign_id", "id": "campaign_id",
    "moengage id": "campaign_id", "moengage_id": "campaign_id",
    "campaign_name": "campaign_name", "campaign name": "campaign_name",
    "name": "campaign_name", "campaign": "campaign_name",
    "channel": "channel", "campaign_type": "channel", "campaign type": "channel",
    "subject": "subject", "subject line": "subject", "title": "subject",
    "body": "body", "message": "body", "copy": "body", "script": "body",
    "message copy": "body", "approved copy": "body", "content": "body",
    "segment": "target_audience", "audience": "target_audience",
    "target audience": "target_audience", "target_audience": "target_audience",
    "send_time": "send_time", "send time": "send_time", "send date": "send_time",
    "schedule": "send_time", "date": "send_time",
    "template": "template_name", "template name": "template_name",
    "sender": "sms_sender", "sender id": "sms_sender", "sender_id": "sms_sender",
    "offer": "offer", "discount": "offer",
    # a team with real sign-off discipline can say so in the sheet, and the copy
    # rules go back to exact matching for that row. see brief_copy_matches.
    "copy status": "copy_status", "copy_status": "copy_status",
    "approval": "copy_status", "approval status": "copy_status",
    "sign off": "copy_status", "sign-off": "copy_status", "signoff": "copy_status",
    # the columns a real moengage-shaped workbook uses
    "message / body": "body", "email body": "body", "card description": "body",
    "subject line": "subject", "card title": "subject",
    "select audience": "select_audience", "segment / filter": "target_audience",
    "exclude users": "exclude_users",
    "send date & time": "send_time", "send campaign (delivery)": "delivery",
    "sms sender / header": "sms_sender", "select sender": "wa_sender",
    "from address": "email_from", "from name": "email_sender",
    "preview text": "email_preview_text",
    "select template": "template_name", "sms template": "template_name",
    "push template": "template_name", "rcs template / rich card": "template_name",
    "click action / deep link": "deep_link",
    "frequency capping / ignore": "frequency_capping",
    "campaign tags": "campaign_tags", "time zone": "time_zone",
    "summary / subtitle": "subtitle",
}

# columns that describe the brief rather than the campaign, and must never be
# compared as if they were campaign fields
_NOT_A_FIELD = {"campaign_id", "campaign_name", "notes", "owner", "status",
                "campaign_tags"}

# a real brief workbook has one tab per channel and no channel column: the tab
# is where the channel lives, which is why these are read as xlsx rather than as
# a flattened csv export.
_TAB_CHANNELS = {
    "push": "push", "sms": "sms", "rcs": "rcs", "email": "email",
    "whatsapp": "whatsapp", "whats app": "whatsapp", "wa": "whatsapp",
    "in-app": "inapp", "inapp": "inapp", "in app": "inapp",
}
_SKIP_TABS = {"readme", "read me", "instructions", "notes", "config", "cover"}

# trailing serials some sheets add to keep rows unique ("... - Jul W3 #691").
# they are bookkeeping, not part of the name a marketer types into the dashboard.
_SERIAL = re.compile(r"\s*[#(]\s*\d+\s*\)?\s*$")


def normalise_name(name) -> str:
    """the form two names are compared in: no serial, no punctuation, no case.

    a marketer retypes a campaign name into the dashboard by hand, so trailing
    spaces, double spaces and an en dash where the sheet had a hyphen are all
    noise. what survives is the words.
    """
    without_serial = _SERIAL.sub("", str(name or "")).strip()
    return re.sub(r"[^a-z0-9]+", " ", without_serial.lower()).strip()


def match_key(vendor: str, channel, name) -> str:
    """the join between a sheet row and a captured campaign.

    measured on a real 1013-row client sheet, with the bookkeeping serial
    removed, so these are not guesses:

      name alone                 25.0% of rows collide
      channel + name              3.0%
      channel + name + send date  0.0%

    name alone is not a key: a quarter of rows share one, mostly because the
    same campaign legitimately runs on several channels. channel is free - the
    capture derives it and the workbook puts it in the tab name - and it removes
    seven eighths of the problem.

    send date is deliberately not in the key. it would close the remaining 3%
    on paper, but a campaign rescheduled in the dashboard would then stop
    matching its own brief, which turns a rare ambiguity into a routine one.
    the residue is reported as ambiguous with candidates instead.
    """
    return f"{vendor}:{str(channel or '').strip().lower()}:{normalise_name(name)}"


def _normalise_header(header: str) -> str:
    cleaned = (header or "").replace("﻿", "").strip().lower()
    return _HEADER_ALIASES.get(cleaned, cleaned)


def _archive(filename: str, payload: bytes, org_id: str = "") -> str:
    """raw before parse, the same rule every other input obeys.

    org_id is optional so the pure-parsing tests that call parse_brief
    directly (no server, no organisation) keep working unchanged; every real
    request through the server passes its org_id, keeping one organisation's
    sheets out of another's folder.
    """
    name = f"brief_{int(time.time())}_{uuid.uuid4().hex[:8]}_{filename}"
    target_dir = (RAW_DIR / org_id) if org_id else RAW_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / name).write_bytes(payload)
    return f"{org_id}/{name}" if org_id else name


def content_hash(payload: bytes) -> str:
    """identifies the snapshot. a re-upload of an unchanged sheet is the same
    brief, and a changed sheet is visibly a different one."""
    return hashlib.sha256(payload).hexdigest()[:16]


def _decode(payload: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    return payload.decode("utf-8", errors="replace")


def _rows_from_workbook(payload: bytes) -> tuple[list[dict], list[str]]:
    """every data row across every channel tab, tagged with its tab's channel.

    the channel lives in the tab name, not in a column, which is the reason a
    workbook is read as a workbook rather than as a flattened csv export: the
    export would drop the one field that makes a name specific enough to match.
    """
    import openpyxl

    workbook = openpyxl.load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
    rows, skipped = [], []
    for tab in workbook.sheetnames:
        label = tab.strip().lower()
        if label in _SKIP_TABS:
            continue
        channel = _TAB_CHANNELS.get(label)
        if channel is None:
            skipped.append(tab)
            continue
        sheet = workbook[tab]
        header = None
        for raw in sheet.iter_rows(values_only=True):
            if header is None:
                header = [_normalise_header(str(cell or "")) for cell in raw]
                continue
            if not any(str(cell or "").strip() for cell in raw):
                continue
            row = {"channel": channel}
            for index, cell in enumerate(raw):
                if index < len(header) and header[index] and cell is not None:
                    value = str(cell).strip()
                    if value:
                        row.setdefault(header[index], value)
            if row.get("campaign_name"):
                rows.append(row)
    workbook.close()
    return rows, skipped


def _looks_like_xlsx(payload: bytes) -> bool:
    return payload[:4] == b"PK"


def parse_brief(filename: str, payload: bytes, vendor: str = "moengage", org_id: str = "") -> dict:
    """csv bytes -> {ok, detail, raw_ref, content_hash, rows, campaigns}.

    `campaigns` maps a campaign key to that campaign's expectations, ready to
    compare. failure is data, not an exception, the way every other ingest in
    this codebase reports it.
    """
    raw_ref = _archive(filename, payload, org_id)
    result = {"ok": False, "detail": "", "raw_ref": raw_ref,
              "content_hash": content_hash(payload), "rows": [], "campaigns": {}}

    if _looks_like_xlsx(payload):
        try:
            rows, skipped = _rows_from_workbook(payload)
        except Exception as error:                 # a corrupt or exotic workbook
            result["detail"] = (f"that xlsx could not be read ({type(error).__name__}). "
                                "the upload is kept; try exporting it again.")
            return result
        if not rows:
            result["detail"] = ("no channel tab in that workbook had rows with a "
                                "campaign name. tabs are matched by name: "
                                + ", ".join(sorted(set(_TAB_CHANNELS))) + ".")
            return result
        result["skipped_tabs"] = skipped
        return _finish(result, rows, vendor)

    text = _decode(payload)
    if not text.strip():
        result["detail"] = "that file is empty."
        return result

    # sniff the delimiter: sheets export as comma, but a tab-separated paste is
    # common enough to be worth accepting rather than failing on
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel

    reader = csv.reader(io.StringIO(text), dialect)
    try:
        header = next(reader)
    except StopIteration:
        result["detail"] = "that file has no header row."
        return result

    columns = [_normalise_header(h) for h in header]
    if not any(c in ("campaign_id", "campaign_name") for c in columns):
        result["detail"] = (
            "the sheet needs a campaign id or campaign name column so each row can "
            "be matched to a campaign. nothing is guessed: without one, a brief "
            f"could land on the wrong campaign. columns found: {', '.join(columns)}.")
        return result

    rows = []
    for raw_row in reader:
        if not any((cell or "").strip() for cell in raw_row):
            continue
        row = {}
        for index, cell in enumerate(raw_row):
            if index < len(columns) and columns[index]:
                value = (cell or "").strip()
                if value:
                    row[columns[index]] = value
        if row:
            rows.append(row)

    result["rows"] = rows
    if not rows:
        result["detail"] = "that sheet has a header but no rows."
        return result

    return _finish(result, rows, vendor)


def _finish(result: dict, rows: list, vendor: str) -> dict:
    """rows -> campaigns keyed for matching. shared by the csv and xlsx paths."""
    campaigns, collisions = {}, set()
    for row in rows:
        name = row.get("campaign_name")
        if not name:
            continue
        key = match_key(vendor, row.get("channel", ""), name)
        if key in campaigns:
            collisions.add(key)
        campaigns[key] = {
            "campaign_key": key,
            "campaign_name": name,
            "expectations": {field: value for field, value in row.items()
                             if field not in _NOT_A_FIELD},
            "row": row,
        }

    # two rows that are the same channel and the same name is ambiguous, and
    # ambiguity here means comparing against an intent nobody chose. neither is
    # adopted; a human pins one or fixes the sheet.
    for key in collisions:
        campaigns[key] = {"campaign_key": key, "ambiguous": True,
                          "campaign_name": campaigns[key]["campaign_name"],
                          "expectations": {}, "row": {}}

    result["rows"] = rows
    result["campaigns"] = campaigns
    result["ok"] = True
    result["detail"] = (
        f"{len(rows)} row(s) read, {len(campaigns)} campaign(s) identified"
        + (f", {len(collisions)} ambiguous (same channel and name on more than "
           f"one row)" if collisions else "") + ".")
    return result


# ------------------------------------------------------------------ comparing

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                         "–": "-", "—": "-", " ": " "})

# personalisation tokens differ in spelling between a brief and a dashboard
# ({{first_name}} vs %first_name%), and that difference is not a copy change
_TOKEN = re.compile(r"\{\{[^{}]*\}\}|%%[^%]+%%|\$\{[^{}]*\}|%[a-z_]+%", re.I)

# the numbers a marketer actually gets wrong: offers, prices, durations, codes
_NUMBERS = re.compile(r"\d+(?:[.,]\d+)?\s*%|(?:rs\.?|₹)\s*\d+(?:[.,]\d+)?|\b\d+(?:[.,]\d+)?\b",
                      re.I)


def normalise_text(value) -> str:
    """what two pieces of copy have to agree on: the words, not the typography.

    smart quotes, dashes, casing, runs of whitespace and token spelling are all
    flattened. comparing raw strings would fire a finding on every campaign, and
    a check that is wrong every time gets ignored within a week.
    """
    text = str(value or "").translate(_QUOTES)
    text = _TOKEN.sub(" {token} ", text)
    return " ".join(text.lower().split())


def numbers_in(value) -> list[str]:
    """every number, percentage and rupee figure, normalised for comparison."""
    found = []
    for match in _NUMBERS.findall(str(value or "").translate(_QUOTES)):
        cleaned = match.lower().replace(" ", "").replace(",", "").replace("rs.", "₹")
        cleaned = cleaned.replace("rs", "₹")
        found.append(cleaned)
    return found


# how alike two pieces of copy have to be before the difference is just editing.
# a subject reworded between the brief and the build is the normal life of a
# campaign; a rule that fires on every campaign teaches people to scroll past
# findings, which costs more than the drift it reports. measured against the
# rewrites in the v1 test sheets: polished lines land around 0.75-0.95, a
# genuinely different message lands under 0.5.
COPY_SAME_ENOUGH = 0.62


def similarity(expected, actual) -> float:
    """0-1 on the normalised words. the same measure the brief matcher uses to
    suggest candidates, so drift and matching cannot disagree about what 'close'
    means."""
    return difflib.SequenceMatcher(None, normalise_text(expected),
                                   normalise_text(actual)).ratio()


def compare(expected, actual, how: str) -> dict:
    """-> {match: bool, how, expected, actual, detail}. never raises."""
    if how == "materially_rewritten":
        # the numbers rule already owns offers and prices, strictly. this one is
        # only about whether the message is still the message that was asked for.
        ratio = similarity(expected, actual)
        if ratio >= COPY_SAME_ENOUGH:
            return {"match": True, "how": how, "expected": str(expected),
                    "actual": str(actual),
                    "detail": f"reworded but recognisably the same copy ({ratio:.0%} alike)"}
        return {"match": False, "how": how, "expected": str(expected),
                "actual": str(actual),
                "detail": (f"only {ratio:.0%} of the approved copy survives. "
                           + _first_difference(normalise_text(expected),
                                               normalise_text(actual)))}

    if how == "numbers_match":
        want, got = numbers_in(expected), numbers_in(actual)
        missing = [n for n in want if n not in got]
        return {"match": not missing, "how": how,
                "expected": ", ".join(want) or "no numbers in the brief",
                "actual": ", ".join(got) or "no numbers in the campaign",
                "detail": ("the brief's " + ", ".join(missing) + " is not in the campaign")
                          if missing else "every number in the brief appears"}

    if how == "contains":
        want, got = normalise_text(expected), normalise_text(actual)
        return {"match": bool(want) and want in got, "how": how,
                "expected": str(expected), "actual": str(actual),
                "detail": "the brief's text does not appear in the campaign"}

    want, got = normalise_text(expected), normalise_text(actual)
    return {"match": want == got, "how": "equals_normalised",
            "expected": str(expected), "actual": str(actual),
            "detail": _first_difference(want, got)}


def _first_difference(want: str, got: str) -> str:
    """where two normalised strings part company, for a message a human can act
    on. a diff of two long strings is unreadable; the first divergence is not."""
    if want == got:
        return "identical once normalised"
    for index, (a, b) in enumerate(zip(want, got)):
        if a != b:
            # back up to the start of the word, so neither side is cut mid-word
            start = want.rfind(" ", 0, index) + 1
            lead = "from the start" if start == 0 else f"after '{want[:start].strip()}'"
            return (f"they differ {lead}: the brief says '{_words(want[start:])}' "
                    f"and the campaign says '{_words(got[start:])}'")
    shorter, longer = (want, got) if len(want) < len(got) else (got, want)
    who = "the campaign" if shorter == want else "the brief"
    return f"{who} carries {len(longer) - len(shorter)} characters the other does not"


def _words(text: str, limit: int = 40) -> str:
    """the opening of text, cut at a word boundary rather than mid-word."""
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit)
    return text[:cut if cut > 0 else limit] + "..."


def brief_as_campaign(brief: dict) -> dict:
    """the brief in the shape run_checks expects, so the whole rulepack can be
    run against it. this is what answers 'is what was asked for even sendable'.

    the campaign name comes back in here. it is stripped out of `expectations`
    because it identifies the row rather than describing the message, but the
    rulepack has a rule about campaigns being named and it should not fire on a
    brief that does in fact name one.
    """
    fields = dict((brief or {}).get("expectations") or {})
    name = (brief or {}).get("campaign_name")
    if name and "campaign_name" not in fields:
        fields["campaign_name"] = name
    return {"vendor": "brief", "matched": True, "fields": fields}
