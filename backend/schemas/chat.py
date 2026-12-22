"""
backend/schemas/chat.py  --  ShopMind AI

Shapes of the chat API.

guest_id identifies a browser. The frontend makes up a long random one and keeps
it in the page address, so conversations survive a page reload. Because it is
random and unguessable, it acts like a private key to that person's history.
"""

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

GUEST_ID_PATTERN = r"^[A-Za-z0-9_-]{16,64}$"
MAX_MESSAGE_CHARS = 2000


def clean_message(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return text.strip()


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    guest_id: str = Field(pattern=GUEST_ID_PATTERN)
    session_id: UUID | None = None

    @field_validator("message")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = clean_message(value)
        if not value:
            raise ValueError("message cannot be empty")
        return value


class ProductCard(BaseModel):
    id: UUID
    product_code: str
    product_name: str
    brand: str
    category: str
    price: float
    stock_quantity: int
    in_stock: bool
    image_url: str | None


class ChatResponse(BaseModel):
    session_id: UUID
    answer: str
    products: list[ProductCard] = []     # product cards for the products the answer is about
    changes: list[str] = []              # store changes made in this turn, e.g. "Updated PRD-001 (price)"


class SessionSummary(BaseModel):
    id: UUID
    title: str
    created_at: datetime
    last_message_at: datetime
    message_count: int


class MessageOut(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


class ChatHistory(BaseModel):
    """Without session_id: `sessions` is filled. With session_id: `session` and `messages` are."""
    sessions: list[SessionSummary] | None = None
    session: SessionSummary | None = None
    messages: list[MessageOut] | None = None
