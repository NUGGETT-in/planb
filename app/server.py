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
from app.store import (get_acknowledgements, get_run, init_store, list_runs,
                       save_capture, save_check_run, set_acknowledgement)

RAW_DIR = Path(__file__).resolve().parent.parent / "raw_uploads"
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))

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

    RAW_DIR.mkdir(exist_ok=True)
    raw_name = f"{int(time.time())}_{uuid.uuid4().hex[:8]}.har"
    (RAW_DIR / raw_name).write_bytes(data)  # raw before parse, always

    capture = parse_har(data)
    extracted = extract_campaign(capture, vendor=vendor)
    verdict = run_checks(extracted, network=network)

    capture_id = save_capture(filename, vendor, raw_name, extracted)
    return save_check_run(capture_id, verdict)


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
        "campaign_key": key,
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


@app.post("/api/report-import")
def report_import(
    filename: str = Form(...),
    workspace_id: str = Form(""),
    api_key: str = Form(""),
    data_center: str = Form("api-01"),
) -> dict:
    """ingest a campaign report the team created in the moengage dashboard
    (reports > campaigns > new report, delivery 'rest api'). this is the only
    documented route to whatsapp/connected-app names and channels, and it stays
    human-initiated: we only fetch a file a person chose to generate."""
    import os

    from app.enrich import enrich_records
    from app.report_ingest import directory_from_rows, download_campaign_report
    from app.store import list_history, save_history

    workspace_id = workspace_id.strip() or os.environ.get("MOENGAGE_WORKSPACE_ID", "")
    api_key = api_key.strip() or os.environ.get("MOENGAGE_API_KEY", "")
    data_center = data_center.strip() or os.environ.get("MOENGAGE_DC", "api-01")
    if not workspace_id or not api_key:
        raise HTTPException(status_code=422, detail="no moengage keys: pass them in the form "
                            "or set MOENGAGE_WORKSPACE_ID and MOENGAGE_API_KEY in the environment.")

    result = download_campaign_report(workspace_id, api_key, data_center, filename.strip())
    if not result["ok"]:
        return {"ok": False, "detail": result["detail"], "rows": 0, "enriched": 0}

    directory = directory_from_rows(result["rows"])
    records = list_history()
    enriched = enrich_records(records, directory)
    if enriched:
        save_history(records)
    return {"ok": True, "detail": result["detail"], "rows": len(result["rows"]),
            "directory_size": len(directory), "enriched": enriched}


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
    }
