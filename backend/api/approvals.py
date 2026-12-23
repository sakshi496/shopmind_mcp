"""Confirm or discard a proposed change. Only its owner can."""

from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query

from backend.api.auth import current_owner, is_admin
from backend.database.connection import get_db
from backend.schemas.chat import GUEST_ID_PATTERN
from backend.services import approval_service

router = APIRouter(prefix="/approvals", tags=["Approvals"])


def _who(guest_id: str = Query(pattern=GUEST_ID_PATTERN), owner: str | None = Depends(current_owner)) -> str:
    if not owner and guest_id.startswith("user_"):
        raise HTTPException(401, "Please log in.")
    return owner or guest_id


@router.get("")
def pending(session_id: UUID, owner: str = Depends(_who), conn: psycopg.Connection = Depends(get_db)):
    return approval_service.pending(conn, owner, session_id)


@router.post("/{action_id}/{decision}")
def decide(action_id: UUID, decision: Literal["confirm", "discard"], owner: str = Depends(_who),
           admin: bool = Depends(is_admin), conn: psycopg.Connection = Depends(get_db)):
    return {"message": approval_service.decide(conn, action_id, owner, decision == "confirm", admin)}
