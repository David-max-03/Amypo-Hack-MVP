"""FastAPI application for the Code Titans PS8 + PS2 integrated trust pipeline.

Run with:  uvicorn backend.app.main:app --reload --port 8000
"""

from __future__ import annotations

import json
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import (
    routes_assessment,
    routes_health,
    routes_jobs,
    routes_pipeline,
    routes_ps2,
    routes_ps8,
    routes_storage,
)
from .config import settings
from .core import storage
from .core.embeddings import embeddings
from .core.entailment import entailment

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)-38s %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

DESCRIPTION = """
**Code Titans — HackWithAMYPO 2026 Stage 2 MVP**

Two problem statements wired into one pipeline:

* **PS8** — Assignment Question Iteration & Variation Generation
* **PS2** — AI Hallucination Detection & Reliability Scoring

```
seed -> parse -> plan -> generate (Qwen2.5-Coder 7B via Ollama)
     -> PS8 structural validation -> PS2 reliability verification
     -> decision -> PASS | REVIEW | REJECT -> (regenerate on REJECT)
```

Everything runs locally. No paid third-party APIs are used anywhere.
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    storage.ensure_data_files()

    # Warm the embedding model on a background thread. The first MiniLM call takes
    # seconds; doing it here keeps the first real request inside PS2's latency
    # budget, and doing it off-thread means the server still binds immediately.
    def _warm() -> None:
        try:
            embeddings.warm_up()
            logger.info("Embedding backend ready: %s", embeddings.backend)
            entailment.warm_up()
            logger.info("Entailment backend: %s", entailment.backend)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Embedding warm-up failed: %s", exc)

    threading.Thread(target=_warm, name="embedding-warmup", daemon=True).start()

    logger.info("Ollama host=%s model=%s", settings.ollama_host, settings.ollama_model)
    logger.info("Data directory: %s", settings.data_dir)
    yield


app = FastAPI(
    title="Code Titans — PS8 + PS2 Question Trust Pipeline",
    description=DESCRIPTION,
    version=routes_health.API_VERSION,
    lifespan=lifespan,
)

# The React dev server runs on a different port, so CORS is required for the demo.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:3000", "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def require_json_bodies(request: Request, call_next):
    """A request body must be declared as JSON. A cross-site "simple" request (form or
    text/plain, sent without a CORS preflight) could otherwise start jobs, because FastAPI
    parses an undeclared body as JSON. Requests without a body are not affected."""
    if request.method in {"POST", "PUT", "PATCH"}:
        has_body = request.headers.get("content-length", "0") not in {"", "0"} \
            or "transfer-encoding" in request.headers
        media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if has_body and media_type != "application/json":
            return JSONResponse(status_code=415, content={"detail": "Request bodies must be sent as application/json"})
    return await call_next(request)


class RequestLimits:
    """Outermost guard (pure ASGI), before any body is parsed:

    * Host allow-list (A5-M1): a DNS-rebinding page reaches 127.0.0.1 with its own host name
      in the Host header; anything not in settings.allowed_hosts gets 400.
    * Body size (A5-H2): a body over settings.max_request_body_bytes gets 413 - from
      Content-Length when declared, else by counting a chunked body as it arrives.
    * Active generation work (A5-M2): starting a job or calling a synchronous generate
      endpoint while settings.max_active_jobs are active gets 429 with Retry-After.
    """

    WORK = {"/api/v1/jobs", "/api/v1/jobs/demo", "/api/v1/assessments/jobs",
            "/api/v1/generate", "/api/v1/generate-and-verify"}
    SYNC_WORK = {"/api/v1/generate", "/api/v1/generate-and-verify"}

    def __init__(self, app) -> None:
        self.app = app
        self.sync_active = 0
        self._gate = None  # asyncio.Lock, created in the running loop

    @staticmethod
    async def _reply(send, status: int, detail: str, headers: list | None = None) -> None:
        body = json.dumps({"detail": detail}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode()), *(headers or [])]})
        await send({"type": "http.response.body", "body": body})

    @staticmethod
    def _host_allowed(raw: str) -> bool:
        host = raw.strip().lower()
        if host.startswith("["):  # [::1]:8000
            host = host[1:].split("]", 1)[0]
        elif host.count(":") == 1:
            host = host.split(":", 1)[0]
        return host in {h.lower() for h in settings.allowed_hosts}

    def _active_jobs(self) -> int:
        from .jobs import jobs
        from .ps8.assessment import assessment_jobs

        count = sum(1 for j in jobs.list(50) if j.get("status") in ("queued", "running"))
        with assessment_jobs._lock:
            count += sum(1 for j in assessment_jobs._jobs.values() if j.get("status") in ("queued", "running"))
        return count + self.sync_active

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        if not self._host_allowed(headers.get("host", "")):
            return await self._reply(send, 400, "Invalid host header")

        limit = settings.max_request_body_bytes
        declared = headers.get("content-length")
        if declared is not None:
            try:
                too_big = int(declared) > limit
            except ValueError:
                return await self._reply(send, 400, "Invalid Content-Length")
            if too_big:
                return await self._reply(send, 413, f"Request body larger than {limit} bytes")
        elif "transfer-encoding" in headers:
            chunks, size, more = [], 0, True
            while more:
                message = await receive()
                if message["type"] != "http.request":
                    break
                chunks.append(message.get("body", b""))
                size += len(chunks[-1])
                more = message.get("more_body", False)
                if size > limit:
                    return await self._reply(send, 413, f"Request body larger than {limit} bytes")
            buffered = [{"type": "http.request", "body": b"".join(chunks), "more_body": False}]

            async def receive():  # noqa: F811 - replay the counted body to the app
                return buffered.pop() if buffered else {"type": "http.disconnect"}

        if scope["method"] == "POST" and scope["path"] in self.WORK:
            import asyncio

            if self._gate is None:
                self._gate = asyncio.Lock()
            async with self._gate:  # starts are serialised, so the count is exact
                if self._active_jobs() >= settings.max_active_jobs:
                    return await self._reply(
                        send, 429, f"{settings.max_active_jobs} generation jobs are already running; "
                        "wait for one to finish or cancel it, then try again", [(b"retry-after", b"10")])
                if scope["path"] in self.SYNC_WORK:
                    self.sync_active += 1
                    sync = True
                else:
                    return await self.app(scope, receive, send)  # a job start returns at once
            try:
                return await self.app(scope, receive, send)
            finally:
                if sync:
                    self.sync_active -= 1
        return await self.app(scope, receive, send)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """422 without echoing the rejected input back: the default handler's copy of it fails
    to serialise for deeply nested values, lone surrogates and NaN, turning a 422 into a 500."""
    errors = [{k: e[k] for k in ("type", "loc", "msg") if k in e} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


# Added last, so it runs first: nothing is parsed for a refused request.
app.add_middleware(RequestLimits)


API_PREFIX = "/api/v1"
app.include_router(routes_health.router, prefix=API_PREFIX)
app.include_router(routes_ps8.router, prefix=API_PREFIX)
app.include_router(routes_ps2.router, prefix=API_PREFIX)
app.include_router(routes_pipeline.router, prefix=API_PREFIX)
app.include_router(routes_storage.router, prefix=API_PREFIX)
app.include_router(routes_jobs.router, prefix=API_PREFIX)
app.include_router(routes_assessment.router, prefix=API_PREFIX)


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {
        "name": "Code Titans — PS8 + PS2 Question Trust Pipeline",
        "version": routes_health.API_VERSION,
        "docs": "/docs",
        "health": f"{API_PREFIX}/health",
    }
