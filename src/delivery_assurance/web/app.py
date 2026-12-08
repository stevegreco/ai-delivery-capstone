"""Reviewer view (W8-01, ADR 0008): FastAPI pages rendered from Jinja templates.

The routes decide nothing. Each one calls a function the CLI and tests already use
(readiness.assess, traceability.*) and hands the rows to a template. The look comes
from the @taproot-ds web components and tokens, served as static files from ui/.
"""

from collections.abc import Iterator
from functools import cache
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import Connection, Engine

from delivery_assurance.db import get_engine

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
TAPROOT = ROOT / "ui" / "node_modules" / "@taproot-ds"

if not TAPROOT.exists():
    raise RuntimeError("Design system packages missing: run `pnpm install` in ui/.")

app = FastAPI(title="Delivery assurance: reviewer view")
app.mount("/static/app", StaticFiles(directory=HERE / "static"), name="app_static")
# pnpm links packages through symlinks; mount the real folders so StaticFiles serves them.
app.mount("/static/wc", StaticFiles(directory=(TAPROOT / "web-components").resolve()), name="wc")
app.mount("/static/tokens", StaticFiles(directory=(TAPROOT / "tokens").resolve()), name="tokens")
templates = Jinja2Templates(directory=HERE / "templates")


@cache
def engine() -> Engine:
    """One engine (and its connection pool) for the whole app."""
    return get_engine()


def db() -> Iterator[Connection]:
    """A connection for one request, closed when the response is sent."""
    with engine().connect() as conn:
        yield conn


def page(request: Request, name: str, **context) -> HTMLResponse:
    return templates.TemplateResponse(request, name, context)


@app.get("/", response_class=HTMLResponse)
def home(request: Request, conn: Connection = Depends(db)):
    return page(request, "home.html")


def main() -> None:
    """`uv run serve`: the reviewer view on http://localhost:8000."""
    import uvicorn

    uvicorn.run("delivery_assurance.web.app:app", host="127.0.0.1", port=8000, reload=True)
