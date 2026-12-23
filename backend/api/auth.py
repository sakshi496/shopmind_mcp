"""Sign up and log in with Supabase Auth. Chat history belongs to the logged-in account."""

import time

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from backend.config import get_settings
from backend.database.connection import get_pool

router = APIRouter(prefix="/auth", tags=["Login"])


class Credentials(BaseModel):
    email: str = Field(pattern=r"^\S+@\S+\.\S+$", max_length=200)
    password: str = Field(min_length=6, max_length=72)


def _supabase(method: str, path: str, token: str | None = None, **kwargs) -> dict:
    settings = get_settings()
    headers = {"apikey": settings.supabase_secret_key.get_secret_value()}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = httpx.request(method, f"{str(settings.supabase_url).rstrip('/')}/auth/v1/{path}",
                                 headers=headers, timeout=20, **kwargs)
        body = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "The login service is not reachable. Please try again.") from None
    if response.status_code >= 400:
        message = body.get("msg") or body.get("error_description") or "Login failed."
        raise HTTPException(401 if token else 400, message)
    return body


_users: dict[str, tuple[float, dict]] = {}


def _user_for(token: str) -> dict:
    """Ask Supabase who owns a token, and reuse the answer for 60 seconds."""
    saved = _users.get(token)
    if saved and time.monotonic() - saved[0] < 60:
        return saved[1]
    user = _supabase("GET", "user", token=token)
    if len(_users) > 1000:
        _users.clear()
    _users[token] = (time.monotonic(), user)
    return user


class NewAccount(Credentials):
    full_name: str = Field(min_length=2, max_length=100)


def _session(body: dict) -> dict:
    meta = (body.get("user") or {}).get("user_metadata") or {}
    return {"access_token": body.get("access_token"), "full_name": meta.get("full_name") or (body.get("user") or {}).get("email")}


@router.post("/signup")
def signup(data: NewAccount):
    payload = {"email": data.email, "password": data.password, "data": {"full_name": data.full_name}}
    return _session(_supabase("POST", "signup", json=payload))   # no token = email must be confirmed first


@router.post("/login")
def login(data: Credentials):
    body = _supabase("POST", "token?grant_type=password", json=data.model_dump())
    return _session(body)


def current_owner(authorization: str | None = Header(default=None)) -> str | None:
    """The key that chat history is saved under. None only when REQUIRE_LOGIN=false."""
    if not get_settings().require_login:
        return None
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Please log in.")
    user = _user_for(authorization[7:])
    return "user_" + user["id"].replace("-", "")       # taken from the token, never from the request


def is_admin(authorization: str | None = Header(default=None)) -> bool:
    """The role comes from the database, for the user named by the token. No token = not an admin."""
    if not authorization or not authorization.startswith("Bearer "):
        return False
    user = _user_for(authorization[7:])
    with get_pool().connection(timeout=10) as conn:
        row = conn.execute("select role from public.user_profiles where id = %s", (user["id"],)).fetchone()
    return bool(row) and row["role"] == "admin"


def require_admin(admin: bool = Depends(is_admin)) -> None:
    if not admin:
        raise HTTPException(403, "Only an admin can do this.")


@router.get("/me")
def me(admin: bool = Depends(is_admin)):
    return {"is_admin": admin}
