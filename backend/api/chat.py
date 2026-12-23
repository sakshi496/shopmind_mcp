"""
backend/api/chat.py  --  ShopMind AI

Chat endpoints (login needed; history belongs to the account).

  POST /chat           send a message, get an answer with sources and product cards
  GET  /chat/history   list a guest's conversations, or read one conversation

A small in-memory limiter keeps one visitor from running up your Gemini bill.
"""

import threading
import time
from collections import defaultdict, deque
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query

from backend.config import get_settings
from backend.database.connection import get_db
from backend.agent.agent import ShopAgent
from backend.api.auth import current_owner, is_admin
from backend.dependencies import get_agent
from backend.exceptions import TooManyRequestsError
from backend.schemas.chat import GUEST_ID_PATTERN, ChatHistory, ChatRequest, ChatResponse
from backend.services import chat_service
from backend.database.repositories import ChatRepository

router = APIRouter(prefix="/chat", tags=["Chat"])

_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def check_rate_limit(guest_id: str) -> None:
    limit = get_settings().chat_rate_limit_per_minute
    if limit <= 0:
        return
    now = time.monotonic()
    with _lock:
        window = _hits[guest_id]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= limit:
            raise TooManyRequestsError(f"You can send {limit} messages per minute. Please wait a few seconds.")
        window.append(now)
        if len(_hits) > 10_000:                      # forget visitors who have gone quiet
            for key in [k for k, w in _hits.items() if not w or now - w[-1] > 60]:
                del _hits[key]


def reset_rate_limits() -> None:
    with _lock:
        _hits.clear()


@router.post("", response_model=ChatResponse, summary="Chat with the assistant: ask about products and policies, or add, change and hide products")
def chat(
    request: ChatRequest,
    agent: ShopAgent = Depends(get_agent),
    owner: str | None = Depends(current_owner),
    admin: bool = Depends(is_admin),
):
    if owner:
        request.guest_id = owner
    elif request.guest_id.startswith("user_"):
        raise HTTPException(401, "Please log in.")
    check_rate_limit(request.guest_id)
    return chat_service.handle_chat(request, agent, admin)


@router.get("/history", response_model=ChatHistory, summary="List conversations, or read one")
def history(
    guest_id: str = Query(pattern=GUEST_ID_PATTERN),
    session_id: UUID | None = Query(default=None),
    owner: str | None = Depends(current_owner),
    conn: psycopg.Connection = Depends(get_db),
):
    return chat_service.get_history(conn, owner or guest_id, session_id)


@router.delete("/history/{session_id}", summary="Delete one of your conversations")
def delete_history(
    session_id: UUID,
    guest_id: str = Query(pattern=GUEST_ID_PATTERN),
    owner: str | None = Depends(current_owner),
    conn: psycopg.Connection = Depends(get_db),
):
    if not owner and guest_id.startswith("user_"):
        raise HTTPException(401, "Please log in.")
    if not ChatRepository(conn).delete_session(session_id, owner or guest_id):
        raise HTTPException(404, "Conversation not found.")
    return {"deleted": True}
