"""
backend/database/connection.py  --  ShopMind AI

A small pool of database connections shared by the whole API.

Why a pool? Opening a new connection to Supabase for every request is slow.
A pool keeps a few connections open and lends them out.

Notes
  * Rows come back as dictionaries (dict_row).
  * prepare_threshold=None is required when connecting through Supabase's
    pooler, which does not support prepared statements.
"""

import logging
from collections.abc import Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from backend.config import get_settings
from backend.exceptions import DatabaseUnavailableError

logger = logging.getLogger("shopmind.db")

_pool: ConnectionPool | None = None


def _configure(conn: psycopg.Connection) -> None:
    """Runs once for every new connection.

    autocommit=True means a single query commits by itself, and every
    `with conn.transaction():` block in our services is a REAL transaction that
    commits the moment the block ends. (Without autocommit, a transaction block
    nested inside an already-open transaction only creates a savepoint, and the
    data would stay invisible to other connections until the request finished.)
    """
    conn.autocommit = True
    conn.execute("set statement_timeout = '30s'")  # no query may run forever


def open_pool() -> None:
    global _pool
    if _pool is not None:
        return
    settings = get_settings()
    pool = ConnectionPool(
        conninfo=settings.database_url.get_secret_value(),
        # Supabase poolers can reject eager minimum-size initialization. Keep
        # connections lazy, while preserving DB_POOL_MAX as the upper bound.
        min_size=0,
        max_size=settings.db_pool_max,
        kwargs={"row_factory": dict_row, "prepare_threshold": None, "connect_timeout": 10},
        configure=_configure,
        check=ConnectionPool.check_connection,  # drop dead connections automatically
        max_idle=1500,
        max_lifetime=1800,
        timeout=10,
        open=False,
        name="shopmind",
    )
    pool.open(wait=True, timeout=20)
    _pool = pool
    logger.info("Database pool opened (min=0, max=%s)", settings.db_pool_max)


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
        logger.info("Database pool closed")


def get_pool() -> ConnectionPool:
    if _pool is None:
        raise DatabaseUnavailableError("Database pool is not open.")
    return _pool


def get_db() -> Iterator[psycopg.Connection]:
    """FastAPI dependency: lend one connection for the duration of a request."""
    try:
        with get_pool().connection(timeout=10) as conn:
            yield conn
    except PoolTimeout as exc:
        raise DatabaseUnavailableError() from exc
