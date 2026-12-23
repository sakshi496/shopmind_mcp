"""View and delete your own memories."""

from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException

from backend.api.auth import current_owner
from backend.database.connection import get_db
from backend.services import memory_service

router = APIRouter(prefix="/memories", tags=["Memories"])


def _user(owner: str | None = Depends(current_owner)) -> str:
    if not owner:
        raise HTTPException(401, "Please log in.")
    return owner


@router.get("")
def mine(owner: str = Depends(_user), conn: psycopg.Connection = Depends(get_db)):
    return memory_service.list_for(conn, owner)


@router.delete("/{memory_id}")
def remove(memory_id: UUID, owner: str = Depends(_user), conn: psycopg.Connection = Depends(get_db)):
    if not memory_service.delete(conn, owner, memory_id):
        raise HTTPException(404, "Memory not found.")
    return {"deleted": True}
