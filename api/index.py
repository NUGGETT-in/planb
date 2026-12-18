"""vercel entry point for the public demo api. a separate, tiny app: it does not
import app.server, so it never needs a database, keys or sign-in.

routes:
  GET  /api/health             -> {"ok": true}
  GET  /api/demo/scenarios     -> the five channels, each with its brief and draft
  POST /api/demo/check         -> {"channel", "subject"?, "body"?} -> verdict
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI, HTTPException  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from app import public_demo  # noqa: E402

app = FastAPI(title="waffled public demo", docs_url=None, redoc_url=None, openapi_url=None)


class CheckRequest(BaseModel):
    channel: str
    subject: str | None = None
    body: str | None = None


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/demo/scenarios")
def scenarios():
    return public_demo.scenarios()


@app.post("/api/demo/check")
def check(req: CheckRequest):
    try:
        return public_demo.check(req.channel, req.subject, req.body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
