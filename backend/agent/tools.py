"""
backend/agent/tools.py  --  ShopMind AI

The tools the LangChain agent can call. Each one is a thin wrapper around code
you already had: product_service (validation + SQL) and the policy reader.

    search_products   get_product   list_categories   get_policy       (read)
    create_product    update_product    delete_product                 (write)

Everyone can use the read tools; only admins can use the write tools. Also:
  * delete only HIDES a product (is_active = false); nothing is ever erased.
  * every tool touches ONE product at a time.
  * every change is saved to product_changes (who, when, old and new values),
    in the same database transaction as the change itself.
  * all values go through the same pydantic validation as the product API.

Tools never raise: they return "ERROR: ..." text so the model can explain it.
"""

import json
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import wraps
from typing import Any, Literal
from uuid import UUID

from langchain_core.tools import BaseTool, tool
from psycopg import Error as PsycopgError
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout
from pydantic import ValidationError

from backend.agent.policies import TOPICS, get_policy_text
from backend.database.connection import get_pool
from backend.database.repositories import CategoryRepository, ProductChangeRepository
from backend.exceptions import AppError, ConflictError, DatabaseUnavailableError
from backend.schemas.product import ProductCreate, ProductFilters, ProductOut, ProductUpdate
from backend.services import memory_service, order_service, product_service

logger = logging.getLogger("shopmind.agent.tools")

MAX_RESULTS = 10
DESCRIPTION_CHARS = 300


@dataclass
class ChatContext:
    """What one chat turn collects while the agent works (one per request)."""

    guest_id: str
    is_admin: bool = False      # set by the server from the login, never by the model
    products: dict[UUID, ProductOut] = field(default_factory=dict)   # shown as cards, in order
    confirmed: bool = False      # True only when the owner clicked Confirm
    proposals: list[str] = field(default_factory=list)   # ids waiting for Confirm
    memories: list[str] = field(default_factory=list)    # "id: text", given to the model
    changes: list[str] = field(default_factory=list)                 # "Updated PRD-001 (price)"
    tools_used: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------- helpers
@contextmanager
def _db() -> Iterator[Any]:
    """One short-lived database connection (never held while the model is thinking)."""
    try:
        with get_pool().connection(timeout=10) as conn:
            yield conn
    except PoolTimeout as exc:
        raise DatabaseUnavailableError() from exc


def _product_for_model(p: ProductOut) -> dict[str, Any]:
    return {
        "product_code": p.product_code, "name": p.product_name, "brand": p.brand, "category": p.category,
        "price_inr": p.price, "stock_quantity": p.stock_quantity, "in_stock": p.in_stock,
        "description": p.description[:DESCRIPTION_CHARS], "specifications": p.specifications,
        "visible_to_customers": p.is_active,
    }


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def _error_text(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        problems = []
        for err in exc.errors()[:4]:
            where = ".".join(str(part) for part in err["loc"]) or "value"
            problems.append(f"{where}: {err['msg']}")
        return "ERROR: invalid value. " + "; ".join(problems)
    if isinstance(exc, AppError):
        return f"ERROR: {exc.message}"
    if isinstance(exc, PsycopgError):
        return "ERROR: the database could not complete that. Please try again."
    return "ERROR: something went wrong."


def _safe(fn: Callable[..., str]) -> Callable[..., str]:
    """Turn any failure into text the model can read, and log the unexpected ones."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> str:
        try:
            return fn(*args, **kwargs)
        except (AppError, ValidationError) as exc:
            return _error_text(exc)
        except Exception as exc:  # noqa: BLE001
            logger.exception("tool %s failed", fn.__name__)
            return _error_text(exc)

    return wrapper


def _next_number(conn: Any) -> int:
    """The number after the highest PRD-<n> product code."""
    row = conn.execute(
        r"select coalesce(max((regexp_match(product_code, '^PRD-(\d+)$'))[1]::int), 0) as n "
        "from public.products"
    ).fetchone()
    return int(row["n"]) + 1


# ------------------------------------------------------------------------- tools
REQUIRE_CONFIRMATION = True      # only tests turn this off


def snapshot(args: dict[str, Any]) -> dict[str, Any] | None:
    """Current values of the fields a proposal would change (None for a new product)."""
    if "product_codes" in args:
        with _db() as conn:
            return order_service.quote(conn, args["product_codes"], args["quantities"])
    if "identifier" not in args:
        return None
    with _db() as conn:
        now = product_service.get_product(conn, args["identifier"].strip(), include_inactive=True)
    data = now.model_dump(mode="json")
    return {"name": data["product_name"], **{k: data[k] for k in args if k in data}}


def _propose(ctx: ChatContext, action: str, args: dict[str, Any]) -> str:
    args = {k: v for k, v in args.items() if v is not None}
    before = snapshot(args)
    if action == "remember":
        memory_service.check(args["content"])
        summary = f"Remember: {args['content']}"
    elif action == "forget":
        with _db() as conn:
            saved = {str(m["id"]): m["content"] for m in memory_service.list_for(conn, ctx.guest_id)}
        if args["memory_id"] not in saved:
            return "ERROR: memory not found."
        summary = f"Forget: {saved[args['memory_id']]}"
    elif action == "place_order":
        lines = ", ".join(f"{i['qty']} x {i['name']} at ₹{i['price']:g}" for i in before["items"])
        summary = (f"Order: {lines}. Total ₹{before['total']:g}, Cash on Delivery. "
                   f"{args['name']}, {args['phone']}, {args['address']}")
    elif action == "cancel_order":
        with _db() as conn:
            mine = {str(o["id"]): o for o in order_service.list_orders(conn, ctx.guest_id)}
        if args["order_id"] not in mine:
            return "ERROR: order not found."
        summary = f"Cancel order: {mine[args['order_id']]['items']}"
    elif before is None:
        summary = "Add " + ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in args.items())
    elif action == "delete_product":
        summary = f"Hide {args['identifier']} ({before['name']}) from customers"
    else:
        changes = {k: v for k, v in args.items() if k != "identifier"}
        if not changes:
            return "ERROR: no change was given."
        ProductUpdate(**changes)
        summary = f"{args['identifier']} ({before['name']}): " + ", ".join(
            f"{k.replace('_', ' ')} {before.get(k)} -> {v}" for k, v in changes.items())
    with _db() as conn:
        row = conn.execute(
            "insert into public.pending_actions (owner, action, args, before, summary) "
            "values (%s, %s, %s, %s, %s) returning id",
            (ctx.guest_id, action, Jsonb(args), Jsonb(before) if before else None, summary)).fetchone()
    ctx.proposals.append(str(row["id"]))
    return f"PROPOSED, NOT DONE: {summary}. The user must click Confirm."


def _admin_only(fn: Callable[..., str]) -> Callable[..., str]:
    """Refuse a write tool unless this turn belongs to an admin."""
    def decorate(ctx: ChatContext) -> Callable[..., str]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> str:
            if not ctx.is_admin:
                return "ERROR: only an admin can change the store."
            if REQUIRE_CONFIRMATION and not ctx.confirmed:
                return _propose(ctx, fn.__name__, kwargs)
            return fn(*args, **kwargs)
        return wrapper
    return decorate


def _login_only(ctx: ChatContext, confirm: bool):
    def decorate(fn: Callable[..., str]) -> Callable[..., str]:
        @wraps(fn)
        def wrapper(**kwargs: Any) -> str:
            if not ctx.guest_id.startswith("user_"):
                return "ERROR: please log in first."
            if confirm and not ctx.confirmed:
                return _propose(ctx, fn.__name__, kwargs)
            return fn(**kwargs)
        return wrapper
    return decorate


def build_tools(ctx: ChatContext) -> list[BaseTool]:
    """The seven tools, bound to this one chat turn (so they can collect cards and changes)."""

    def used(name: str) -> None:
        ctx.tools_used.append(name)

    def show(products: list[ProductOut]) -> None:
        for p in products:
            ctx.products.setdefault(p.id, p)

    # ---- read ----------------------------------------------------------------
    @tool(parse_docstring=True)
    @_safe
    def search_products(
        query: str | None = None,
        category: str | None = None,
        brand: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        in_stock_only: bool | None = None,
        sort_by: Literal["name", "price", "stock"] | None = None,
        order: Literal["asc", "desc"] = "asc",
        limit: int = 6,
    ) -> str:
        """Search the live product catalogue (only products visible to customers).

        Use it to find products by name, type, brand, category or price, to find the cheapest or
        most expensive product (sort_by=price), and to check stock.

        Args:
            query: Words to look for in the product name, brand or description, e.g. "wireless headphones".
            category: Exact category name, e.g. "Electronics". Use list_categories to see them.
            brand: Brand name, e.g. "SonicWave".
            min_price: Lowest price in rupees.
            max_price: Highest price in rupees.
            in_stock_only: True to show only products that are in stock.
            sort_by: Sort by "name", "price" or "stock".
            order: "asc" (low to high) or "desc" (high to low).
            limit: How many products to return (1 to 10).
        """
        used("search_products")
        filters = ProductFilters(
            q=query, category=category, brand=brand, min_price=min_price, max_price=max_price,
            in_stock=True if in_stock_only else None, sort_by=sort_by, order=order,
            page_size=max(1, min(limit, MAX_RESULTS)),
        )
        with _db() as conn:
            found = product_service.list_products(conn, filters)
        show(found.items)
        return _json({"total_matches": found.total, "showing": len(found.items),
                      "products": [_product_for_model(p) for p in found.items]})

    @tool(parse_docstring=True)
    @_safe
    def get_product(identifier: str) -> str:
        """Get the full, current details of ONE product by its product code (for example "PRD-001").

        Args:
            identifier: The product code, such as "PRD-001".
        """
        used("get_product")
        with _db() as conn:
            product = product_service.get_product(conn, identifier.strip())
        show([product])
        return _json(_product_for_model(product))

    @tool
    @_safe
    def list_categories() -> str:
        """List the product categories the store has."""
        used("list_categories")
        with _db() as conn:
            return _json(CategoryRepository(conn).names())

    @tool(parse_docstring=True)
    @_safe
    def get_policy(topic: Literal["returns", "shipping", "warranty", "payments", "contact"]) -> str:
        """Read the store's policy text. Use it for ANY question about returns, refunds, exchanges,
        delivery, shipping charges, warranty, payment methods, Cash on Delivery, or how to contact the store.

        Args:
            topic: One of "returns", "shipping", "warranty", "payments", "contact".
        """
        used("get_policy")
        return get_policy_text(topic)

    # ---- write ---------------------------------------------------------------
    @tool(parse_docstring=True)
    @_safe
    @lambda fn: _admin_only(fn)(ctx)
    def create_product(
        product_name: str,
        brand: str,
        category: str,
        description: str,
        price: float,
        stock_quantity: int,
        image_url: str | None = None,
    ) -> str:
        """Add ONE new product to the store. Call only after the user confirmed the details.
        The product code and SKU are generated automatically.

        Args:
            product_name: Product name (2 to 200 characters).
            brand: Brand name.
            category: An existing category name (see list_categories).
            description: Description, at least 10 characters.
            price: Price in rupees, greater than 0.
            stock_quantity: Units in stock, 0 or more.
            image_url: Optional picture address starting with http:// or https://.
        """
        used("create_product")
        with _db() as conn:
            created: ProductOut | None = None
            number = _next_number(conn)
            for attempt in range(3):                      # two people adding at once can pick the same number
                data = ProductCreate(
                    product_code=f"PRD-{number + attempt}", sku=f"CHT-{number + attempt:04d}",
                    product_name=product_name, brand=brand, category=category, description=description,
                    price=price, stock_quantity=stock_quantity, image_url=image_url,
                )
                try:
                    with conn.transaction():
                        created = product_service.create_product(conn, data)
                        ProductChangeRepository(conn).record(
                            guest_id=ctx.guest_id, action="create", product_id=created.id,
                            product_code=created.product_code, before=None,
                            after=created.model_dump(mode="json"))
                    break
                except ConflictError:
                    if attempt == 2:
                        raise
        assert created is not None
        show([created])
        ctx.changes.append(f"Added {created.product_code}")
        return _json({"result": "created", "product": _product_for_model(created)})

    @tool(parse_docstring=True)
    @_safe
    @lambda fn: _admin_only(fn)(ctx)
    def update_product(
        identifier: str,
        price: float | None = None,
        stock_quantity: int | None = None,
        product_name: str | None = None,
        brand: str | None = None,
        category: str | None = None,
        description: str | None = None,
        image_url: str | None = None,
        is_active: bool | None = None,
    ) -> str:
        """Change ONE existing product. Send only the fields that change. Call only after the user confirmed.
        Also restores a hidden product (is_active=true).

        Args:
            identifier: The product code, such as "PRD-001".
            price: New price in rupees.
            stock_quantity: New stock level (the final number, not the difference).
            product_name: New name.
            brand: New brand.
            category: New category name.
            description: New description.
            image_url: New picture address.
            is_active: False hides the product from customers, True shows it again.
        """
        used("update_product")
        changes = {k: v for k, v in {
            "price": price, "stock_quantity": stock_quantity, "product_name": product_name, "brand": brand,
            "category": category, "description": description, "image_url": image_url, "is_active": is_active,
        }.items() if v is not None}
        if not changes:
            return "ERROR: no change was given. Say which field to change and the new value."
        data = ProductUpdate(**changes)
        identifier = identifier.strip()

        with _db() as conn:
            with conn.transaction():
                before = product_service.get_product(conn, identifier, include_inactive=True)
                after = product_service.update_product(conn, identifier, data)
                old, new = before.model_dump(mode="json"), after.model_dump(mode="json")
                changed = [k for k in changes if k in new and old.get(k) != new.get(k)]
                ProductChangeRepository(conn).record(
                    guest_id=ctx.guest_id, action="update", product_id=after.id,
                    product_code=after.product_code,
                    before={k: old[k] for k in changed}, after={k: new[k] for k in changed})
        show([after])
        ctx.changes.append(f"Updated {after.product_code} ({', '.join(changed) or 'no visible change'})")
        return _json({"result": "updated", "changed_fields": changed,
                      "old_values": {k: old[k] for k in changed},
                      "product": _product_for_model(after)})

    @tool(parse_docstring=True)
    @_safe
    @lambda fn: _admin_only(fn)(ctx)
    def delete_product(identifier: str) -> str:
        """Hide ONE product from customers (it is not erased and can be restored later).
        Call only after the user confirmed.

        Args:
            identifier: The product code, such as "PRD-001".
        """
        used("delete_product")
        identifier = identifier.strip()
        with _db() as conn:
            with conn.transaction():
                before = product_service.get_product(conn, identifier, include_inactive=True)
                if not before.is_active:
                    return f"ERROR: {before.product_code} is already hidden."
                product_service.delete_product(conn, identifier, permanent=False)
                ProductChangeRepository(conn).record(
                    guest_id=ctx.guest_id, action="hide", product_id=before.id,
                    product_code=before.product_code,
                    before={"is_active": True}, after={"is_active": False})
        ctx.changes.append(f"Hid {before.product_code}")
        return _json({"result": "hidden", "product_code": before.product_code,
                      "note": "Customers no longer see it. It can be restored with update_product is_active=true."})

    @tool(parse_docstring=True)
    @_safe
    @_login_only(ctx, confirm=True)
    def place_order(product_codes: list[str], quantities: list[int], name: str, phone: str, address: str) -> str:
        """Propose a Cash on Delivery order. Ask the user for every detail first.

        Args:
            product_codes: Product codes such as ["PRD-001"].
            quantities: Quantity for each code, in the same order.
            name: Recipient's name.
            phone: Recipient's phone number.
            address: Full delivery address with pin code.
        """
        with _db() as conn:
            order_id = order_service.place(conn, ctx.guest_id, product_codes, quantities, name, phone, address)
        return _json({"result": "placed, waiting for admin approval", "order_id": order_id})

    @tool
    @_safe
    @_login_only(ctx, confirm=False)
    def view_orders() -> str:
        """List the logged-in user's own orders and their status."""
        with _db() as conn:
            return _json(order_service.list_orders(conn, ctx.guest_id))

    @tool(parse_docstring=True)
    @_safe
    @_login_only(ctx, confirm=True)
    def cancel_order(order_id: str) -> str:
        """Propose cancelling one of the user's Pending or Approved orders.

        Args:
            order_id: The order id from view_orders.
        """
        with _db() as conn:
            order_service.change(conn, order_id, "cancelled", owner=ctx.guest_id)
        return _json({"result": "cancelled"})

    @tool(parse_docstring=True)
    @_safe
    @_login_only(ctx, confirm=True)
    def remember(content: str) -> str:
        """Propose saving a lasting preference, such as a favourite brand or delivery address.
        Never use it for passwords or payment details.

        Args:
            content: One short fact about the user.
        """
        with _db() as conn:
            memory_service.save(conn, ctx.guest_id, content)
        return _json({"result": "saved"})

    @tool(parse_docstring=True)
    @_safe
    @_login_only(ctx, confirm=True)
    def forget(memory_id: str) -> str:
        """Propose deleting one saved memory.

        Args:
            memory_id: The id shown next to the saved memory.
        """
        with _db() as conn:
            memory_service.delete(conn, ctx.guest_id, memory_id)
        return _json({"result": "forgotten"})

    return [search_products, get_product, list_categories, get_policy,
            create_product, update_product, delete_product,
            place_order, view_orders, cancel_order, remember, forget]


WRITE_TOOLS = {"create_product", "update_product", "delete_product"}

TOOL_NAMES = ["search_products", "get_product", "list_categories", "get_policy",
              "create_product", "update_product", "delete_product",
              "place_order", "view_orders", "cancel_order", "remember", "forget"]
assert set(TOPICS) == {"returns", "shipping", "warranty", "payments", "contact"}   # keeps the Literal above honest
