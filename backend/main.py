"""
backend/main.py  --  ShopMind AI

The FastAPI application.

Run from the project root:
    uvicorn backend.main:app --reload

Then open  http://127.0.0.1:8000/docs  for the interactive API documentation.
"""

import logging
import time
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout

from backend.api import approvals, chat, imports, llm_settings, memories, orders, products
from backend.config import get_settings
from backend.database.connection import close_pool, get_pool, open_pool
from backend.exceptions import AppError

__version__ = "0.9.0"
logger = logging.getLogger("shopmind")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        force=True,  # the MCP library sets up logging on import; ours wins
    )
    open_pool()
    logger.info("ShopMind AI API %s started", __version__)
    yield
    close_pool()


from backend.api import auth  # noqa: E402

app = FastAPI(
    title="ShopMind AI API",
    version=__version__,
    description=(
        "Backend for the ShopMind AI shopping assistant.\n\n"
        "Reading products is open. Changing the store needs an admin login; orders and memories need a login."
    ),
    lifespan=lifespan,
)

app.include_router(auth.router)
app.include_router(products.router)
app.include_router(imports.router)
app.include_router(chat.router)
app.include_router(approvals.router)
app.include_router(orders.router)
app.include_router(memories.router)
app.include_router(llm_settings.router)


@app.middleware("http")
async def log_time(request: Request, call_next):
    started = time.monotonic()
    response = await call_next(request)
    logger.info("TIME %s %s %.1fs", request.method, request.url.path, time.monotonic() - started)
    return response


# ------------------------------------------------------------------ health
@app.get("/health", tags=["Health"], summary="Is the API (and its database) running?")
def health():
    try:
        with get_pool().connection(timeout=5) as conn:
            conn.execute("select 1")
        database = "ok"
    except Exception:  # noqa: BLE001  (a health check must never crash)
        logger.exception("Health check: database unreachable")
        database = "unreachable"
    healthy = database == "ok"
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={"status": "ok" if healthy else "degraded", "database": database, "version": __version__},
    )


# --------------------------------------------------------- error handling
@app.exception_handler(AppError)
async def handle_app_error(_: Request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, **exc.extra})


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(PoolTimeout)
async def handle_database_down(_: Request, exc: Exception):
    logger.error("Database unavailable: %s", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "The database is temporarily unavailable. Please try again in a moment."},
    )


@app.exception_handler(psycopg.Error)
async def handle_database_error(_: Request, exc: psycopg.Error):
    logger.exception("Unexpected database error")
    return JSONResponse(status_code=500, content={"detail": "A database error occurred."})


@app.exception_handler(Exception)
async def handle_unexpected(_: Request, exc: Exception):
    logger.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})
