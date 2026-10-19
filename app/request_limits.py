"""Limit bytes as they arrive, including chunked and under-declared requests."""
from fastapi import HTTPException
from starlette.responses import JSONResponse

_MB = 1024 * 1024
BODY_LIMITS = {"/api/check": 110 * _MB, "/report-import": 110 * _MB, "/api/report-import": 110 * _MB,
               "/briefs": 12 * _MB, "/api/brief-upload": 12 * _MB}
DEFAULT_BODY_LIMIT = 2 * _MB
TOO_LARGE = "that request is larger than this address accepts"


class RequestBodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH", "DELETE"):
            return await self.app(scope, receive, send)
        limit = BODY_LIMITS.get(scope["path"], DEFAULT_BODY_LIMIT)
        headers = dict(scope["headers"])
        declared = headers.get(b"content-length", b"")
        normalized = declared.lstrip(b"0") or b"0"
        if declared.isdigit() and (len(normalized) > len(str(limit)) or int(normalized) > limit):
            return await JSONResponse({"detail": TOO_LARGE}, status_code=413)(scope, receive, send)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    # FastAPI's exception boundary handles this before a route
                    # can finish parsing its JSON/form or write uploaded data.
                    raise HTTPException(status_code=413, detail=TOO_LARGE)
            return message

        await self.app(scope, limited_receive, send)
