"""
frontend/api_client.py  --  ShopMind AI (Phase 8)

The ONLY module that talks to the FastAPI backend. Pages call methods here and
never build URLs or parse HTTP errors themselves.

Every failure becomes an ApiError with a message that is safe to show to the
person using the app.
"""

from __future__ import annotations

from typing import Any

import httpx

from frontend import config


class ApiError(Exception):
    """A problem talking to the API, with a message fit to show on screen."""

    def __init__(self, message: str, status_code: int | None = None, payload: Any = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.payload = payload          # the parsed JSON body, if there was one


FIELD_LABELS = {"product_code": "Product code", "product_id": "Product ID", "sku": "SKU", "product_name": "Product name",
                "image_url": "Image URL", "stock_quantity": "Stock quantity", "min_price": "Minimum price",
                "max_price": "Maximum price"}


def _field_label(name: str) -> str:
    return FIELD_LABELS.get(name) or name.replace("_", " ").capitalize()


def _friendly(item: dict) -> str:
    """One FastAPI validation problem in plain words ('Price is required')."""
    ctx = item.get("ctx") or {}
    kind = item.get("type", "")
    if kind == "missing":
        return "is required"
    if kind == "string_pattern_mismatch":
        return "has an invalid format"
    if kind == "string_too_short":
        return f"is too short (at least {ctx.get('min_length', '?')} characters)"
    if kind == "string_too_long":
        return f"is too long (at most {ctx.get('max_length', '?')} characters)"
    if kind in ("greater_than", "greater_than_equal", "less_than", "less_than_equal"):
        limit = ctx.get({"greater_than": "gt", "greater_than_equal": "ge", "less_than": "lt", "less_than_equal": "le"}[kind], "?")
        word = {"greater_than": "greater than", "greater_than_equal": "at least", "less_than": "less than", "less_than_equal": "at most"}[kind]
        return f"must be {word} {limit}"
    return str(item.get("msg", "is not valid")).removeprefix("Value error, ")


def _describe_detail(detail: Any) -> str:
    """FastAPI sends either a string or a list of validation problems."""
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        parts = []
        for item in detail:
            if isinstance(item, dict):
                where = [str(p) for p in item.get("loc", []) if p not in ("body", "query")]
                text = _friendly(item)
                parts.append(f"{_field_label(where[-1])} {text}" if where else text[:1].upper() + text[1:])
            else:
                parts.append(str(item))
        return "; ".join(parts) or "The request was not valid."
    return "The request was not valid."


class ApiClient:
    def __init__(self, base_url: str | None = None, http: httpx.Client | None = None):
        # `http` lets tests plug in FastAPI's TestClient; normal use creates a real client.
        self._http = http or httpx.Client(base_url=base_url or config.BACKEND_URL,
                                          timeout=config.REQUEST_TIMEOUT_SECONDS)

    # ----------------------------------------------------------------- plumbing
    def _request(self, method: str, path: str, *, timeout: float | None = None, **kwargs) -> Any:
        if getattr(self, "token", None):
            kwargs["headers"] = {"Authorization": f"Bearer {self.token}"}
        if timeout is not None:
            kwargs["timeout"] = timeout
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.TimeoutException:
            raise ApiError("The server took too long to answer. Please try again.") from None
        except httpx.TransportError:
            raise ApiError("Cannot reach the ShopMind server. Is the API running?") from None

        try:
            body = response.json()
        except ValueError:
            body = None

        if response.is_success:
            return body
        detail = body.get("detail") if isinstance(body, dict) else None
        message = _describe_detail(detail) if detail is not None else f"The server returned an error ({response.status_code})."
        raise ApiError(message, response.status_code, body)

    # ------------------------------------------------------------------- health
    def health(self) -> bool:
        try:
            self._request("GET", "/health")
            return True
        except ApiError:
            return False

    # -------------------------------------------------------------------- login
    def authenticate(self, action: str, data: dict) -> dict:
        """action is "login" or "signup". Returns {"access_token", "full_name"}."""
        return self._request("POST", f"/auth/{action}", json=data)

    def my_orders(self) -> list[dict]:
        return self._request("GET", "/orders/mine")

    def is_admin(self) -> bool | None:
        """None = could not check, so the app asks again on the next click."""
        try:
            return bool(self._request("GET", "/auth/me")["is_admin"])
        except ApiError:
            return None

    # --------------------------------------------------------------------- chat
    def chat(self, message: str, guest_id: str, session_id: str | None = None) -> dict:
        body: dict[str, Any] = {"message": message, "guest_id": guest_id}
        if session_id:
            body["session_id"] = session_id
        return self._request("POST", "/chat", json=body, timeout=config.CHAT_TIMEOUT_SECONDS)

    def chat_sessions(self, guest_id: str) -> list[dict]:
        return self._request("GET", "/chat/history", params={"guest_id": guest_id}).get("sessions") or []

    def chat_messages(self, guest_id: str, session_id: str) -> list[dict]:
        body = self._request("GET", "/chat/history", params={"guest_id": guest_id, "session_id": session_id})
        return body.get("messages") or []

    def approvals(self, guest_id: str, session_id: str) -> list[dict]:
        return self._request("GET", "/approvals", params={"guest_id": guest_id, "session_id": session_id})

    def decide(self, guest_id: str, action_id: str, decision: str) -> str:
        return self._request("POST", f"/approvals/{action_id}/{decision}", params={"guest_id": guest_id})["message"]

    def delete_chat(self, guest_id: str, session_id: str) -> None:
        self._request("DELETE", f"/chat/history/{session_id}", params={"guest_id": guest_id})

    def orders(self) -> list[dict]:
        return self._request("GET", "/orders")

    def order_action(self, order_id: str, action: str) -> None:
        self._request("POST", f"/orders/{order_id}/{action}")

    def memories(self) -> list[dict]:
        return self._request("GET", "/memories")

    def delete_memory(self, memory_id: str) -> None:
        self._request("DELETE", f"/memories/{memory_id}")

    def llm_settings(self) -> dict:
        return self._request("GET", "/llm-settings")

    def test_llm(self, choice: dict) -> dict:
        return self._request("POST", "/llm-settings/test", json=choice, timeout=90)

    def activate_llm(self, choice: dict) -> None:
        self._request("PUT", "/llm-settings", json=choice)

    # ----------------------------------------------------------------- products
    def list_products(self, **filters) -> dict:
        params = {k: v for k, v in filters.items() if v not in (None, "")}
        return self._request("GET", "/products", params=params)

    def get_product(self, product_id: str) -> dict:
        return self._request("GET", f"/products/{product_id}", params={"include_inactive": "true"})

    def create_product(self, data: dict) -> dict:
        return self._request("POST", "/products", json=data)

    def update_product(self, product_id: str, data: dict) -> dict:
        return self._request("PUT", f"/products/{product_id}", json=data)

    def delete_product(self, product_id: str, permanent: bool = False) -> dict:
        return self._request("DELETE", f"/products/{product_id}", params={"permanent": str(permanent).lower()})

    def import_products(self, file_name: str, content: bytes) -> dict:
        """Returns the import report. A 422 'nothing saved' report is returned, not raised."""
        try:
            return self._request("POST", "/imports/products",
                                 files={"file": (file_name, content, "text/csv")})
        except ApiError as exc:
            if exc.status_code == 422 and isinstance(exc.payload, dict) and "errors" in exc.payload:
                return exc.payload
            raise
