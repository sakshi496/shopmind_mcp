"""Admin only: see, test and activate the AI provider."""

from typing import Literal
from urllib.parse import urlparse

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.agent import llm
from backend.agent.agent import _build_model
from backend.api.auth import require_admin
from backend.config import get_settings
from backend.database.connection import get_db

router = APIRouter(prefix="/llm-settings", tags=["AI settings"], dependencies=[Depends(require_admin)])


class Choice(BaseModel):
    provider: Literal["gemini", "selfhosted"]
    base_url: str = ""


def _check(choice: Choice) -> str:
    url = choice.base_url.strip().rstrip("/")
    parts = urlparse(url)
    local = parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")
    if (url or choice.provider == "selfhosted") and not (local or (parts.scheme == "https" and parts.hostname)):
        raise HTTPException(422, "Enter the model's https:// address.")
    return url


@router.get("")
def current():
    return llm.read_choice()


@router.post("/test")
def test(choice: Choice):
    url = _check(choice)
    try:
        model = llm.self_hosted(url) if choice.provider == "selfhosted" else _build_model(get_settings().gemini_chat_model)
        model.invoke("Reply with OK.")
    except Exception as exc:  # noqa: BLE001  (the reason is shown to the admin, never the key)
        return {"ok": False, "message": f"Failed: {type(exc).__name__}. Check the address and the key."}
    return {"ok": True, "message": "The model answered."}


@router.put("")
def activate(choice: Choice, conn: psycopg.Connection = Depends(get_db)):
    conn.execute("update public.llm_settings set provider = %s, base_url = %s where id = 1",
                 (choice.provider, _check(choice)))
    return {"provider": choice.provider}
