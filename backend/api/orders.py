"""Admin order screen. Customers view and cancel their own orders in chat."""

from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException

from backend.api.auth import current_owner, require_admin
from backend.database.connection import get_db
from backend.services import order_service

router = APIRouter(prefix="/orders", tags=["Orders"])
STATUS = {"approve": "approved", "reject": "rejected", "deliver": "delivered"}


@router.get("/mine")
def my_orders(owner: str | None = Depends(current_owner), conn: psycopg.Connection = Depends(get_db)):
    if not owner:
        raise HTTPException(401, "Please log in.")
    return order_service.list_orders(conn, owner)


@router.get("", dependencies=[Depends(require_admin)])
def all_orders(conn: psycopg.Connection = Depends(get_db)):
    return order_service.list_orders(conn)


@router.post("/{order_id}/{action}", dependencies=[Depends(require_admin)])
def act(order_id: UUID, action: Literal["approve", "reject", "deliver"], conn: psycopg.Connection = Depends(get_db)):
    order_service.change(conn, order_id, STATUS[action])
    return {"status": STATUS[action]}
