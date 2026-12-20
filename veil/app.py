"""Local web server: the built page, its assets and three routes. Stores nothing and logs no note text.

Run with ``python -m veil.app``; it listens on 127.0.0.1 only.
"""

from __future__ import annotations

import logging
import mimetypes
import os
from collections.abc import Callable
from pathlib import Path
from typing import Literal

# Cache-only model loading: set before any model code is imported.
for _flag in ("OPENMED_OFFLINE", "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
    os.environ.setdefault(_flag, "1")

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import HTMLResponse, JSONResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field  # noqa: E402

from veil.service import Added, Detector, InvalidAddition, Pipeline, Undecided  # noqa: E402
from veil.types import Category, Finding  # noqa: E402

HOST = "127.0.0.1"
PORT = 8000
MAX_CHARS = 100_000
WEB = Path(__file__).parent / "web"  # built from frontend/ with `make ui`
PAGE = WEB / "index.html"

# Windows may map .js to text/plain in the registry; with nosniff the browser would refuse it.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

log = logging.getLogger("veil")


class RedactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=MAX_CHARS)
    profile: Literal["us", "eu"]


class AddedSpan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    category: Category


class ExportRequest(RedactRequest):
    decisions: dict[str, Literal["remove", "keep"]] = Field(default_factory=dict, max_length=50_000)
    added: list[AddedSpan] = Field(default_factory=list, max_length=10_000)


def _finding_json(f: Finding) -> dict:
    return {
        "id": f.id,
        "start": f.start,
        "end": f.end,
        "category": f.category.value,
        "needs_review": f.needs_review,
        "reason": f.reason,
        "sources": list(f.sources),
    }


def _default_detectors() -> tuple[Detector, Detector]:
    from veil.model import detect_model
    from veil.rules import detect_rules

    return detect_rules, detect_model


def _model_cached() -> bool:
    from veil.model import ModelNotAvailable, local_model_path

    try:
        local_model_path()
    except ModelNotAvailable:
        return False
    return True


class _Assets(StaticFiles):
    async def get_response(self, path: str, scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers.update(_PAGE_HEADERS)
        return response


def create_app(
    rules: Detector | None = None,
    model: Detector | None = None,
    model_ready: Callable[[], bool] | None = None,
) -> FastAPI:
    # A detector passed in is ready by definition; the real model has to be in the cache.
    model_ready = model_ready or (_model_cached if model is None else lambda: True)
    if rules is None or model is None:
        default_rules, default_model = _default_detectors()
        rules = rules or default_rules
        model = model or default_model
    pipeline = Pipeline(rules, model)
    app = FastAPI(title="Veil", docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Only where and what kind of problem: never the submitted values.
        problems = [
            {"loc": [str(part) for part in err.get("loc", ())], "type": err.get("type", "invalid")}
            for err in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": "Invalid request", "problems": problems})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Log the type only; messages from deeper code could contain note text.
        log.error("request failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Internal error"})

    @app.get("/", response_class=HTMLResponse)
    def page() -> HTMLResponse:
        if not PAGE.is_file():
            return HTMLResponse("The interface is not built. Run `make ui`.", status_code=503, headers=_PAGE_HEADERS)
        return HTMLResponse(PAGE.read_text(encoding="utf-8"), headers=_PAGE_HEADERS)

    @app.get("/api/health")
    def health() -> JSONResponse:
        return _reply({"status": "ok", "detectors": {"rules": True, "model": model_ready()}})

    @app.post("/api/redact")
    def redact(req: RedactRequest) -> JSONResponse:
        result = pipeline.redact(req.text, req.profile)
        return _reply({"findings": [_finding_json(f) for f in result.findings], "output": result.output, "label": result.label})

    @app.post("/api/export")
    def export(req: ExportRequest) -> JSONResponse:
        added = [Added(a.start, a.end, a.category) for a in req.added]
        try:
            result = pipeline.export(req.text, req.profile, dict(req.decisions), added)
        except Undecided as exc:
            return _reply({"detail": "Decide every review item before export", "undecided": exc.ids}, 409)
        except InvalidAddition:
            return _reply({"detail": "Invalid request", "problems": [{"loc": ["body", "added"], "type": "out_of_range"}]}, 422)
        return _reply({"output": result.output, "label": result.label})

    app.mount("/assets", _Assets(directory=WEB / "assets", check_dir=False), name="assets")
    return app


_PAGE_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


def _reply(content: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(content, status_code=status, headers={"Cache-Control": "no-store"})


def main() -> None:
    import uvicorn

    # No access log: paths carry no note text, but there is nothing worth keeping either.
    uvicorn.run(create_app(), host=HOST, port=PORT, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
