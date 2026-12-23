"""
backend/services/chat_service.py  --  ShopMind AI

One chat turn, end to end:

   1. load the conversation so far            (database, short)
   2. let the LangChain agent answer          (Gemini + tools; the tools open their own short connections)
   3. save the question and the answer        (database, short)

No connection is held while the model is thinking, so a slow model cannot use up
the small pool and block the other pages.
"""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
from psycopg_pool import PoolTimeout

from backend.agent.agent import ChatTurn, ShopAgent
from backend.agent.tools import ChatContext
from backend.config import get_settings
from backend.database.connection import get_pool
from backend.database.repositories import ChatRepository
from backend.services import memory_service
from backend.exceptions import DatabaseUnavailableError, NotFoundError
from backend.schemas.chat import ChatHistory, ChatRequest, ChatResponse, MessageOut, ProductCard, SessionSummary
from backend.schemas.product import ProductOut

logger = logging.getLogger("shopmind.chat")

MAX_HISTORY_CHARS = 1500


def _card(p: ProductOut) -> ProductCard:
    return ProductCard(id=p.id, product_code=p.product_code, product_name=p.product_name, brand=p.brand,
                       category=p.category, price=p.price, stock_quantity=p.stock_quantity,
                       in_stock=p.in_stock, image_url=p.image_url)


@contextmanager
def _borrow() -> Iterator[psycopg.Connection]:
    """Lend a pooled connection for ONE short database step."""
    try:
        with get_pool().connection(timeout=10) as conn:
            yield conn
    except PoolTimeout as exc:
        raise DatabaseUnavailableError() from exc


def handle_chat(request: ChatRequest, agent: ShopAgent, is_admin: bool = False) -> ChatResponse:
    settings = get_settings()
    started = time.monotonic()

    # 1. the session and the conversation so far
    session_id = request.session_id
    history: list[ChatTurn] = []
    with _borrow() as conn:
        if session_id is not None:
            chats = ChatRepository(conn)
            if chats.get_session(session_id, request.guest_id) is None:
                raise NotFoundError("Conversation not found.")
            rows = chats.recent_messages(session_id, settings.chat_history_messages)
            history = [ChatTurn(r["role"], r["content"][:MAX_HISTORY_CHARS])
                       for r in rows if r["role"] in ("user", "assistant")]

    # 2. the agent answers (Gemini + tools; may read or change products)
    ctx = ChatContext(guest_id=request.guest_id, is_admin=is_admin)
    if request.guest_id.startswith("user_"):
        with _borrow() as conn:
            ctx.memories = [f"{m['id']}: {m['content']}" for m in memory_service.list_for(conn, request.guest_id)]
    answer = agent.run(history, request.message, ctx)

    # 3. save the turn atomically
    metadata = {
        "tools": ctx.tools_used,
        "changes": ctx.changes,
        "product_codes": [p.product_code for p in ctx.products.values()],
        "elapsed_ms": int((time.monotonic() - started) * 1000),
    }
    with _borrow() as conn:
        chats = ChatRepository(conn)
        with conn.transaction():
            if session_id is None:
                session_id = chats.create_session(request.guest_id, request.message[:60])
            conn.execute("update public.pending_actions set session_id = %s where id = any(%s::uuid[])",
                         (session_id, ctx.proposals))
            chats.add_message(session_id, "user", request.message, [], {})
            chats.add_message(session_id, "assistant", answer, [], metadata)

    logger.info("chat: tools=%s changes=%d %dms", ctx.tools_used, len(ctx.changes), metadata["elapsed_ms"])
    return ChatResponse(session_id=session_id, answer=answer,
                        products=[_card(p) for p in ctx.products.values()], changes=ctx.changes)


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------
def _session_out(row) -> SessionSummary:
    return SessionSummary(**{k: row[k] for k in SessionSummary.model_fields})


def get_history(conn: psycopg.Connection, guest_id: str, session_id: UUID | None) -> ChatHistory:
    chats = ChatRepository(conn)
    if session_id is None:
        return ChatHistory(sessions=[_session_out(r) for r in chats.list_sessions(guest_id)])
    session = chats.get_session(session_id, guest_id)
    if session is None:
        raise NotFoundError("Conversation not found.")
    rows = chats.recent_messages(session_id, 500)
    messages = [MessageOut(id=r["id"], role=r["role"], content=r["content"], created_at=r["created_at"])
                for r in rows if r["role"] in ("user", "assistant")]
    return ChatHistory(session=_session_out(session), messages=messages)
