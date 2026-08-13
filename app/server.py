"""
the phase-1 surface: upload a HAR, pick the vendor, get a verdict.

deliberately small. no accounts yet (the audit is delivered by us, to us, in phase 1),
no branding (the company has no name), nothing written anywhere except the raw upload
kept on disk (raw-before-parse rule).
"""

import json
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse

from app.check_engine import run_checks
from app.extraction import extract_campaign
from app.har_parser import parse_har

RAW_DIR = Path(__file__).resolve().parent.parent / "raw_uploads"

app = FastAPI(title="audit machine (phase 1)")

_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>campaign check</title>
<style>
  body { font: 15px/1.5 system-ui, sans-serif; max-width: 640px; margin: 48px auto; padding: 0 16px; color: #1a1a1a; }
  h1 { font-size: 20px; } .hint { color: #666; font-size: 13px; }
  form { margin-top: 20px; padding: 20px; border: 1px solid #ddd; border-radius: 10px; }
  select, input[type=file] { display: block; margin: 8px 0 16px; }
  button { padding: 9px 18px; border: 0; border-radius: 8px; background: #1a1a1a; color: #fff; cursor: pointer; }
  pre { background: #f6f6f6; border: 1px solid #e5e5e5; border-radius: 8px; padding: 14px; overflow-x: auto; font-size: 12.5px; }
</style></head><body>
<h1>campaign check</h1>
<p class="hint">upload a HAR saved from a campaign screen (devtools, network tab, save all as HAR with content). the file is parsed here and checked; nothing is sent anywhere else.</p>
<form action="/check" method="post" enctype="multipart/form-data">
  <label>vendor</label>
  <select name="vendor"><option value="moengage">moengage</option><option value="demo">demo</option></select>
  <label>har file</label>
  <input type="file" name="file" accept=".har,application/json" required>
  <label><input type="checkbox" name="network" value="1"> also test links on the live network</label>
  <button type="submit">run the checks</button>
</form>
</body></html>"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return _PAGE


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok", "phase": 1}


@app.post("/check")
async def check_har(
    file: UploadFile = File(...),
    vendor: str = Form("moengage"),
    network: str = Form(""),
) -> dict:
    data = await file.read()
    if len(data) > 100 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="that HAR is over 100 mb. capture a shorter session.")

    # raw before parse, always.
    RAW_DIR.mkdir(exist_ok=True)
    raw_name = f"{int(time.time())}_{uuid.uuid4().hex[:8]}.har"
    (RAW_DIR / raw_name).write_bytes(data)

    try:
        capture = parse_har(data)
        extracted = extract_campaign(capture, vendor=vendor)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))

    verdict = run_checks(extracted, network=bool(network))
    return {
        "capture": {
            "raw_ref": raw_name,
            "responses_seen": len(capture.responses),
            "json_responses": len(capture.json_responses()),
            "vendor": vendor,
            "matched": extracted["matched"],
            "fields_extracted": sorted(extracted["fields"].keys()),
            "note": extracted.get("unmatched_note"),
        },
        **verdict,
    }
