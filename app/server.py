"""
the product surface: run a check, see the verdict, browse history.

the product name is plan B (pavan, 14 aug 2026), a deliberate working name until a
final one is chosen; renaming is a template-level change. every capture and verdict
is persisted, so the site accumulates history and future features (timelines, flows,
the saves counter) have a home to grow into.

two entry points do the same work:
  POST /check      browser form -> redirect to the verdict page
  POST /api/check  json in/out, for scripts and integrations
"""

import json
import time
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.acknowledge import campaign_key, decorate_run
from app.check_engine import run_checks
from app.extraction import extract_campaign
from app.har_parser import parse_har
from app.brief import brief_as_campaign, parse_brief
from app.brief_match import resolve as resolve_brief
from app.store import (clear_brief_pin, get_acknowledgements, get_brief_pin, get_run,
                       init_store, latest_brief, list_briefs, list_runs, save_brief,
                       save_capture, save_check_run, set_acknowledgement,
                       set_brief_pin)

from app.workspace import describe as store_label, raw_dir

RAW_DIR = raw_dir("raw_uploads")
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))

# every page names the engagement it is reading, so nobody renders one
# customer's audit while looking at another customer's store.
templates.env.globals["store"] = store_label()

app = FastAPI(title="plan B")

# the browser extension posts to /api/check from a chrome-extension:// origin.
# only that scheme is allowed; regular websites still cannot call the api cross-origin.
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

# allow_private_network answers chrome's private-network-access preflight -
# without it, an extension page calling localhost fails as plain "Failed to fetch".
app.add_middleware(CORSMiddleware, allow_origin_regex=r"chrome-extension://.*",
                   allow_methods=["POST"], allow_headers=["*"],
                   allow_private_network=True)


@app.on_event("startup")
def _startup() -> None:
    init_store()


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d %b %H:%M")


def _process(data: bytes, filename: str, vendor: str, network: bool) -> str:
    """the whole pipeline: archive raw, parse, extract, check, persist. returns run id.
    raises ValueError with a plain message for bad input."""
    if len(data) > 100 * 1024 * 1024:
        raise ValueError("that HAR is over 100 mb. capture a shorter session.")

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_name = f"{int(time.time())}_{uuid.uuid4().hex[:8]}.har"
    (RAW_DIR / raw_name).write_bytes(data)  # raw before parse, always

    capture = parse_har(data)
    extracted = extract_campaign(capture, vendor=vendor)

    # the brief is looked up once, here, and the snapshot it returns is what the
    # rules compare against. reading the sheet live at every render would mean an
    # unchanged capture could change its verdict, which the determinism rule
    # forbids - so the snapshot is fixed at check time and stored with the run.
    key = campaign_key(vendor, extracted.get("fields", {}))
    snapshot = latest_brief(vendor)
    match = resolve_brief(vendor, extracted.get("fields", {}),
                          (snapshot or {}).get("campaigns", {}), get_brief_pin(key))
    brief = match["brief"]
    if brief is not None and snapshot:
        brief = dict(brief, brief_id=snapshot["brief_id"],
                     content_hash=snapshot["content_hash"])
    elif snapshot and match["reason"]:
        # a sheet exists but this campaign's row could not be identified. that is
        # a different problem from having no sheet, and says so.
        brief = {"unmatched_reason": match["reason"]}
    verdict = run_checks(extracted, network=network, brief=brief)

    capture_id = save_capture(filename, vendor, raw_name, extracted)
    return save_check_run(capture_id, verdict)


def _brief_context(run: dict) -> dict:
    """what to say on a run page about the intent it was checked against.

    the snapshot used at check time is named in the findings themselves. this
    resolves again against what is on file now, so a sheet edited since the run
    is reported as exactly that, and an unmatched campaign can offer the human a
    list of rows to pin rather than a dead end.
    """
    used_hash, used_id = "", ""
    for finding in run.get("findings", []):
        evidence = finding.get("evidence")
        if isinstance(evidence, dict) and evidence.get("brief_hash"):
            used_hash = evidence["brief_hash"]
            used_id = evidence.get("brief_id", "")
            break

    key = campaign_key(run["vendor"], run["fields"], run["id"])
    pin = get_brief_pin(key)
    snapshot = latest_brief(run["vendor"])
    match = resolve_brief(run["vendor"], run["fields"],
                          (snapshot or {}).get("campaigns", {}), pin)
    return {
        "campaign_key": key,
        "have_sheet": bool(snapshot),
        "filename": (snapshot or {}).get("filename", ""),
        "on_file_hash": (snapshot or {}).get("content_hash", ""),
        "used_hash": used_hash,
        "used_id": used_id,
        "matched": match["matched"],
        "matched_how": match["reason"],
        "matched_key": match["key"],
        "candidates": match["candidates"],
        "pinned_to": pin,
        "changed_since": bool(used_hash and snapshot
                              and snapshot.get("content_hash") != used_hash),
    }


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok", "phase": 1}


@app.get("/")
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {
        "active": "check", "recent": list_runs(limit=5),
    })


@app.post("/check")
async def check_form(
    request: Request,
    file: UploadFile = File(...),
    vendor: str = Form("moengage"),
    network: str = Form(""),
):
    data = await file.read()
    try:
        run_id = _process(data, file.filename or "upload.har", vendor, bool(network))
    except ValueError as error:
        # a human on the form gets a page, not raw json
        return templates.TemplateResponse(request, "error.html", {
            "message": "the file could not be checked.", "detail": str(error),
        }, status_code=422)
    return RedirectResponse(url=f"/runs/{run_id}", status_code=303)


@app.get("/runs/{run_id}")
def run_page(request: Request, run_id: str):
    run = get_run(run_id)
    if run is None:
        return templates.TemplateResponse(request, "error.html", {
            "message": "no such check run.",
            "detail": "the link may be stale, or this run was made against a different "
                      "local store. every run ever made on this store is in history.",
        }, status_code=404)
    key = campaign_key(run["vendor"], run["fields"], run["id"])
    view = decorate_run(run, get_acknowledgements(key))
    # findings' evidence rendered as compact json for the page
    for finding in view["findings"]:
        if isinstance(finding.get("evidence"), (dict, list)):
            finding["evidence"] = json.dumps(finding["evidence"], ensure_ascii=False)
    from app.summary import build_summary
    return templates.TemplateResponse(request, "result.html", {
        "active": "check", "run": run, "when": _when(run["created_at"]),
        "findings": view["findings"], "outstanding": view["outstanding"],
        "campaign_key": key, "brief": _brief_context(run),
        "extracted_keys": sorted(run["fields"].keys()),
        "summary": build_summary(run["fields"]),
    })


@app.get("/history")
def history(request: Request):
    runs = list_runs()
    for r in runs:
        r["when"] = _when(r["created_at"])
    return templates.TemplateResponse(request, "history.html", {
        "active": "history", "runs": runs,
    })


@app.post("/api/collect")
def collect_endpoint(
    start_date: str = Form(...),
    end_date: str = Form(...),
    workspace_id: str = Form(""),
    api_key: str = Form(""),
    data_center: str = Form("api-01"),
) -> dict:
    """pull campaign history from moengage's documented stats api (read-only) and
    store it. credentials come from the form or, if blank, from the environment
    (MOENGAGE_WORKSPACE_ID / MOENGAGE_API_KEY / MOENGAGE_DC) so keys need not
    transit the browser."""
    import os

    from app.collector import collect_moengage_stats
    from app.enrich import enrich_records, fetch_campaign_directory
    from app.store import save_history

    workspace_id = workspace_id.strip() or os.environ.get("MOENGAGE_WORKSPACE_ID", "")
    api_key = api_key.strip() or os.environ.get("MOENGAGE_API_KEY", "")
    data_center = data_center.strip() or os.environ.get("MOENGAGE_DC", "api-01")
    if not workspace_id or not api_key:
        raise HTTPException(status_code=422, detail="no moengage keys: pass them in the form "
                            "or set MOENGAGE_WORKSPACE_ID and MOENGAGE_API_KEY in the environment.")

    result = collect_moengage_stats(workspace_id, api_key, data_center, start_date, end_date)
    enriched = 0
    enrich_detail = ""
    if result["records"]:
        # the stats api returns no names or channels; the documented campaigns
        # api does. best-effort - a failure here never loses collected stats.
        lookup = fetch_campaign_directory(workspace_id, api_key, data_center)
        enriched = enrich_records(result["records"], lookup["directory"])
        enrich_detail = lookup["detail"]
    stored = save_history(result["records"]) if result["records"] else 0
    return {"ok": result["ok"], "detail": result["detail"],
            "campaigns_collected": len(result["records"]), "stored": stored,
            "pages": result["pages"],
            "enriched": enriched, "enrich_detail": enrich_detail}


def _apply_report_rows(rows: list) -> dict:
    """name the collected campaigns from a report's rows.

    the stats api returns numbers with no names or channels, so an audit built
    from it alone says "campaign 69b4256..." where it should say what the
    campaign was called. a dashboard report export is the documented way to fill
    that in, and this is the one place it happens - both doors below reach it.
    """
    from app.enrich import enrich_records
    from app.report_ingest import directory_from_rows
    from app.store import list_history, save_history

    directory = directory_from_rows(rows)
    records = list_history()
    enriched = enrich_records(records, directory)
    if enriched:
        save_history(records)
    return {"rows": len(rows), "directory_size": len(directory), "enriched": enriched}


def _report_credentials(workspace_id: str, api_key: str, data_center: str) -> tuple:
    """form first, environment second, so keys need not transit the browser."""
    import os

    workspace_id = workspace_id.strip() or os.environ.get("MOENGAGE_WORKSPACE_ID", "")
    api_key = api_key.strip() or os.environ.get("MOENGAGE_API_KEY", "")
    data_center = data_center.strip() or os.environ.get("MOENGAGE_DC", "api-01")
    if not workspace_id or not api_key:
        raise ValueError("no moengage keys: pass them in the form or set "
                         "MOENGAGE_WORKSPACE_ID and MOENGAGE_API_KEY in the environment.")
    return workspace_id, api_key, data_center


def _report_page_context(outcome: dict | None = None) -> dict:
    """the page's own state: why anyone would import a report at all.

    it counts the collected campaigns still missing a name, because that number
    is the whole reason this screen exists - and after an import it is the
    measure of whether it worked.
    """
    from app.store import list_history

    history = list_history()
    unnamed = [r for r in history if not (r.get("name") or "").strip()]
    return {
        "active": "audit", "outcome": outcome,
        "collected": len(history),
        "unnamed": len(unnamed),
        "sample_unnamed": [r["campaign_id"] for r in unnamed[:5]],
    }


@app.get("/report-import")
def report_import_page(request: Request):
    return templates.TemplateResponse(request, "report_import.html", _report_page_context())


@app.post("/report-import")
async def report_import_form(
    request: Request,
    file: UploadFile = File(None),
    filename: str = Form(""),
    workspace_id: str = Form(""),
    api_key: str = Form(""),
    data_center: str = Form("api-01"),
):
    """two doors, because moengage has two: a report created with email delivery
    cannot be fetched through the rest api at all ("Requested Report can't be
    exported through REST API"), so the file the team was mailed is the capture.
    a report created with rest-api delivery can be fetched by name.
    """
    from app.report_ingest import download_campaign_report, ingest_report_bytes

    def problem(detail):
        return templates.TemplateResponse(request, "error.html", {
            "message": "that report could not be imported.", "detail": detail,
        }, status_code=422)

    data = await file.read() if file is not None else b""
    if data:
        result = ingest_report_bytes(file.filename or "report.zip", data)
    elif filename.strip():
        try:
            workspace_id, api_key, data_center = _report_credentials(
                workspace_id, api_key, data_center)
        except ValueError as error:
            return problem(str(error))
        result = download_campaign_report(workspace_id, api_key, data_center, filename.strip())
    else:
        return problem("choose the report file you were mailed, or give the filename of a "
                       "report created with rest-api delivery.")

    if not result["ok"]:
        return problem(result["detail"])

    outcome = dict(_apply_report_rows(result["rows"]), detail=result["detail"])
    return templates.TemplateResponse(request, "report_import.html",
                                      _report_page_context(outcome))


@app.post("/api/report-import")
def report_import(
    filename: str = Form(...),
    workspace_id: str = Form(""),
    api_key: str = Form(""),
    data_center: str = Form("api-01"),
) -> dict:
    """fetch a campaign report the team created in the moengage dashboard with
    rest-api delivery. the browser form at /report-import runs the same ingest
    and also takes the file directly, which is the only route for an
    email-delivered report."""
    from app.report_ingest import download_campaign_report

    try:
        workspace_id, api_key, data_center = _report_credentials(
            workspace_id, api_key, data_center)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))

    result = download_campaign_report(workspace_id, api_key, data_center, filename.strip())
    if not result["ok"]:
        return {"ok": False, "detail": result["detail"], "rows": 0, "enriched": 0}
    return dict({"ok": True, "detail": result["detail"]}, **_apply_report_rows(result["rows"]))


@app.get("/audit-report")
def audit_report(customer: str = "your company", period: str = "collected window"):
    """the paid deliverable, rendered live from everything stored: collected
    history (real waste math) plus blocked pre-send checks."""
    from fastapi.responses import HTMLResponse

    from app.audit import assemble_audit
    from app.report import render_report

    return HTMLResponse(render_report(assemble_audit(customer, period)))


@app.post("/api/acknowledge")
def acknowledge(
    run_id: str = Form(...),
    rule_id: str = Form(...),
    acknowledged: str = Form(""),
) -> dict:
    """tick a finding off as intentional, or tick it back on.

    the judgement is stored against the campaign, not the run, so re-checking
    the same campaign keeps it. nothing about the stored verdict changes: this
    only affects how a run is read back.
    """
    run = get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"no check run '{run_id}'.")

    known = {f.get("rule_id") for f in run["findings"]}
    if rule_id not in known:
        raise HTTPException(
            status_code=422,
            detail=f"'{rule_id}' is not a finding on this run. it has: "
                   f"{', '.join(sorted(known)) or 'no findings'}.")

    key = campaign_key(run["vendor"], run["fields"], run["id"])
    is_on = str(acknowledged).strip().lower() in ("1", "true", "yes", "on")
    set_acknowledgement(key, rule_id, is_on)

    view = decorate_run(run, get_acknowledgements(key))
    return {"ok": True, "campaign_key": key, "rule_id": rule_id,
            "acknowledged": is_on, "outstanding": view["outstanding"],
            "order": [f["rule_id"] for f in view["findings"]]}


@app.post("/api/brief-pin")
def brief_pin(run_id: str = Form(...), brief_row_key: str = Form("")) -> dict:
    """confirm which sheet row this campaign is, or clear that confirmation.

    the sheet carries no moengage id - a brief is written before the campaign
    exists - so channel and name are all there is to match on, and a small share
    of real campaigns share both. rather than guess between them, plan B asks
    once and remembers the answer against the campaign's own id.
    """
    run = get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"no check run '{run_id}'.")
    key = campaign_key(run["vendor"], run["fields"], run["id"])

    if not brief_row_key:
        clear_brief_pin(key)
        return {"ok": True, "campaign_key": key, "pinned_to": ""}

    snapshot = latest_brief(run["vendor"]) or {"campaigns": {}}
    if brief_row_key not in snapshot["campaigns"]:
        raise HTTPException(
            status_code=422,
            detail=f"'{brief_row_key}' is not a row in the current brief. re-upload "
                   "the sheet, or pick one of the candidates offered on the run.")
    set_brief_pin(key, brief_row_key)
    return {"ok": True, "campaign_key": key, "pinned_to": brief_row_key,
            "detail": "re-run the check to compare against that row."}


def _brief_problems(loaded: dict | None) -> dict:
    """the rulepack run against what the brief asks for.

    computed from the snapshot on every render rather than only at upload, so
    the page says the same thing on a refresh as it did the moment the sheet
    was loaded. cheap: it is the same field dict the checks already take.
    """
    problems = {}
    for key, entry in ((loaded or {}).get("campaigns", {}) or {}).items():
        if entry.get("ambiguous"):
            continue
        verdict = run_checks(brief_as_campaign(entry), input_kind="brief")
        if verdict["findings"]:
            problems[key] = {
                "campaign_name": entry.get("campaign_name", ""),
                "verdict": verdict["verdict"],
                "findings": [{"rule_id": f["rule_id"], "severity": f["severity"],
                              "message": f["message"]} for f in verdict["findings"]],
            }
    return problems


def _brief_page_context(vendor: str = "moengage", unsendable: dict | None = None) -> dict:
    """what the briefs page shows: the snapshot in force, plus earlier ones.

    the rows are flattened here rather than in the template so the page can say
    what each row actually asks for - a brief that specifies nothing is a row
    worth seeing, not an empty cell.
    """
    from app.store import latest_brief, list_briefs

    loaded = latest_brief(vendor)
    rows = []
    for key, entry in sorted((loaded or {}).get("campaigns", {}).items()):
        expectations = entry.get("expectations") or {}
        says = [f"{name.replace('_', ' ')}: {str(value)[:60]}"
                for name, value in sorted(expectations.items())
                if name != "channel" and value not in (None, "", [])]
        rows.append({
            "campaign_name": entry.get("campaign_name", "") or key,
            "channel": expectations.get("channel", ""),
            "ambiguous": bool(entry.get("ambiguous")),
            "says": says,
        })
    return {
        "active": "briefs", "loaded": loaded, "rows": rows,
        "unsendable": unsendable if unsendable is not None else _brief_problems(loaded),
        "history": [dict(b, when=_when(b["created_at"])) for b in list_briefs()],
    }


@app.get("/briefs")
def briefs_page(request: Request, vendor: str = "moengage"):
    return templates.TemplateResponse(request, "briefs.html", _brief_page_context(vendor))


@app.post("/briefs")
async def briefs_form(request: Request, file: UploadFile = File(...),
                      vendor: str = Form("moengage")):
    """the same upload the api takes, answered as a page. a human loading a
    sheet in a browser should never meet raw json, and should see what the
    sheet turned into rather than a success message."""
    data = await file.read()
    try:
        result = await _ingest_brief(data, file.filename or "brief.csv", vendor)
    except ValueError as error:
        return templates.TemplateResponse(request, "error.html", {
            "message": "that brief could not be loaded.", "detail": str(error),
        }, status_code=422)
    return templates.TemplateResponse(
        request, "briefs.html",
        _brief_page_context(vendor, result["problems_with_the_brief_itself"]))


async def _ingest_brief(data: bytes, filename: str, vendor: str) -> dict:
    """parse, snapshot and check one brief sheet. shared by the page and the api
    so the two entry points cannot drift. raises ValueError with a plain message."""
    if len(data) > 10 * 1024 * 1024:
        raise ValueError("that file is over 10 mb. a campaign brief should be a sheet, "
                         "not a database export.")
    parsed = parse_brief(filename, data, vendor=vendor)
    if not parsed["ok"]:
        raise ValueError(parsed["detail"])

    brief_id = save_brief(vendor, filename, parsed["raw_ref"],
                          parsed["content_hash"], parsed["campaigns"])

    # every brief is itself checked against the rulepack. a campaign can match
    # its brief exactly and still be broken, because the brief asked for
    # something unsendable - and that is a fix upstream, not in the dashboard.
    unsendable = {}
    for key, entry in parsed["campaigns"].items():
        if entry.get("ambiguous"):
            continue
        verdict = run_checks(brief_as_campaign(entry), input_kind="brief")
        if verdict["findings"]:
            unsendable[key] = {
                "campaign_name": entry.get("campaign_name", ""),
                "verdict": verdict["verdict"],
                "findings": [{"rule_id": f["rule_id"], "severity": f["severity"],
                              "message": f["message"]} for f in verdict["findings"]],
            }

    return {"ok": True, "brief_id": brief_id, "detail": parsed["detail"],
            "content_hash": parsed["content_hash"],
            "rows": len(parsed["rows"]), "campaigns": len(parsed["campaigns"]),
            "ambiguous": sorted(k for k, v in parsed["campaigns"].items()
                                if v.get("ambiguous")),
            "problems_with_the_brief_itself": unsendable}


@app.post("/api/brief-upload")
async def brief_upload(file: UploadFile = File(...), vendor: str = Form("moengage")) -> dict:
    """take the sheet that says what campaigns were asked to be.

    a file, not a live connection: the same access model as a HAR. the bytes are
    archived before parsing, and the parsed snapshot is immutable, so a verdict
    can always name the exact intent it was checked against.

    the browser form at /briefs runs the same ingest and renders it as a page;
    this returns json and raises 422, the same split /check and /api/check have.
    """
    data = await file.read()
    try:
        return await _ingest_brief(data, file.filename or "brief.csv", vendor)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.get("/api/briefs")
def briefs() -> dict:
    return {"briefs": list_briefs()}


@app.post("/api/check")
async def check_api(
    file: UploadFile = File(...),
    vendor: str = Form("moengage"),
    network: str = Form(""),
) -> dict:
    data = await file.read()
    try:
        run_id = _process(data, file.filename or "upload.har", vendor, bool(network))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    run = get_run(run_id)
    key = campaign_key(run["vendor"], run["fields"], run["id"])
    view = decorate_run(run, get_acknowledgements(key))
    from app.summary import build_summary
    return {
        "run_id": run_id,
        "campaign_key": key,
        "capture": {"vendor": run["vendor"], "matched": run["matched"],
                    "campaign_name": run["fields"].get("campaign_name", ""),
                    "channel": run["fields"].get("channel", ""),
                    "fields_extracted": sorted(run["fields"].keys())},
        "summary": build_summary(run["fields"]),
        "verdict": run["verdict"], "rulepack_version": run["rulepack_version"],
        "duration_ms": run["duration_ms"], "checks_run": run["checks_run"],
        # findings carry `acknowledged` and arrive with the marked ones last.
        # `verdict` above stays the engine's own answer: the stored verdict is
        # never edited by a judgement, only read alongside one.
        "findings": view["findings"], "not_verified": run["not_verified"],
        "outstanding": view["outstanding"],
        "brief": _brief_context(run),
    }
